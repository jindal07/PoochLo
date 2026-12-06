"""What PoochLo needs from a CMMS, independent of which one it is.

`atlas.py` is the live implementation. `fake.py` is for unit tests only and is
refused at startup when ENV=demo (spec §8.5).
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

# Cohorts, stored as the work order's category so first-time-fix can be split by them (spec §8.8).
COHORT_POOCHLO = "poochlo"
COHORT_SEED = "seed_simulated"
COHORT_TRIAL_POOCHLO = "poochlo_trial"
COHORT_TRIAL_CONTROL = "control_trial"
COHORTS = (COHORT_POOCHLO, COHORT_SEED, COHORT_TRIAL_POOCHLO, COHORT_TRIAL_CONTROL)


class CMMSError(Exception):
    """The CMMS refused or failed a request. The message is safe to log and to summarise aloud."""


@dataclass
class Asset:
    id: int
    code: str  # the tag technicians say and see on the machine, e.g. "C2"
    name: str
    model: str | None = None
    status: str | None = None
    location: str | None = None


@dataclass
class Part:
    id: int
    code: str  # e.g. "BRG-6205"
    name: str
    quantity: float
    min_quantity: float = 0
    unit: str | None = None


@dataclass
class Comment:
    id: int
    text: str
    created_at: datetime | None = None


@dataclass
class WorkOrder:
    id: int
    title: str
    status: str  # OPEN | IN_PROGRESS | ON_HOLD | COMPLETE
    description: str = ""
    priority: str = "NONE"
    asset_code: str | None = None
    cohort: str | None = None
    fault_code: str | None = None
    feedback: str | None = None
    raised_by: str | None = None  # technician ID, for work orders raised through PoochLo
    chain: str | None = None  # trial attempt this work order belongs to; trial work orders are only compared within it
    scripted: bool = False  # a scripted "fault returned" record in the trial: evidence against a fix, never a fix itself
    created_at: datetime | None = None
    completed_on: datetime | None = None
    # Seeded history carries its dates in the description, because Atlas stamps real ones itself.
    sim_opened: datetime | None = None
    sim_closed: datetime | None = None
    url: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def simulated(self) -> bool:
        return self.sim_opened is not None or self.sim_closed is not None or self.cohort == COHORT_SEED

    @property
    def opened_at(self) -> datetime | None:
        """When the fault was raised: the simulated date for seeded history, the CMMS date otherwise."""
        return self.sim_opened or self.created_at

    @property
    def closed_at(self) -> datetime | None:
        return self.sim_closed or self.completed_on


# ── Metadata footer ──
# Atlas has no free-form tags and will not accept back-dated work orders through its API, so the
# fault code and any simulated dates travel in a marked last line of the description. It is plain
# text on purpose: anyone opening the work order in Atlas can see what is simulated.

_FOOTER = re.compile(r"\n*—\s*poochlo:\s*(?P<body>[^\n]*)\s*$")


def build_description(
    text: str, fault_code: str | None, sim_opened: datetime | None = None, sim_closed: datetime | None = None, raised_by: str | None = None,
    chain: str | None = None, scripted: bool = False,
) -> str:
    parts = []
    if fault_code:
        parts.append(f"fault={fault_code}")
    if raised_by:
        parts.append(f"by={raised_by}")
    if chain:
        parts.append(f"attempt={chain}")
    if scripted:
        parts.append("scripted=repeat")
    if sim_opened:
        parts.append(f"sim_opened={sim_opened.isoformat(timespec='minutes')}")
    if sim_closed:
        parts.append(f"sim_closed={sim_closed.isoformat(timespec='minutes')}")
    if sim_opened or sim_closed:
        parts.append("SIMULATED dates")
    body = text.strip()
    return f"{body}\n\n— poochlo: {'; '.join(parts)}" if parts else body


def parse_description(description: str | None) -> tuple[str, dict[str, str]]:
    """Splits a description into its human text and the metadata from the footer."""
    description = description or ""
    m = _FOOTER.search(description)
    if not m:
        return description.strip(), {}
    meta = {}
    for item in m.group("body").split(";"):
        key, sep, value = item.strip().partition("=")
        if sep:
            meta[key.strip()] = value.strip()
    return description[: m.start()].strip(), meta


class CMMSClient(Protocol):
    async def get_asset(self, code: str) -> Asset | None: ...
    async def list_assets(self) -> list[Asset]: ...
    async def list_work_orders(self, asset_code: str, since: datetime | None = None) -> list[WorkOrder]: ...
    async def get_work_order(self, work_order_id: int) -> WorkOrder: ...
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
    ) -> WorkOrder: ...
    async def update_work_order(self, work_order_id: int, *, title: str | None = None, description: str | None = None, priority: str | None = None) -> WorkOrder: ...
    async def add_comment(self, work_order_id: int, text: str) -> int: ...
    async def list_comments(self, work_order_id: int) -> list[Comment]: ...
    async def update_comment(self, comment_id: int, text: str) -> None: ...
    async def list_all_work_orders(self) -> list[WorkOrder]: ...
    async def close_work_order(self, work_order_id: int, resolution: str, sim_closed: datetime | None = None) -> WorkOrder: ...
    async def get_part(self, code: str) -> Part | None: ...
    async def list_parts(self) -> list[Part]: ...
    async def reserve_part(self, work_order_id: int, part_code: str, quantity: int) -> Part: ...
    async def aclose(self) -> None: ...
