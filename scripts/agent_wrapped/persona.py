"""Turn Pairprint's archetype fits into the Wrapped type: six public archetypes, Autopilot shown playfully as the
Vibe Coder, and the Shapeshifter when nothing fits."""
from __future__ import annotations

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
    base = {"basis": basis, "measures": measures}
    if prompts < MIN_PROMPTS or tasks < MIN_TASKS:
        return {"primary": "shapeshifter", "fit": None, "secondary": None, "fit_2": None, **base, "thin": True}
    public = sorted(((f, k) for k, f in fits.items() if k != "autopilot" and f >= 0.5), reverse=True)
    auto = fits.get("autopilot", 0.0)
    ranked = list(public)
    if auto >= 0.5:
        ranked.append((auto, "autopilot"))
        ranked.sort(reverse=True)
    if not ranked:
        return {"primary": "shapeshifter", "fit": None, "secondary": None, "fit_2": None, **base, "thin": False}
    (f1, k1), rest = ranked[0], ranked[1:]
    second = rest[0] if rest else None
    return {"primary": PAIRPRINT_TO_TYPE[k1], "fit": _r(f1), "secondary": PAIRPRINT_TO_TYPE[second[1]] if second else None,
            "fit_2": _r(second[0]) if second else None, **base, "thin": False}
