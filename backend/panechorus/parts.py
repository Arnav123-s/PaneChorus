"""Big tasks in small parts, and the parts that need no model at all.

A small model is good at one thing at a time. So a task such as "Make a folder
called Party on my desktop, draw a birthday card, then set it as my wallpaper"
is split where its own words split it, and each part is done before the next
one starts. A part that says exactly what to do ("Open Notepad") is a direct
step: no model is asked, so it takes no time and no tokens. Every step still goes
through the same checks and permissions as one that a model chose.
"""

from __future__ import annotations

import re

ENDING = re.compile(r"[\s,.;]*(?:(?:and |then |and then )(?:finish|stop)|nothing else)[\s.]*$", re.I)  # not a part of the work
VERBS = (r"open|write|type|save|make|create|draw|paint|set|put|move|copy|rename|sort|tidy|organi[sz]e|delete|click|press|switch|go to|look up|search|find|read|"
         r"tell me|show me|run|summari[sz]e|use|list|scroll|visit|fill in|fill out|compare|go back|choose|pick")
_SURE = re.compile(rf"\s*(?:[,;.]\s*|\band\s+)?\b(?:and then|then|after that|afterwards)\b[,:]?\s+(?=(?:please\s+)?(?:{VERBS})\b)|\s*[;\n]\s*(?:\d+[.)]\s*|[-*]\s+)?(?=(?:please\s+)?(?:{VERBS})\b)", re.I)
_LISTED = re.compile(rf"\s*(?:,\s*(?:and\s+)?|\.\s+)(?=(?:{VERBS})\s+\S|go back\b)", re.I)
_AND = re.compile(rf"\s+and\s+(?=(?:{VERBS})\s+(?:a|an|the|it|them|this|that|my|me|all|both|in|into|as|to|down|short|for|its|how|what|\d)\b|go back\b)", re.I)
_AFTER_OPENING = re.compile(r"\s*,?\s+and\s+(?=(?:write|type|draw|click|press|work out|calculate|search|scroll|find)\b)", re.I)
_OPENS = re.compile(r"^(?:please\s+)?(?:open|switch|go to)\b[^,]*$", re.I)
_QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|(?<!\w)'[^'\n]*'(?!\w)")
_EXACT = re.compile(r"\b(?:write|type)(?: the (?:sentence|text|words?))?(?: in it)?:\s*", re.I)
MOST = 10
SITE = (r"(?:(?:https?://|www\.)\S+?|[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|gov|edu|dev|app|ai|co|shop|store|info|wiki|uk|de|fr|es|nl|eu|ch|at|ca|au|in|jp|br|se|no|dk|pl)(?:/\S*?)?)")
_COMPARE = re.compile(rf"(?:please )?compare (?:the )?(?:pages? |sites? )?(?P<a>{SITE})(?:,| and| with| to) (?P<b>{SITE})(?P<rest>(?:[\s,;]|\.(?=\s|$)).*)?", re.I | re.S)


def split(text: str) -> list[str]:
    """The parts of a task, in order. Words that are to be written are never split."""
    text = ENDING.sub("", text.strip())
    text = re.sub(r"^\s*(?:\d+[.)]|[-*])\s+", "", text)
    if match := _COMPARE.fullmatch(text):  # one page after the other, and only then the question
        rest = (match["rest"] or "").strip(" ,.;")
        writes = re.match(r"(?:and |then )*(?=(?:write|type)\b)", rest, re.I)
        return [f"open {match['a']}", f"open {match['b']}", *(split(rest[writes.end():]) if writes else [f"compare the two pages {rest}".strip()])]
    kept: list[str] = []

    def keep(match: re.Match) -> str:
        kept.append(match[0])
        return f"\x00{len(kept) - 1}\x00"

    hidden = _QUOTED.sub(keep, text)
    if exact := _EXACT.search(hidden):  # everything after "write:" is the text itself, up to a new line that starts another part
        end = re.search(rf"\n\s*(?:\d+[.)]\s*|[-*]\s+)?(?=(?:{VERBS})\b)", hidden[exact.end():], re.I)
        stop = exact.end() + (end.start() if end else len(hidden))
        kept.append(hidden[exact.end():stop])
        hidden = f"{hidden[:exact.end()]}\x00{len(kept) - 1}\x00{hidden[stop:]}"
    parts = [hidden]
    for rule in (_SURE, _LISTED, _AND):
        parts = [piece for part in parts for piece in rule.split(part)]
    done = []
    for part in parts:
        halves = _AFTER_OPENING.split(part, maxsplit=1)
        done += halves if len(halves) == 2 and _OPENS.match(halves[0]) else [part]

    def show(part: str) -> str:
        while "\x00" in part:
            part = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], part)
        return part.strip(" ,;\n")

    found = [p for p in (ENDING.sub("", show(part)) for part in done) if p]
    return found if 1 < len(found) <= MOST else [text]


_PLACE = r"(?:my |the )?(?P<place>desktop|documents|downloads|pictures|music|videos)(?: folder)?"
_NAME = r"['\"“]?(?P<name>[^'\"”/\\]+?)['\"”]?"
_FOLDER = re.compile(rf"(?:please )?(?:make|create)(?: me)? an? (?:new )?folder (?:called|named) {_NAME}(?: (?:on|in|inside) {_PLACE})?[.!]?", re.I)
_FOLDER_LAST = re.compile(rf"(?:please )?(?:make|create)(?: me)? an? (?:new )?folder (?:on|in|inside) {_PLACE} (?:called|named) {_NAME}[.!]?", re.I)
_TIDY = re.compile(rf"(?:please )?(?:sort|tidy(?: up)?|organi[sz]e|clean up) (?:all )?(?:the )?(?:files )?(?:in |on )?{_PLACE}(?: into folders)?(?: by (?P<by>type|kind|month|date))?[.!]?", re.I)
_WALLPAPER = re.compile(r"(?:please )?(?:set|use|make|put) (?:it|this|that|(?:the|my|this|that) (?:picture|drawing|image)) (?:as |to be )?(?:my |the )?(?:new )?(?:desktop )?(?:wallpaper|background)[.!]?", re.I)
_LOOK_UP = re.compile(r"(?:please )?(?:look up|search (?:for )?|read about|find out about) (?P<words>.+?)(?: (?:on|in) wikipedia)?[.!?]?", re.I)
_ADDRESS = re.compile(rf"(?:please )?(?P<how>open|read|go to|show me|visit)(?: the)?(?: page| website| site)? (?P<url>{SITE})(?: in (?:the |my |a )?(?:web )?browser)?[.!]?", re.I)
_SAVE = re.compile(rf"(?:please )?save (?:it|this|that|the (?:text|note|list|poem|summary))(?: to a file)?(?: (?:on|in) (?P<before>my desktop|the desktop|my documents|documents|my downloads))? (?:as|called|named) {_NAME}(?: (?:on|in|to) {_PLACE})?[.!]?", re.I)
_WORDS = re.compile(r"(?:please )?(?:write|type)(?::\s*(?P<all>.+)| (?:the (?:sentence|text|words?)):\s*(?P<named>.+)| (?P<quoted>\"[^\"]+\"|“[^”]+”|'[^']+')| (?P<one>[A-Z][\w!?]*))", re.S)


def direct(part: str) -> dict[str, str] | None:
    """The one step that a part spells out completely, for things that need no window. None if a model has to think about it."""
    part = " ".join(part.split()) if ":" not in part else part.strip()
    if match := _FOLDER.fullmatch(part) or _FOLDER_LAST.fullmatch(part):
        return {"action": "make_folder", "target": f"{(match['place'] or 'desktop').capitalize()}/{match['name'].strip()}"}
    if match := _TIDY.fullmatch(part):
        return {"action": "sort_folder", "target": match["place"].capitalize(), "text": "month" if (match["by"] or "").lower() in ("month", "date") else "type"}
    if match := _ADDRESS.fullmatch(part):
        url = match["url"] if "://" in match["url"] else f"https://{match['url']}"
        return {"action": "read_page" if match["how"].lower() == "read" else "open_url", "target": url}
    if (match := _LOOK_UP.fullmatch(part)) and not re.search(r"\b(?:files?|folders?|desktop|documents|downloads|my|weather|news|price|today|now)\b", match["words"], re.I):
        return {"action": "look_up", "target": match["words"].strip("'\"")}
    return None


def wants_wallpaper(part: str) -> bool:
    """It means a picture that was made or named before."""
    return bool(_WALLPAPER.fullmatch(" ".join(part.split())))


def wants_saved(part: str) -> str:
    """Where to save what was just written, or an empty text."""
    match = _SAVE.fullmatch(" ".join(part.split()))
    if not match:
        return ""
    place = match["place"] or next((p for p in ("desktop", "downloads") if p in (match["before"] or "").lower()), "documents")
    return f"{place.capitalize()}/{match['name'].strip()}"


def exact_words(part: str) -> str:
    """The very words that this part says to write, or an empty text."""
    match = _WORDS.fullmatch(part.strip())
    if not match:
        return ""
    words = match["all"] or match["named"] or match["one"] or match["quoted"][1:-1]
    return words.strip()


def named_items(part: str) -> list[str]:
    """What the user wants on a list, in their own words, if they said so: "a shopping list with milk, eggs and bread"."""
    match = re.search(r"\blist with\s+(.+?)[.!]?$", part, re.I)
    if not match or not re.search(r",|\band\b", match[1]):
        return []
    return [w.strip() for w in re.split(r",\s*(?:and\s+)?|\s+and\s+", match[1]) if w.strip()]


def plain_list(part: str) -> str:
    """A shopping list and such, one thing per line, if the user named everything on it. No model has to make anything up then."""
    return "\n".join(named_items(part)) if re.search(r"\b(?:shopping|grocery|packing|to-?do|check) ?list with\b", part, re.I) else ""


def left_out(part: str, text: str) -> list[str]:
    """Things that a list should have and does not: "a shopping list with milk, eggs and bread"."""
    match = re.search(r"\blist (?:with|of|for)\s+(.+?)[.!]?$", part, re.I)
    if not match or not re.search(r",|\band\b", match[1]):
        return []
    wanted = [w.strip().lower() for w in re.split(r",\s*(?:and\s+)?|\s+and\s+", match[1]) if w.strip()]
    return [w for w in wanted if len(w.split()) <= 2 and w.rstrip("s") not in text.lower()]


_TOPIC = re.compile(r"\babout\s+(?!\d)(.+?)(?:\s+(?:in|into|to)\s+(?:the\s+|a\s+)?(?:new\s+)?(?:notepad|wordpad|word|text editor|editor|note|document|file|window)\b.*)?[.!]?$", re.I)
_NO_TOPIC = {"about", "that", "this", "them", "these", "those", "both", "what", "which", "where", "when", "with", "from", "have", "your", "their", "there", "page", "text", "each", "other", "some", "something", "anything", "being", "very", "words", "lines", "sentences"}
_OTHER_LANGUAGE = re.compile(r"\btranslat|\bin (?:arabic|chinese|dutch|french|german|hindi|italian|japanese|korean|polish|portuguese|russian|spanish|turkish)\b", re.I)


def off_topic(part: str, text: str) -> list[str]:
    """What a text should be about, if it has no word of that: small models sometimes write about something else."""
    match = _TOPIC.search(part.strip())
    if not match or _OTHER_LANGUAGE.search(part):
        return []
    words = [w for w in re.findall(r"[^\W\d_]{4,}", match[1].lower()) if w not in _NO_TOPIC]
    return words[-1:] if words and not any(w[:max(4, len(w) - 2)] in text.lower() for w in words) else []
