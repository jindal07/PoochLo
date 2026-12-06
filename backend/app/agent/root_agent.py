"""The voice agent. One instance per session, because the prompt names the technician and their language."""
from google.adk.agents import Agent

from ..config import settings
from .prompts import system_prompt
from .tools.actions import cancel_action, confirm_action, propose_action
from .tools.capture import report_camera_reading, save_fix_note, start_debrief
from .tools.cmms import check_part_stock, get_asset, get_asset_history
from .tools.handover import shift_handover
from .tools.knowledge import get_procedure, search_knowledge
from .tools.safety import confirm_loto

TOOLS = [
    search_knowledge, get_procedure, get_asset, get_asset_history, check_part_stock, confirm_loto,
    propose_action, confirm_action, cancel_action, start_debrief, save_fix_note, report_camera_reading, shift_handover,
]


def build_agent(lang_hint: str | None, tech_id: str, role: str) -> Agent:
    return Agent(
        name="poochlo",
        model=settings.live_model,
        description="Hands-free voice agent for plant maintenance technicians.",
        instruction=system_prompt(lang_hint, tech_id, role),
        tools=TOOLS,
    )
