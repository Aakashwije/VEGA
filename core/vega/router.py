"""Decides whether a request goes to the local brain or the cloud brain.

Order: explicit override → cheap heuristics → local (which may self-escalate).
"""

import re
from dataclasses import dataclass

DEEP_HINTS = re.compile(
    r"\b(analy[sz]e|architect\w*|design (a|an|the)|debug|refactor|prove|derive|"
    r"strateg\w*|business plan|compare|trade-?offs?|essay|in[- ]depth|step[- ]by[- ]step|"
    r"research|optimi[sz]e|algorithm|schema|itinerary|cover letter|proofread|translat\w*|"
    r"draft (a|an|me|the|my)|review my|explain (how|why)|"
    r"write (me )?(a|an) (\w+ )?(program|script|app|function|essay|story|report|proposal|speech))\b",
    re.IGNORECASE,
)


# Words that suggest the request needs a tool. Small models misuse tools when
# they always see them, and the schemas add ~800 prompt tokens, so chit-chat
# goes without.
TOOL_HINTS = re.compile(
    r"\b(time|date|day|today|tomorrow|open|launch|start|close|quit|kill|battery|disk|storage|cpu|"
    r"memory|ram|system|status|volume|mute|unmute|louder|quieter|sound|audio|run|command|terminal|shell|"
    r"spotify|song|songs|music|play|pause|resume|skip|next|previous|track|album|playlist|"
    r"timer|timers|alarm|countdown|reminder|reminders|remind|remember|forget|note|notes|todo|to-do|"
    r"list|done|finish|website|browser|url|search|file|folder|download|install|app|apps|mac|computer|pc|jetson|gpu|"
    r"dark|light|theme|appearance|clipboard|paste|copy|screenshot|capture|lock|screen|sleep|notify|"
    r"news|headlines?|latest|current|currently|recent|price|prices|cost|score|scores|won|winner|"
    r"election|stock|stocks|exchange rate|look up|google|wikipedia|web|online|internet|"
    r"weather|rain|raining|temperature|forecast|umbrella|hot|cold|calendar|meeting|meetings|"
    r"schedule|agenda|event|events|appointment|busy|free|brief|briefing|morning|my day|"
    r"see|seeing|look|looking|window|tab|error|read this|this page|on screen|"
    r"document|documents|docs|pdf|pdfs|contract|lease|manual|invoice|report|policy|according to)\b",
    re.IGNORECASE,
)


def needs_tools(text: str) -> bool:
    return bool(TOOL_HINTS.search(text))


def _w(pattern: str) -> re.Pattern:
    return re.compile(rf"\b({pattern})\b", re.IGNORECASE)


# Requests that clearly call for a particular tool. Naming the tool in the note before
# the request makes a 4B model far more likely to call it instead of answering "Done"
# from thin air, and lets the brain notice when it didn't.
ACTION_TOOLS: list[tuple[re.Pattern, tuple[str, ...]]] = [
    (_w(r"timers?|countdown"), ("set_timer", "list_timers")),
    (_w(r"remind me|reminders?"), ("add_reminder",)),
    (_w(r"volume|louder|quieter|turn (it|the sound|the music) (up|down)"), ("adjust_volume", "set_volume")),
    (_w(r"mute|unmute"), ("set_mute",)),
    (_w(r"pause|resume|skip|next (song|track)|previous (song|track)|stop the music"), ("spotify_control",)),
    (_w(r"play"), ("spotify_play", "spotify_control")),
    (_w(r"weather|forecast|raining|rain|umbrella|temperature outside"), ("weather",)),
    (_w(r"calendar|meetings?|agenda|appointments?|what'?s on (today|tomorrow)|my schedule"), ("calendar",)),
    (_w(r"brief me|briefing|my day"), ("daily_briefing",)),
    (_w(r"open|launch"), ("open_app", "open_url")),
    (_w(r"quit|close (the )?app"), ("quit_app",)),
    (_w(r"notes?|to-?do( list)?"), ("add_note", "list_notes", "complete_note")),
    (_w(r"remember (that|this|my)|don'?t forget that"), ("remember",)),
    (_w(r"my screen|on (the|my) screen|screenshot|what am i looking at|this (page|window|error)"),
     ("look_at_screen",)),
    (_w(r"search (the web|online|for)|look up|google|latest|news|headlines?|who won|scores?"), ("web_search",)),
    (_w(r"lease|contract|my documents?|pdf|invoice|policy"), ("search_documents",)),
    (_w(r"battery|cpu|gpu|disk space|storage|ram usage|temperature of|how hot|power mode"), ("system_status",)),
    (_w(r"dark mode|light mode"), ("set_dark_mode",)),
    (_w(r"clipboard"), ("get_clipboard", "set_clipboard")),
    (_w(r"lock (the|my) (screen|mac|computer|pc|jetson)"), ("lock_screen",)),
]


def likely_tools(text: str) -> list[str]:
    """The tools `text` clearly calls for, most likely first (empty if none stands out)."""
    out: list[str] = []
    for pattern, tools in ACTION_TOOLS:
        if pattern.search(text):
            out += [t for t in tools if t not in out]
    return out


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
