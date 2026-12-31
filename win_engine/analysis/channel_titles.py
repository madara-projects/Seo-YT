"""Rank and shape approved titles for one channel.

The title writer and the source checks decide what a title may say. This module
only decides how it looks (letter case, digits, question mark, one emoji) and
which title goes first, using the channel's own profile. It is pure: no network,
no files, no global state, and the same input always gives the same output.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from win_engine.analysis.keep_back import named_term, parse_terms

SPOILER_REASON = "gives the closing line away"
KEPT_BACK_REASON = "names what you asked to keep back"
# Where a title came from, in the order they are ranked.
YOUR_IDEA = "your idea"
FIRST_LINE = "the film's first line"
THE_TOOL = "the tool"
ON_SCREEN = "the words on screen"
_ORIGIN_ORDER = (YOUR_IDEA, FIRST_LINE, THE_TOOL, ON_SCREEN)
# A first sentence shorter than this is joined with the second one.
_SHORT_SENTENCE = 20

_SMALL_WORDS = frozenset("a an the and or of in on at to for with is".split())
_AUXILIARIES = frozenset(
    "do does did is are was were am can could will would should has have".split())
_NEGATIVE_AUXILIARIES = frozenset({f"{word}n't" for word in _AUXILIARIES} | {"can't", "won't"})
_QUESTION_WORDS = frozenset("how why what who when where which".split())
_AMOUNTS = frozenset("many much long far often".split())
_YOU_WORDS = frozenset("you your yours yourself yourselves youre youll youve youd".split())
# "Do this before midnight" is an instruction, not a question.
_INSTRUCTION = re.compile(r"do\s+(?:not|this|that|it|nothing)\b", re.IGNORECASE)
# A capital A after these is a name ("Vitamin A"), not the article.
_LETTER_NAMES = frozenset("vitamin hepatitis plan type grade group class influenza".split())
_ABBREVIATIONS = frozenset("dr mr mrs ms st vs jr sr prof".split())

_EMOJI_BASE = "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF]"
_EMOJI_JOIN = "[\uFE0F\u200D\u20E3\U000E0020-\U000E007F]"
_EMOJI_ONE = f"(?:[0-9#*]\uFE0F?\u20E3|{_EMOJI_BASE}{_EMOJI_JOIN}*)"
_EMOJI = re.compile(_EMOJI_ONE)
# A title, like the script's first line, can be 12,000 characters of anything. A pattern that ends in
# "$" is searched from every character and reads a long run again each time, which took seconds; so
# what a text ends with is read from its end instead (see _ending).
# The emoji a title ends with, each one written backwards.
_EMOJI_TAIL = re.compile(rf"\s*(?:(?:\u20E3\uFE0F?[0-9#*]|{_EMOJI_JOIN}*{_EMOJI_BASE})\s*)+")
_NOT_WORD = re.compile(r"[^\w]*")
_NOT_WORD_OR_APOSTROPHE = re.compile(r"[^\w']*")
_WORD_OR_APOSTROPHE = re.compile(r"[\w']*")
_STOPS_AND_SPACES = re.compile(r"[\s.?!\u2026]*")
_OPENING_MARKS = "\"'\u201c\u2018(["
_CLOSING_MARKS = "\"'\u201d\u2019)"
# A closing "#shorts" after a space or alone, written backwards like the emoji.
_SHORTS_TAIL = re.compile(r"\s*strohs#(?:\s+|\Z)", re.IGNORECASE)
_SPACES = re.compile(r"\s*")
_DOTTED_ABBREVIATION = re.compile(r"(?:^|[\s(])(?:\w\.){2,}$")

_UNITS = {word: value for value, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split(), start=1)}
_TENS = {word: value for value, word in zip(
    range(20, 100, 10), "twenty thirty forty fifty sixty seventy eighty ninety".split())}
_BIG_SCALES = frozenset({"million", "billion", "trillion"})
_NUMBER_WORDS = (
    frozenset(_UNITS) | frozenset(_TENS) | _BIG_SCALES | {"zero", "hundred", "thousand"})
_LINKS = frozenset("and or to by in of".split())
_FRACTIONS = frozenset(
    "halves thirds quarters fourths fifths sixths sevenths eighths ninths tenths".split())
_NOT_COUNTED = _FRACTIONS | frozenset(
    "always perhaps besides sometimes afterwards towards does becomes makes equals means "
    "remains comes goes leaves gets says looks feels takes needs wants".split())
_COUNTED = frozenset(
    "people men women children feet teeth fish sheep mice geese percent below o'clock".split())
_DEGREES = frozenset("degrees celsius fahrenheit below".split())


# --- small text helpers -------------------------------------------------------

def _is_word_char(char: str) -> bool:
    # Marks count, so Tamil vowel signs do not split a word.
    return char.isalnum() or unicodedata.category(char).startswith("M")


def _words(text: str) -> list[str]:
    """Lower-case words with apostrophes, punctuation and emoji removed."""
    text = _EMOJI.sub(" ", text)
    text = re.sub(r"['\u2019\u2018]", "", unicodedata.normalize("NFKC", text).casefold())
    return "".join(char if _is_word_char(char) else " " for char in text).split()


def _contains_word(text: str, word: str) -> bool:
    """Whole-word search; a plain English plural of the word also counts."""
    text, word = text.casefold(), word.casefold().strip()
    if not word:
        return False
    for match in re.finditer(re.escape(word) + r"(?:es|s)?", text):
        ends = {match.start() + len(word), match.end()}
        before_ok = match.start() == 0 or not _is_word_char(text[match.start() - 1])
        if before_ok and any(end == len(text) or not _is_word_char(text[end]) for end in ends):
            return True
    return False


def _ending(text: str, pattern: re.Pattern[str]) -> int:
    """How many characters at the end of the text the pattern covers, read from the end."""
    return pattern.match(text[::-1]).end()


def _ends_sentence(token: str) -> bool:
    body = token.rstrip(_CLOSING_MARKS)
    core = body.rstrip(".?!:")
    marks = body[len(core):]
    if not marks:
        return False
    if marks == ".":
        # The last six characters are enough to tell a one-letter word or an abbreviation from the rest.
        end = core[-6:]
        word = end[len(end) - _ending(end, _WORD_OR_APOSTROPHE):].lower()
        return len(word) > 1 and word not in _ABBREVIATIONS
    return not marks.startswith("..")


def _sentences(text: str) -> list[str]:
    tokens = text.split()
    sentences: list[str] = []
    start = 0
    for index, token in enumerate(tokens, start=1):
        if index == len(tokens) or (_ends_sentence(token) and not token.endswith(":")):
            sentences.append(" ".join(tokens[start:index]))
            start = index
    return sentences


def _is_real_question(text: str) -> bool:
    """True for question word order: "Does it ...", "How does it ...", "How long is ...".

    "How a mother keeps ...", "When a text ..." and "What if ..." are statements.
    """
    text = re.sub(r"^\W+", "", text).replace("\u2019", "'").lower()
    words = [word[:len(word) - _ending(word, _NOT_WORD_OR_APOSTROPHE)] for word in text.split()[:3]]
    if not words:
        return False
    if words[0] in _AUXILIARIES:
        return not _INSTRUCTION.match(text)
    if words[0] not in _QUESTION_WORDS:
        return False
    following = words[2:] if words[1:2] and words[1] in _AMOUNTS else words[1:2]
    if not following:
        return False
    return following[0] in _AUXILIARIES or (
        words[0] == "why" and following[0] in _NEGATIVE_AUXILIARIES)


# --- digits -------------------------------------------------------------------

def _split_token(token: str) -> tuple[str, str, str]:
    """The opening marks, the word, and the marks after it."""
    rest = token.lstrip(_OPENING_MARKS)
    word = len(rest) - _ending(rest, _NOT_WORD)
    return token[:len(token) - len(rest)], rest[:word], rest[word:]


def _numberish(token: str) -> bool:
    core = _split_token(token)[1].lower()
    return core[:1].isdigit() or core.split("-")[0] in _NUMBER_WORDS


def _small_number(cores: list[str], index: int) -> tuple[int, int] | None:
    """Read 1 to 99 at index; return (value, next index)."""
    if index >= len(cores):
        return None
    tens, dash, unit = cores[index].partition("-")
    if dash:
        if tens in _TENS and _UNITS.get(unit, 10) < 10:
            return _TENS[tens] + _UNITS[unit], index + 1
        return None
    if tens in _TENS:
        if index + 1 < len(cores) and _UNITS.get(cores[index + 1], 10) < 10:
            return _TENS[tens] + _UNITS[cores[index + 1]], index + 2
        return _TENS[tens], index + 1
    return (_UNITS[tens], index + 1) if tens in _UNITS else None


def _is_counted_noun(token: str) -> bool:
    word = _split_token(token)[1].lower().replace("\u2019", "'")
    if word in _COUNTED:
        return True
    return (len(word) > 3 and word.isalpha() and word.endswith("s")
            and not word.endswith(("ss", "us", "is")) and word not in _NOT_COUNTED)


def _use_digits(title: str) -> str:
    """Write number words as digits, only where the reading is certain."""
    tokens = title.split(" ")
    parts = [_split_token(token) for token in tokens]
    cores = [core.lower() for _, core, _ in parts]
    out: list[str] = []
    index = 0
    while index < len(tokens):
        first = index + 1 if cores[index] == "minus" and not parts[index][2] else index
        number = _small_number(cores, first)
        if number is None:
            out.append(tokens[index])
            index += 1
            continue
        value, end = number
        scaled = False
        if end < len(cores) and cores[end] == "hundred" and value < 10:
            value, end, scaled = value * 100, end + 1, True
            rest = _small_number(cores, end + 1 if cores[end:end + 1] == ["and"] else end)
            if rest:
                value, end = value + rest[0], rest[1]
        if end < len(cores) and cores[end] == "thousand":
            value, end, scaled = value * 1000, end + 1, True
        in_millions = end < len(cores) and cores[end] in _BIG_SCALES

        following = tokens[end + in_millions] if end + in_millions < len(tokens) else ""
        after = tokens[end + in_millions + 1] if end + in_millions + 1 < len(tokens) else ""
        follow_word = _split_token(following)[1].lower()
        previous = cores[index - 1] if index else ""
        # Punctuation inside the phrase means it is a list, not one number.
        broken = any(parts[i][2] for i in range(index, end - 1 + in_millions)) or any(
            parts[i][0] for i in range(index + 1, end + in_millions))
        joined = (
            bool(following) and _numberish(following)
            or bool(index) and _numberish(tokens[index - 1])
            or follow_word in _LINKS and (
                _numberish(after) or _split_token(after)[1].lower() in {"a", "half"})
            or previous in _LINKS and index > 1 and _numberish(tokens[index - 2])
            or previous == "of" and index > 2 and cores[index - 2] == "out"
        )
        ends_open = not parts[end - 1 + in_millions][2]
        counted = ends_open and _is_counted_noun(following)
        if first > index:
            sure = not counted or follow_word in _DEGREES
        elif scaled or in_millions:
            sure = follow_word not in _FRACTIONS
        else:
            sure = value > 1 and counted and previous != "no"

        if sure and not broken and not joined:
            sign = "-" if first > index else ""
            out.append(f"{parts[index][0]}{sign}{value:,}{parts[end - 1][2]}")
        else:
            out.extend(tokens[index:end])
        index = end
    return " ".join(out)


# --- letter case --------------------------------------------------------------

def _capital(word: str) -> str:
    """Capital first letter; words with their own capitals, digits or dots stay."""
    if word[:1] in "#@" or re.search(r"\w\.\w", word):
        return word
    if any(char.isupper() or char.isdigit() for char in word):
        return word
    for index, char in enumerate(word):
        if char.isalpha():
            upper = char.upper()
            return word[:index] + upper + word[index + 1:] if len(upper) == 1 else word
    return word


def _title_case(title: str) -> str:
    tokens = title.split(" ")
    big = [t for t in tokens if any(c.isalpha() for c in t) and "".join(_words(t)) not in _SMALL_WORDS]
    # In a title that is already in Title Case, "The" is only a style choice; in
    # a plain sentence a capital there was meant ("The Hague").
    already_title = bool(big) and all(any(c.isupper() or c.isdigit() for c in t) for t in big)
    out = []
    at_start = True
    for index, token in enumerate(tokens):
        plain = "".join(_words(token))
        if not at_start and "-" not in token and plain in _SMALL_WORDS:
            letters = "".join(char for char in token if char.isalpha())
            named = letters == "A" and index and "".join(_words(tokens[index - 1])) in _LETTER_NAMES
            if already_title and letters.istitle() and not named:
                token = token.lower()
            out.append(token)
        else:
            head, *rest = token.split("-")
            out.append("-".join(
                [_capital(head)] + [p if p in _SMALL_WORDS else _capital(p) for p in rest]))
        at_start = _ends_sentence(token)
    return " ".join(out)


# --- one title ----------------------------------------------------------------

def _split_tail(title: str) -> tuple[str, str]:
    """Separate the words from a closing emoji, dropping a closing #shorts."""
    # The title is turned round once and read from its end; each step goes on where the last one stopped.
    backwards = title[::-1]
    emoji: list[str] = []
    at = 0
    while True:
        start = at
        shorts = _SHORTS_TAIL.match(backwards, at)
        if shorts:
            at = shorts.end()
        match = _EMOJI_TAIL.match(backwards, at)
        if match:
            emoji.append(title[len(title) - match.end():len(title) - at].strip())
            at = match.end()
        at = _SPACES.match(backwards, at).end()
        if at == start:
            return title[:len(title) - at], " ".join(reversed(emoji))


def _strip_full_stop(text: str) -> str:
    if text.endswith(".") and not text.endswith("..") and not _DOTTED_ABBREVIATION.search(text):
        return text[:-1].rstrip()
    return text


def _add_question_mark(text: str) -> str:
    # With two sentences only the last one can take the mark.
    if not _is_real_question(_sentences(text)[-1]):
        return text
    if re.search(r"\?[\"'\u201d\u2019)\]]+$", text):
        return text
    if _DOTTED_ABBREVIATION.search(text):
        return text + "?"
    return text[:len(text) - _ending(text, _STOPS_AND_SPACES)] + "?"


def _pick_emoji(rule: dict, texts: list[str]) -> str:
    """The first text that holds a listed word decides; the title is the first text.

    With ``"read": "title"`` only the title is read. A word of the script says
    what one scene shows, not what the video is about: one "midnight" in a
    film about silence between friends put fireworks on every title.
    """
    by_word = rule.get("by_word")
    if isinstance(by_word, dict):
        if str(rule.get("read") or "").strip().lower() == "title":
            texts = texts[:1]
        for text in texts:
            for word, emoji in by_word.items():
                if emoji and _contains_word(text, str(word)):
                    return str(emoji).strip()
    return str(rule.get("default") or "").strip()


def _shape(title: str, origin: str, rules: dict, limit: int | None, texts: list[str]) -> str:
    """Shape one title. The creator's own idea only gets an emoji, if it has none."""
    text = " ".join(title.split())
    if origin == YOUR_IDEA:
        return text if not text or _EMOJI.search(text) else _with_emoji(text, "", rules, limit, texts)
    text, tail = _split_tail(text)
    if origin != ON_SCREEN:
        text = _strip_full_stop(text)
    if not text:
        return tail
    if rules.get("digits"):
        text = _use_digits(text)
    if rules.get("case") == "title":
        text = _title_case(text)
    if rules.get("question_mark"):
        text = _add_question_mark(text)
    return _with_emoji(text, tail, rules, limit, texts)


def _with_emoji(text: str, tail: str, rules: dict, limit: int | None, texts: list[str]) -> str:
    emoji_rule = rules.get("emoji")
    if not tail and isinstance(emoji_rule, dict) and not _EMOJI.search(text):
        tail = _pick_emoji(emoji_rule, [text, *texts])
    full = f"{text} {tail}".strip()
    # The words matter more than the emoji: drop it when only the emoji is too much.
    return text if limit is not None and len(text) <= limit < len(full) else full


# --- titles from the film itself ----------------------------------------------

def _first_line(script: str) -> str:
    """The first spoken sentence, or the first two when the first is very short."""
    # Nothing after the last "]" can be a stage direction, so a script of "[" alone is not searched for one.
    directions = script.rfind("]") + 1
    spoken = re.sub(r"\[[^\]]*\]", " ", script[:directions]) + script[directions:]
    sentences = [line for part in re.split(r"\n\s*\n", spoken) for line in _sentences(part) if _words(line)]
    if not sentences:
        return ""
    first = _strip_full_stop(sentences[0])
    if len(first) >= _SHORT_SENTENCE or len(sentences) == 1:
        return first
    joint = sentences[0] if re.search(r"[.?!\u2026,:;][\"'\u201d\u2019)]*$", sentences[0]) else f"{sentences[0]}."
    return f"{joint} {_strip_full_stop(sentences[1])}"


def _sentence_case(text: str, script: str) -> str:
    """Turn words shown in capitals into a sentence; names keep the script's capitals."""
    tokens = text.split()
    lettered = [token for token in tokens if any(char.isalpha() for char in token)]
    in_capitals = not any(char.islower() for char in text)
    if not in_capitals and not all(_capital(token) == token for token in lettered):
        return " ".join(tokens)
    names: dict[str, str] = {}
    for sentence in _sentences(script):
        for token in sentence.split()[1:]:
            word = _split_token(token)[1]
            if any(char.isupper() for char in word):
                names.setdefault(word.lower(), word)
    out = []
    at_start = True
    for token in tokens:
        lead, word, trail = _split_token(token)
        lower = word.lower()
        if lower in names:
            word = names[lower]
        elif in_capitals or word.istitle():
            word = lower
        if re.match(r"i(?:['\u2019]|$)", word):
            word = f"I{word[1:]}"
        out.append(f"{lead}{_capital(word) if at_start else word}{trail}")
        at_start = _ends_sentence(token)
    return " ".join(out)


# --- ranking ------------------------------------------------------------------

def _is_spoiler(title: str, quote: str) -> bool:
    quote_words = _words(quote)
    if len(quote_words) <= 4:
        return False
    title_words = _words(title)
    if title_words == quote_words:
        return True
    content = {word for word in quote_words if sum(char.isalnum() for char in word) > 3}
    # Whole numbers, so exactly 70 percent counts.
    return bool(content) and 10 * len(content & set(title_words)) >= 7 * len(content)


def _suits_style(title: str, style: object) -> bool:
    if style not in ("tease", "question"):
        return True
    text = _split_tail(title)[0]
    if _is_real_question(text) or re.search(r"\?[\"'\u201d\u2019)\]]*$", text):
        return True
    return style == "tease" and not _YOU_WORDS.isdisjoint(_words(title))


def style_titles(
    titles: list[str],
    *,
    profile: dict,
    exact_quote: str = "",
    on_screen_text: str = "",
    script: str = "",
    own_ideas: Sequence[str] = (),
    context: str = "",
    keep_back: Sequence[str] = (),
) -> dict:
    """Rank and shape already-approved titles for one channel. Never changes what a title says.

    ``profile["title"]`` holds the rules; a missing key turns that rule off.
    ``own_ideas`` are the creator's own titles and keep their wording. With the
    ``own_words`` rule the film's first line and its on-screen words join the
    list. ``context`` is only read to choose an emoji, and like the script and
    the words on screen it is not read at all when the emoji rule says
    ``"read": "title"``.

    ``keep_back`` are people or things the creator asked not to be named
    (see ``analysis.keep_back``). A title that names one is put last, like a
    title that gives the closing line away, with its own reason. This is the
    only way a title is checked for telling a story's turn: the app cannot
    know what the turn is unless it is told.

    Returns ``title`` (the best), ``titles`` (all, shaped, best first),
    ``origins`` (where each title came from, in the same order), ``moved_down``
    (titles put lower because they are too long or give the ending away) and
    ``notes`` (short sentences for the creator). The order is: titles that fit,
    longer ones, then those that give the ending away; inside each part, the
    creator's ideas, the first line, the tool's titles, the words on screen.
    ``max_chars`` counts the shaped title with its emoji; a title of exactly
    that length fits.
    """
    rules = (profile or {}).get("title")
    rules = rules if isinstance(rules, dict) else {}
    limit = rules.get("max_chars")
    limit = limit if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 else None

    on_screen_text, script = on_screen_text or "", script or ""
    texts = [on_screen_text, script, context or ""]
    ideas = [own_ideas] if isinstance(own_ideas, str) else own_ideas or ()

    # In ranking order, so the better placed of two equal titles is the one kept.
    candidates = [(idea, YOUR_IDEA) for idea in ideas]
    if rules.get("own_words"):
        candidates.append((_first_line(script), FIRST_LINE))
    candidates += [(title, THE_TOOL) for title in titles or []]
    if rules.get("own_words"):
        candidates.append((_sentence_case(on_screen_text, script), ON_SCREEN))

    kept_terms = parse_terms([keep_back] if isinstance(keep_back, str) else list(keep_back or ()))
    rows: list[dict] = []
    seen: set[str] = set()
    for original, origin in candidates:
        if not isinstance(original, str):
            continue
        shaped = _shape(original, origin, rules, limit, texts)
        # An idea keeps its number words, so compare it as the tool would write it.
        key = " ".join(_words(_use_digits(shaped) if rules.get("digits") else shaped)) or shaped
        if not key or key in seen:
            continue
        seen.add(key)
        kept_back = bool(kept_terms) and bool(named_term(original, kept_terms))
        rows.append({
            "title": shaped,
            "origin": origin,
            # Either reason puts a title last; "why" is the one shown.
            "spoiler": kept_back or (bool(rules.get("avoid_whole_quote")) and _is_spoiler(original, exact_quote or "")),
            "why": KEPT_BACK_REASON if kept_back else SPOILER_REASON,
            "too_long": limit is not None and len(shaped) > limit,
            "off_style": origin == THE_TOOL and not _suits_style(shaped, rules.get("style")),
        })

    if not rows:
        return {"title": "", "titles": [], "origins": [], "moved_down": [],
                "notes": ["There are no titles to rank."]}

    rows.sort(key=lambda row: (
        row["spoiler"], row["too_long"], _ORIGIN_ORDER.index(row["origin"]), row["off_style"]))
    notes: list[str] = []
    spoilers = [row for row in rows if row["spoiler"]]
    named = any(row["why"] == KEPT_BACK_REASON for row in spoilers)
    if len(spoilers) == len(rows):
        notes.append(
            "Every title gives the ending away or names what you asked to keep back. Write one that does neither."
            if named else
            "Every title gives the closing line away. Write one that keeps the ending back.")
    # Too long, and placed below a title that fits. A spoiler keeps its own reason.
    long_rows: list[dict] = []
    if limit is not None:
        fitting = [row for row in rows if not row["too_long"]]
        if not fitting:
            notes.append(f"No title fits this channel's {limit} characters; shorten the first one by hand.")
        elif any(not row["spoiler"] for row in fitting):
            long_rows = [row for row in rows if row["too_long"] and not row["spoiler"]]
        elif len(spoilers) < len(rows):
            notes.append(
                f"The only titles within {limit} characters "
                + ("give the ending away or name what you asked to keep back, " if named
                   else "give the closing line away, ")
                + "so a longer one is first.")
    if long_rows:
        count = len(long_rows)
        start, end = ("1 title is", "was") if count == 1 else (f"{count} titles are", "were")
        notes.append(f"{start} longer than this channel's {limit} characters and {end} moved down.")
    return {
        "title": rows[0]["title"],
        "titles": [row["title"] for row in rows],
        "origins": [row["origin"] for row in rows],
        "moved_down": [
            *({"title": row["title"], "reason": f"longer than {limit} characters"} for row in long_rows),
            *({"title": row["title"], "reason": row["why"]} for row in spoilers),
        ],
        "notes": notes,
    }
