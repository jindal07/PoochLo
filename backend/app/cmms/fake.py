"""In-memory CMMS for unit tests ONLY. It is never used in the demo: build_client() refuses it when ENV=demo."""
from datetime import datetime, timezone

from .base import Asset, CMMSError, Comment, Part, WorkOrder


class FakeCMMS:
    def __init__(self) -> None:
        self.assets: dict[str, Asset] = {}
        self.parts: dict[str, Part] = {}
        self.work_orders: dict[int, WorkOrder] = {}
        self.comments: dict[int, list[Comment]] = {}
        self._next_comment = 1
        self.reserved: dict[int, dict[str, int]] = {}
        self._next = 1

    def add_asset(self, code: str, name: str, model: str | None = None) -> Asset:
        self.assets[code.upper()] = Asset(id=len(self.assets) + 1, code=code, name=name, model=model, status="OPERATIONAL")
        return self.assets[code.upper()]

    def add_part(self, code: str, name: str, quantity: float, min_quantity: float = 0) -> Part:
        self.parts[code.upper()] = Part(id=len(self.parts) + 1, code=code, name=name, quantity=quantity, min_quantity=min_quantity, unit="pcs")
        return self.parts[code.upper()]

    async def aclose(self) -> None:
        pass

    async def list_assets(self) -> list[Asset]:
        return list(self.assets.values())

    async def get_asset(self, code: str) -> Asset | None:
        return self.assets.get(code.strip().upper())

    async def list_work_orders(self, asset_code: str, since: datetime | None = None) -> list[WorkOrder]:
        orders = [w for w in self.work_orders.values() if (w.asset_code or "").upper() == asset_code.strip().upper()]
        if since is not None:
            orders = [w for w in orders if w.opened_at is None or w.opened_at >= since]
        return sorted(orders, key=lambda w: w.opened_at or datetime.min.replace(tzinfo=timezone.utc))

    async def get_work_order(self, work_order_id: int) -> WorkOrder:
        if work_order_id not in self.work_orders:
            raise CMMSError(f"No work order {work_order_id}")
        return self.work_orders[work_order_id]

    async def create_work_order(self, asset_code, title, description, fault_code, cohort, priority="MEDIUM", sim_opened=None, raised_by=None, chain=None, scripted=False) -> WorkOrder:
        if await self.get_asset(asset_code) is None:
            raise CMMSError(f"No asset with tag {asset_code}")
        wo = WorkOrder(
            id=self._next, title=title, status="OPEN", description=description, priority=priority, asset_code=asset_code,
            cohort=cohort, fault_code=fault_code, raised_by=raised_by, chain=chain, scripted=scripted, created_at=datetime.now(timezone.utc), sim_opened=sim_opened,
            url=f"fake://work-orders/{self._next}",
        )
        self.work_orders[wo.id] = wo
        self._next += 1
        return wo

    async def update_work_order(self, work_order_id, *, title=None, description=None, priority=None) -> WorkOrder:
        wo = await self.get_work_order(work_order_id)
        wo.title = title or wo.title
        wo.priority = priority or wo.priority
        if description is not None:
            wo.description = description
        return wo

    async def add_comment(self, work_order_id: int, text: str) -> int:
        await self.get_work_order(work_order_id)
        comment = Comment(id=self._next_comment, text=text, created_at=datetime.now(timezone.utc))
        self._next_comment += 1
        self.comments.setdefault(work_order_id, []).append(comment)
        return comment.id

    async def list_comments(self, work_order_id: int) -> list[Comment]:
        return list(self.comments.get(work_order_id, []))

    async def update_comment(self, comment_id: int, text: str) -> None:
        for comments in self.comments.values():
            for c in comments:
                if c.id == comment_id:
                    c.text = text
                    return
        raise CMMSError(f"No comment {comment_id}")

    async def list_all_work_orders(self) -> list[WorkOrder]:
        return list(self.work_orders.values())

    async def close_work_order(self, work_order_id: int, resolution: str, sim_closed=None) -> WorkOrder:
        wo = await self.get_work_order(work_order_id)
        wo.status, wo.feedback, wo.completed_on, wo.sim_closed = "COMPLETE", resolution, datetime.now(timezone.utc), sim_closed
        return wo

    async def list_parts(self) -> list[Part]:
        return list(self.parts.values())

    async def get_part(self, code: str) -> Part | None:
        return self.parts.get(code.strip().upper())

    async def reserve_part(self, work_order_id: int, part_code: str, quantity: int) -> Part:
        """Same rule as Atlas: the reserved quantity for this work order is SET to `quantity`, and stock moves by the difference."""
        if quantity < 1:
            raise CMMSError("Quantity to reserve must be at least 1")
        await self.get_work_order(work_order_id)
        part = await self.get_part(part_code)
        if part is None:
            raise CMMSError(f"No part with code {part_code}")
        held = self.reserved.setdefault(work_order_id, {})
        already = held.get(part.code, 0)
        if quantity - already > part.quantity:
            raise CMMSError(f"Only {part.quantity:g} of {part.code} in stock, cannot reserve {quantity}")
        part.quantity -= quantity - already
        held[part.code] = quantity
        return part
