"""Turn Pairprint's archetype fits into the Wrapped type: a main type for everyone, and a second one when it is close.
Pairprint's Autopilot is shown playfully as the Vibe Coder."""
from __future__ import annotations

from .engine.pp_profile import rank_types

PAIRPRINT_TO_TYPE = {"orchestrator": "orchestrator", "architect": "architect", "reviewer": "reviewer",
                     "investigator": "investigator", "pair_programmer": "pair_programmer", "delegator": "delegator",
                     "autopilot": "vibe_coder"}
MIN_PROMPTS = 20
MIN_TASKS = 5


def _r(x, nd=2):
    return round(x, nd) if isinstance(x, (int, float)) else None


def pick_type(detail: dict, prompts: int, tasks: int, basis: str) -> dict:
    arch = detail["archetype"]
    fits = arch["fits"]
    m = arch["measures"]
    measures = {"autonomy": _r(m.get("A")), "checked": _r(m.get("O")), "planned": _r(m.get("P")),
                "questions": _r(m.get("Q_turns")), "turns_per_task": _r(m.get("T"), 1),
                "orchestration": int(m.get("X") or 0)}
    first, second = rank_types(fits, arch["near"], list(PAIRPRINT_TO_TYPE))
    return {"primary": PAIRPRINT_TO_TYPE[first], "fit": _r(fits[first]),
            "secondary": PAIRPRINT_TO_TYPE[second] if second else None, "fit_2": _r(fits[second]) if second else None,
            "basis": basis, "measures": measures, "thin": prompts < MIN_PROMPTS or tasks < MIN_TASKS}
