"""Live Atlas CMMS client (github.com/Grashjs/cmms), over its REST API with JWT login.

Endpoint map: infra/atlas/ENDPOINTS.md. Conventions used here:
- An asset's tag ("C2") is its Atlas `name`; a part's code ("BRG-6205") is its `name` and `barcode`.
- The cohort is the work-order category; fault code and simulated dates are in the description
  footer (see base.py).
- Reserving a part means attaching it to the work order with a quantity. Atlas deducts that
  quantity from stock at once.
"""
import asyncio
import time
from datetime import datetime

import httpx

from .base import Asset, CMMSError, Comment, Part, WorkOrder, build_description, parse_description

_CACHE_SECONDS = 30
_TOKEN_MARGIN_SECONDS = 120
# Atlas rate-limits each user (HTTP 429). Wait and retry rather than fail the technician's request.
_RATE_LIMIT_WAITS = (2.0, 5.0, 15.0, 30.0)


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class AtlasClient:
    def __init__(self, base_url: str, user: str, password: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._user = user
        self._password = password
        self._http = httpx.AsyncClient(base_url=f"{self.base_url}/api", timeout=timeout)
        self._token: str | None = None
        self._token_expires = 0.0
        self._refresh: str | None = None
        self._cache: dict[str, tuple[float, list]] = {}
        self._categories: dict[str, int] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    # ───────────── auth and transport ─────────────

    async def _login(self) -> None:
        """Access tokens last 30 minutes. Use the rotating refresh token when there is one, else sign in."""
        resp = None
        if self._refresh:
            resp = await self._http.post("/auth/refresh", json={"refreshToken": self._refresh})
        if resp is None or resp.status_code != 200:
            resp = await self._http.post("/auth/signin", json={"email": self._user, "password": self._password})
        if resp.status_code != 200:
            raise CMMSError(f"Atlas login failed ({resp.status_code})")
        body = resp.json()
        self._token = body["accessToken"]
        self._refresh = body.get("refreshToken")
        expires = _when(body.get("expiresAt"))
        lifetime = (expires.timestamp() - time.time()) if expires else 25 * 60
        self._token_expires = time.monotonic() + max(60.0, lifetime - _TOKEN_MARGIN_SECONDS)

    async def _request(self, method: str, path: str, *, json=None, retry: bool = True):
        if self._token is None or time.monotonic() >= self._token_expires:
            await self._login()
        for wait in (*_RATE_LIMIT_WAITS, None):
            try:
                resp = await self._http.request(method, path, json=json, headers={"Authorization": f"Bearer {self._token}"})
            except httpx.HTTPError as e:
                raise CMMSError(f"Atlas is unreachable: {type(e).__name__}") from e
            if resp.status_code != 429 or wait is None:
                break
            await asyncio.sleep(wait)
        if resp.status_code in (401, 403) and retry:
            self._token = None
            return await self._request(method, path, json=json, retry=False)
        if resp.status_code >= 400:
            detail = resp.text[:200].replace("\n", " ")
            raise CMMSError(f"Atlas {method} {path} failed ({resp.status_code}): {detail}")
        return resp.json() if resp.content else None

    async def _search(self, resource: str, page_size: int = 100) -> list[dict]:
        """All rows of a small collection (the demo plant has a handful of assets and parts), briefly cached."""
        hit = self._cache.get(resource)
        if hit and time.monotonic() - hit[0] < _CACHE_SECONDS:
            return hit[1]
        body = await self._request("POST", f"/{resource}/search", json={"filterFields": [], "pageNum": 0, "pageSize": page_size, "sortField": "id", "direction": "ASC"})
        rows = body.get("content", []) if isinstance(body, dict) else body
        self._cache[resource] = (time.monotonic(), rows)
        return rows

    def _invalidate(self, resource: str) -> None:
        self._cache.pop(resource, None)

    # ───────────── mapping ─────────────

    @staticmethod
    def _asset(row: dict) -> Asset:
        return Asset(
            id=row["id"],
            code=row.get("name", ""),
            name=row.get("description") or row.get("name", ""),
            model=row.get("model"),
            status=row.get("status"),
            location=(row.get("location") or {}).get("name"),
        )

    @staticmethod
    def _part(row: dict) -> Part:
        return Part(
            id=row["id"],
            code=row.get("barcode") or row.get("name", ""),
            name=row.get("description") or row.get("name", ""),
            quantity=float(row.get("quantity") or 0),
            min_quantity=float(row.get("minQuantity") or 0),
            unit=row.get("unit"),
        )

    def work_order_url(self, work_order_id: int) -> str:
        return f"{self.base_url}/app/work-orders/{work_order_id}"

    def _work_order(self, row: dict) -> WorkOrder:
        text, meta = parse_description(row.get("description"))
        return WorkOrder(
            id=row["id"],
            title=row.get("title", ""),
            status=row.get("status", "OPEN"),
            description=text,
            priority=row.get("priority", "NONE"),
            asset_code=(row.get("asset") or {}).get("name"),
            cohort=(row.get("category") or {}).get("name"),
            fault_code=meta.get("fault"),
            feedback=row.get("feedback"),
            raised_by=meta.get("by"),
            chain=meta.get("attempt"),
            scripted=meta.get("scripted") == "repeat",
            created_at=_when(row.get("createdAt")),
            completed_on=_when(row.get("completedOn")),
            sim_opened=_when(meta.get("sim_opened")),
            sim_closed=_when(meta.get("sim_closed")),
            url=self.work_order_url(row["id"]),
            extra={"customId": row.get("customId")},
        )

    # ───────────── assets ─────────────

    async def list_assets(self) -> list[Asset]:
        return [self._asset(r) for r in await self._search("assets")]

    async def get_asset(self, code: str) -> Asset | None:
        wanted = code.strip().upper()
        return next((a for a in await self.list_assets() if a.code.upper() == wanted), None)

    async def create_asset(self, code: str, name: str, model: str | None = None, location_id: int | None = None) -> Asset:
        body: dict = {"name": code, "description": name, "barCode": code}
        if model:
            body["model"] = model
        if location_id:
            body["location"] = {"id": location_id}
        row = await self._request("POST", "/assets", json=body)
        self._invalidate("assets")
        return self._asset(row)

    # ───────────── work orders ─────────────

    async def _category_id(self, name: str) -> int:
        if name not in self._categories:
            for c in await self._request("GET", "/work-order-categories") or []:
                self._categories[c["name"]] = c["id"]
        if name not in self._categories:
            created = await self._request("POST", "/work-order-categories", json={"name": name})
            self._categories[name] = created["id"]
        return self._categories[name]

    async def list_work_orders(self, asset_code: str, since: datetime | None = None) -> list[WorkOrder]:
        asset = await self.get_asset(asset_code)
        if asset is None:
            return []
        rows = await self._request("GET", f"/work-orders/asset/{asset.id}") or []
        orders = [self._work_order(r) for r in rows]
        if since is not None:
            orders = [o for o in orders if o.opened_at is None or o.opened_at >= since]
        return sorted(orders, key=lambda o: o.opened_at or datetime.min.replace(tzinfo=since.tzinfo if since else None))

    async def get_work_order(self, work_order_id: int) -> WorkOrder:
        return self._work_order(await self._request("GET", f"/work-orders/{work_order_id}"))

    async def create_work_order(
        self,
        asset_code: str,
        title: str,
        description: str,
        fault_code: str | None,
        cohort: str,
        priority: str = "MEDIUM",
        sim_opened: datetime | None = None,
        raised_by: str | None = None,
        chain: str | None = None,
        scripted: bool = False,
    ) -> WorkOrder:
        asset = await self.get_asset(asset_code)
        if asset is None:
            raise CMMSError(f"No asset with tag {asset_code} in Atlas")
        body = {
            "title": title,
            "description": build_description(description, fault_code, sim_opened=sim_opened, raised_by=raised_by, chain=chain, scripted=scripted),
            "priority": priority,
            "asset": {"id": asset.id},
            "category": {"id": await self._category_id(cohort)},
        }
        return self._work_order(await self._request("POST", "/work-orders", json=body))

    async def update_work_order(self, work_order_id: int, *, title: str | None = None, description: str | None = None, priority: str | None = None) -> WorkOrder:
        current = await self._request("GET", f"/work-orders/{work_order_id}")
        # PATCH replaces the listed fields, so the ones that must survive are sent back unchanged.
        body: dict = {
            "title": title or current.get("title"),
            "priority": priority or current.get("priority"),
            "description": current.get("description"),
        }
        if description is not None:
            _, meta = parse_description(current.get("description"))
            body["description"] = build_description(description, meta.get("fault"), _when(meta.get("sim_opened")), _when(meta.get("sim_closed")), meta.get("by"), meta.get("attempt"), meta.get("scripted") == "repeat")
        for key in ("asset", "category", "location"):
            if current.get(key):
                body[key] = {"id": current[key]["id"]}
        return self._work_order(await self._request("PATCH", f"/work-orders/{work_order_id}", json=body))

    async def add_comment(self, work_order_id: int, text: str) -> int:
        row = await self._request("POST", "/comments", json={"workOrder": {"id": work_order_id}, "content": text})
        return row["id"]

    async def list_comments(self, work_order_id: int) -> list[Comment]:
        body = await self._request("POST", f"/comments/search/{work_order_id}", json={"filterFields": [], "pageNum": 0, "pageSize": 100, "sortField": "id", "direction": "ASC"})
        rows = body.get("content", []) if isinstance(body, dict) else (body or [])
        return [Comment(id=r["id"], text=r.get("content") or "", created_at=_when(r.get("createdAt"))) for r in rows if not r.get("system")]

    async def update_comment(self, comment_id: int, text: str) -> None:
        await self._request("PATCH", f"/comments/{comment_id}", json={"content": text})

    async def list_all_work_orders(self) -> list[WorkOrder]:
        orders: list[WorkOrder] = []
        for asset in await self.list_assets():
            orders += [self._work_order(r) for r in await self._request("GET", f"/work-orders/asset/{asset.id}") or []]
        return orders

    async def close_work_order(self, work_order_id: int, resolution: str, sim_closed: datetime | None = None) -> WorkOrder:
        if sim_closed is not None:
            current = await self._request("GET", f"/work-orders/{work_order_id}")
            text, meta = parse_description(current.get("description"))
            patch = {
                "title": current.get("title"),
                "priority": current.get("priority"),
                "description": build_description(text, meta.get("fault"), _when(meta.get("sim_opened")), sim_closed, meta.get("by"), meta.get("attempt"), meta.get("scripted") == "repeat"),
            }
            for key in ("asset", "category", "location"):
                if current.get(key):
                    patch[key] = {"id": current[key]["id"]}
            await self._request("PATCH", f"/work-orders/{work_order_id}", json=patch)
        row = await self._request("PATCH", f"/work-orders/{work_order_id}/change-status", json={"status": "COMPLETE", "feedback": resolution})
        return self._work_order(row)

    # ───────────── parts ─────────────

    async def list_parts(self) -> list[Part]:
        return [self._part(r) for r in await self._search("parts")]

    async def get_part(self, code: str) -> Part | None:
        wanted = code.strip().upper()
        return next((p for p in await self.list_parts() if p.code.upper() == wanted), None)

    async def create_part(self, code: str, name: str, quantity: float, min_quantity: float = 0, unit: str = "pcs") -> Part:
        body = {"name": code, "barcode": code, "description": name, "quantity": quantity, "minQuantity": min_quantity, "unit": unit}
        row = await self._request("POST", "/parts", json=body)
        self._invalidate("parts")
        return self._part(row)

    async def reserve_part(self, work_order_id: int, part_code: str, quantity: int) -> Part:
        """Attaches `quantity` of a part to a work order. Returns the part with its stock afterwards."""
        if quantity < 1:
            raise CMMSError("Quantity to reserve must be at least 1")
        part = await self.get_part(part_code)
        if part is None:
            raise CMMSError(f"No part with code {part_code} in Atlas")

        attached = await self._request("GET", f"/part-quantities/work-order/{work_order_id}") or []
        mine = next((pq for pq in attached if (pq.get("part") or {}).get("id") == part.id), None)
        already = float(mine["quantity"]) if mine else 0.0
        if quantity - already > part.quantity:
            raise CMMSError(f"Only {part.quantity:g} of {part.code} in stock, cannot reserve {quantity}")

        if mine is None:
            # This endpoint REPLACES the work order's part list: anything left out is removed.
            ids = [pq["part"]["id"] for pq in attached if pq.get("part")] + [part.id]
            attached = await self._request("PATCH", f"/part-quantities/work-order/{work_order_id}", json=ids) or []
            mine = next((pq for pq in attached if (pq.get("part") or {}).get("id") == part.id), None)
            if mine is None:
                raise CMMSError(f"Atlas did not attach {part.code} to work order {work_order_id}")
        if float(mine["quantity"]) != float(quantity):
            await self._request("PATCH", f"/part-quantities/{mine['id']}", json={"quantity": quantity})

        self._invalidate("parts")
        fresh = await self.get_part(part_code)
        assert fresh is not None
        return fresh

    # ───────────── setup helpers (seeding only) ─────────────

    async def ensure_location(self, name: str) -> int:
        for loc in await self._search("locations"):
            if loc.get("name") == name:
                return loc["id"]
        created = await self._request("POST", "/locations", json={"name": name, "address": "Shakti Auto Components, Pune (SIMULATED plant)"})
        self._invalidate("locations")
        return created["id"]

    async def ensure_category(self, name: str) -> int:
        return await self._category_id(name)
