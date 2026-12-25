"""Turn the engine's archetype fits into the Wrapped type: a main type for everyone, and a second one when it is close.
The engine's Autopilot is shown playfully as the Vibe Coder."""
from __future__ import annotations

from .engine.pp_profile import rank_types

ARCHETYPE_TO_TYPE = {"orchestrator": "orchestrator", "architect": "architect", "reviewer": "reviewer",
                     "investigator": "investigator", "pair_programmer": "pair_programmer", "delegator": "delegator",
                     "autopilot": "vibe_coder"}
MIN_PROMPTS = 20
MIN_TASKS = 5
# Fits this close can swap from one day's logs to the next, so they count as a tie.
NEAR_TIE = 0.05


def _r(x, nd=2):
    return round(x, nd) if isinstance(x, (int, float)) else None


def pick_type(detail: dict, prompts: int, tasks: int, basis: str, team: bool = False) -> dict:
    """The closest type, always. A near tie between Delegator and Orchestrator goes to Orchestrator for someone who runs a
    team of agents (stats.runs_a_team), since that is what sets the two apart."""
    arch = detail["archetype"]
    fits = arch["fits"]
    m = arch["measures"]
    measures = {"autonomy": _r(m.get("A")), "checked": _r(m.get("O")), "planned": _r(m.get("P")),
                "questions": _r(m.get("Q_turns")), "turns_per_task": _r(m.get("T"), 1),
                "orchestration": int(m.get("X") or 0)}
    first, second = rank_types(fits, arch["near"], list(ARCHETYPE_TO_TYPE))
    orchestrator = fits["orchestrator"]
    if team and first == "delegator" and orchestrator > 0 and fits[first] - orchestrator <= NEAR_TIE:
        first, second = "orchestrator", first
    return {"primary": ARCHETYPE_TO_TYPE[first], "fit": _r(fits[first]),
            "secondary": ARCHETYPE_TO_TYPE[second] if second else None, "fit_2": _r(fits[second]) if second else None,
            "basis": basis, "measures": measures, "thin": prompts < MIN_PROMPTS or tasks < MIN_TASKS}
