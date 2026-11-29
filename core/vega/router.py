"""Decides whether a request goes to the local brain or the cloud brain.

Order: explicit override → cheap heuristics → local (which may self-escalate).
"""

import re
from dataclasses import dataclass

DEEP_HINTS = re.compile(
    r"\b(analy[sz]e|architect\w*|design (a|an|the)|debug|refactor|prove|derive|"
    r"strateg\w*|business plan|compare|trade-?offs?|essay|in[- ]depth|step[- ]by[- ]step|"
    r"research|optimi[sz]e|algorithm|schema|write (a|an|me) (program|script|app|function))\b",
    re.IGNORECASE,
)


@dataclass
class Route:
    target: str  # local | cloud
    reason: str
    text: str    # message with any override prefix stripped


def route(text: str, cloud_available: bool) -> Route:
    stripped = text.strip()
    lower = stripped.lower()

    if lower.startswith("/local"):
        return Route("local", "forced local", stripped[6:].strip())
    if lower.startswith("/think"):
        if cloud_available:
            return Route("cloud", "forced cloud", stripped[6:].strip())
        return Route("local", "no cloud configured", stripped[6:].strip())

    if not cloud_available:
        return Route("local", "no cloud configured", stripped)
    if "```" in stripped or len(stripped) > 900:
        return Route("cloud", "long input or code", stripped)
    if DEEP_HINTS.search(stripped) and len(stripped.split()) >= 6:
        return Route("cloud", "complex request", stripped)
    return Route("local", "everyday request", stripped)
