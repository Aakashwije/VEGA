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


# Words that suggest the request needs a tool. Small models misuse tools when
# they always see them, and the schemas add ~800 prompt tokens, so chit-chat
# goes without.
TOOL_HINTS = re.compile(
    r"\b(time|date|day|today|tomorrow|open|launch|start|close|battery|disk|storage|cpu|"
    r"memory|ram|system|status|volume|mute|louder|quieter|run|command|terminal|shell|"
    r"remember|forget|note|notes|todo|to-do|remind|list|done|finish|website|browser|url|"
    r"search|file|folder|download|install|app|apps|mac)\b",
    re.IGNORECASE,
)


def needs_tools(text: str) -> bool:
    return bool(TOOL_HINTS.search(text))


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
