"""The upload steps that decide more than the copy does (contract 3.7).

A title, description and tags are what this tool writes, and YouTube names
them only for search matching, accuracy and policy. What YouTube names for the
Shorts feed happens in the video and in the upload form: the opening seconds,
the language settings, the altered-content answer, captions. This module turns
the sourced sheet (docs/YOUTUBE_SHORTS_GUIDANCE.md) into a short list a creator
can act on for one video.

It is a pure function: no network, no database, no score. Every item carries
the page of YouTube's guidance it rests on. Where YouTube publishes no rule or
number, the item says so instead of inventing one.
"""

from __future__ import annotations

import re
from typing import Any, Iterator

from win_engine.analysis.language_engine import build_language_strategy
from win_engine.analysis.public_video_check import (
    CREDITS_MIN_CHARS,
    CREDITS_SHARE,
    DESCRIPTION_MAX_CHARS,
    FIRST_LINE_ISSUE_WORDS,
    FIRST_LINE_MIN_CHARS,
    FIRST_LINE_MIN_WORDS,
    FIXED_TAGS,
    HASHTAG_MAX,
    SRC_ADVANCED_FEATURES,
    SRC_AI_DISCLOSURE,
    SRC_DESCRIPTION_TIPS,
    SRC_HASHTAGS,
    SRC_KIDS,
    SRC_MONETIZATION,
    SRC_PERFORMANCE_FAQ,
    SRC_RELATED_VIDEO,
    SRC_RELATED_VIDEO_GUIDE,
    SRC_SHORTS_ANALYTICS,
    SRC_SHORTS_LINKS,
    SRC_SHORTS_RANKING,
    SRC_TAGS,
    SRC_TITLE_TIPS,
    SRC_TRANSLATIONS,
    SRC_VIDEO_API,
    SRC_VIDEO_LANGUAGE,
    TAG_MAX_CHARS,
    TAGS_MAX_CHARS,
    description_facts,
    hashtag_count_words,
    hashtag_counts,
    language_name,
    script_counts,
    tag_facts,
)
from win_engine.analysis.source_cues import is_short_video
from win_engine.analysis.source_fidelity import source_is_hypothetical

# How the app's forms and the creator name a language, as the code YouTube uses.
# Tanglish is Tamil and Hinglish is Hindi, each written in Latin letters.
_LANGUAGE_CODES = {
    "english": "en", "en": "en", "tamil": "ta", "ta": "ta", "tanglish": "ta", "hindi": "hi", "hi": "hi",
    "hinglish": "hi", "hinglish_or_hindi": "hi", "telugu": "te", "te": "te", "malayalam": "ml", "ml": "ml",
    "kannada": "kn", "kn": "kn", "bengali": "bn", "bn": "bn", "marathi": "mr", "mr": "mr", "spanish": "es",
    "es": "es", "spanish_like": "es", "french": "fr", "fr": "fr", "german": "de", "de": "de",
}
# Answers that mean the creator did not say.
_NOT_GIVEN = frozenset({"", "auto", "unknown", "other", "none"})
# Languages with a script of their own, so that Latin letters under them may be a romanised title.
_OWN_SCRIPT_LANGUAGES = frozenset({"ta", "hi", "te", "ml", "kn", "bn", "mr"})
_DEVANAGARI_LANGUAGES = frozenset({"hi", "mr", "ne", "sa"})
_SCRIPT_WORDS = {"latin": "Latin letters", "tamil": "Tamil script", "devanagari": "Devanagari script", "other": "another script"}
# Languages that are, by name, another language written in Latin letters.
_ROMANISED_LANGUAGE_NAMES = frozenset({"hinglish", "tanglish", "hinglish_or_hindi"})
# Words that only an English sentence is built from.
_ENGLISH_ONLY_WORDS = frozenset({
    "of", "and", "what", "why", "how", "your", "you", "this", "that", "with", "for", "does", "if", "it", "inside",
    "from", "when", "who", "can", "could", "will", "not", "by", "was", "has", "have", "would", "should", "about",
    "into", "than", "after", "before", "a", "an", "its", "their", "they", "there", "these", "those", "but", "every",
    "never", "without", "did", "were", "been", "which", "where", "while", "because", "until", "between", "during",
    "through", "each", "any", "some", "most", "more", "it's", "isn't", "don't", "doesn't", "can't", "won't",
    "didn't", "you're", "what's", "here's", "that's",
})
# English function words that are everyday Hindi or Tamil words too once those are written in
# Latin letters: "to" (तो), "do" (दो), "is" (इस), "the" (थे), "in" (इन), "are" (अरे), "me" (में),
# "on la" and the rest. They cannot show that a title is English. They do count toward how much
# of a title is function words once two words from the list above have shown that it is.
_SHARED_FUNCTION_WORDS = frozenset({
    "to", "do", "is", "the", "in", "on", "we", "be", "at", "my", "are", "or", "so", "me", "he",
})
# How much of an English title is function words, at the least (this tool's own lines): two
# English-only words and 40%, or, in a title with no Hindi or Tamil everyday word at all, one
# English-only word and a third ("Why NYC floods").
_ENGLISH_FUNCTION_SHARE = 0.4
_SHORT_ENGLISH_FUNCTION_SHARE = 1 / 3
# Everyday Hindi and Tamil words as they are usually spelled in Latin letters, none of them an
# English word. Two different ones in a title say it is that language romanised.
_ROMANISED_WORDS = {
    "hi": frozenset({
        "hai", "hain", "kya", "kyun", "kyon", "kyu", "kaise", "kaisa", "nahi", "nahin", "aur", "agar", "yeh", "woh",
        "ke", "ki", "ka", "ko", "bhi", "tha", "thi", "hota", "hoti", "hote", "hoga", "hogi", "raha", "rahi", "rahe",
        "kuch", "koi", "ek", "tum", "aap", "mera", "meri", "mere", "tera", "teri", "apna", "apni", "sab", "jab", "kab",
        "kabhi", "phir", "lekin", "mein", "sirf", "bahut", "bohot", "kyunki", "isliye", "toh", "gaya", "gayi", "karo",
        "karna", "karte", "jaye", "jaaye", "raaz", "dil", "cheez", "cheezein", "insaan", "duniya", "zindagi", "pyaar",
        "dost", "gayab", "batata", "hoon", "teen", "baat", "yaar", "wala", "wali", "liye", "saath", "abhi", "kaun",
    }),
    "ta": frozenset({
        "enna", "oru", "illa", "illai", "irukku", "irukka", "irukkum", "irundha", "irundhal", "irundhaal", "ithu",
        "idhu", "athu", "adhu", "unga", "ungal", "ungalukku", "neenga", "naanga", "epdi", "eppadi", "aagum",
        "pannunga", "pannina", "theriyuma", "theriyum", "intha", "indha", "antha", "andha", "namma", "romba",
        "konjam", "mattum", "venum", "vendam", "eppo", "enga", "yaaru", "paarunga", "mudiyum", "mudiyuma", "naal",
        "aana", "aanaal", "ellam", "ellaam", "ivlo", "evlo", "evvalavu", "thaan", "dhaan", "kooda", "illama",
        "nadakkum", "sollunga", "kandippa", "udambu", "maarum", "aarambikkum", "thoongaama",
    }),
}

# How a video is described when it is plainly not footage. Whole style words only:
# "painting a wall", "a stylish shot", "clips that illustrate the point", "a long
# drawn out take" and "at a whiteboard" describe filmed things.
_ANIMATED = re.compile(
    r"\b(?:animat\w+|cartoon\w*|anime|manga|2d|hand[- ]drawn|illustrated|illustrations?|watercolou?rs?|"
    r"oil[- ]paint(?:ing|ed)|painterly|painted\s+(?:style|look|scenes?|backgrounds?)|impasto|ukiyo-?e|"
    r"paper[- ](?:cut\w*|collage)|collage\s+(?:style|animation)|stop[- ]motion|claymation|pixel[- ]art|low[- ]poly|"
    r"motion[- ]graphics?|infographics?|kinetic\s+typography|whiteboard\s+animation|stick[- ]figures?|storybook|"
    r"line[- ]art|cel[- ]shad\w+|comic[- ](?:book|style|strip)|sketch\s+(?:style|animation)|"
    r"vector\s+(?:art|style|animation|graphics?|illustrations?)|text[- ]only|stylised|stylized)\b",
    re.IGNORECASE,
)
# "Not realistic" in the creator's own words: "avoid a photorealistic look", "without photorealistic
# textures", "rather than photorealistic", "nothing photorealistic", "far from lifelike" rule the
# look out, so the word after them is no cue that the picture looks real.
_NOT_REALISTIC = re.compile(
    r"\b(?:not|non|never|no|nothing|without|avoid\w*|isn'?t|aren'?t|doesn'?t|don'?t|rather\s+than|instead\s+of|"
    r"far\s+from)\b[\s-]+(?:\w+\s+){0,3}?"
    r"(?:(?:photo[- ]?|hyper[- ]?|ultra[- ]?)?realistic|photo[- ]?real\b|(?:photo[- ]?)?realism|life[- ]?like|"
    r"look\w*\s+real\b)|\bunrealistic\b",
    re.IGNORECASE,
)
# Words that say a viewer could take the picture for real footage.
_REALISTIC_STRONG = re.compile(
    r"\b(?:photo[- ]?real\w*|hyper[- ]?real\w*|ultra[- ]?real\w*|looks?\s+(?:like\s+)?real|real[- ]looking|"
    r"indistinguishable|life[- ]?like)\b",
    re.IGNORECASE,
)
_REALISTIC_MILD = re.compile(r"\b(?:realistic|realism|true[- ]to[- ]life)\b", re.IGNORECASE)
_REAL_FOOTAGE = re.compile(
    r"\b(?:footage|filmed|filming|camera|shot\s+on|vlog\w*|screen[- ]record\w+|gameplay|b-?roll|stock\s+(?:video|clips?)|"
    r"drone|live[- ]action|photograph\w*|photos?)\b",
    re.IGNORECASE,
)
# A real person's face or voice made to do something: the first case YouTube's rule names.
# Read only where the creator describes the production (visual_requirements, creator_intent,
# content_constraints), never in the script: a script can be about deepfakes, about a phone that
# is "a clone of" another, or about scammers impersonating bank staff.
_IMITATION = re.compile(
    r"\b(?:deep[- ]?fakes?|face[- ]?swap\w*|voice[- ]clon\w+|cloned\s+voice|clon(?:e|ed|ing)\s+of|impersonat\w+)\b",
    re.IGNORECASE,
)
_OWN_VOICE = re.compile(r"\b(?:my|own)\s+voice\b", re.IGNORECASE)
_REAL_PERSON = re.compile(
    r"\b(?:real\s+(?:person|people|politician|celebrity)|celebrit\w+|politicians?|president|prime\s+minister|"
    r"likeness|look[- ]?alike)\b",
    re.IGNORECASE,
)
# "Suno" alone is a Hindi word ("listen"), so a music tool counts only when named as one:
# "Suno AI", "made with Suno", "a Suno track".
_AI_MUSIC = re.compile(
    r"\b(?:ai[- ](?:generated\s+|made\s+|composed\s+)?(?:music|songs?|tracks?|soundtracks?)|generated\s+(?:music|songs?)|"
    r"(?:suno|udio)(?:\s+ai|\.ai|\.com)|(?:made|generated|created|composed|produced)\s+(?:with|by|in|on|using)\s+"
    r"(?:suno|udio)|(?:suno|udio)[- ](?:songs?|music|tracks?))\b",
    re.IGNORECASE,
)
_AI_VOICE = re.compile(
    r"\b(?:ai[- ]voice\w*|ai[- ]narrat\w+|ai[- ]generated\s+(?:voice|narration)|text[- ]to[- ]speech|tts|"
    r"synthetic\s+voice|generated\s+voice|voice[- ]clon\w+|cloned\s+voice|eleven\s?labs)\b",
    re.IGNORECASE,
)
# An audience of children, as a creator names one: by word, by school, or by an age of twelve or
# under. An age is an age only when nothing says otherwise: "aged 12 years" in an oak cask, "a 10
# year mortgage" and "in under 5 minutes" are not children.
_FOR_CHILDREN = re.compile(
    r"\b(?:kids?|schoolchildren|children|child|toddlers?|preschool\w*|nursery|kindergarten|babies|baby|"
    r"(?:school|primary|elementary)[\s-]+(?:school\s+)?(?:kids|students?|pupils?)(?:\s+aged?\s+\d{1,2})?|"
    r"age[ds]?\s+(?:1[0-2]|[1-9])(?![\d+])(?!\s+(?:years?|months?|weeks?|days?|hours?)\b(?!\s+old))"
    r"(?:\s*(?:to|-|\u2013)\s*\d{1,2})?|"
    r"(?:1[0-2]|[1-9])[\s-]+years?[\s-]+olds?|under[\s-]+(?:1[0-3]|[1-9])\s+years?(?:\s+old)?)\b",
    re.IGNORECASE,
)
# A cue the creator denies is not a cue: "no real people shown", "not a real person", "Not for kids."
# The denial reaches at most three words ahead and never past a comma or a full stop. "Not only
# for kids" and "not just celebrities" deny nothing.
_NEGATOR = (
    r"\b(?:no|not|non|never|without|isn'?t|aren'?t|doesn'?t|don'?t|won'?t|cannot|can'?t)\b(?!\s+(?:only|just)\b)"
    r"[\s-]+(?:[\w'\u2019-]+\s+){0,3}?"
)


def _denied(pattern: re.Pattern[str]) -> re.Pattern[str]:
    """A cue with a denial in front of it; a second cue word right behind belongs to the same denial
    ("without any celebrity likeness")."""

    return re.compile(f"{_NEGATOR}(?:{pattern.pattern})(?:[\\s-]+(?:{pattern.pattern}))*", re.IGNORECASE)


_IMITATION_DENIED = _denied(_IMITATION)
_REAL_PERSON_DENIED = _denied(_REAL_PERSON)
_AI_MUSIC_DENIED = _denied(_AI_MUSIC)
_FOR_CHILDREN_DENIED = _denied(_FOR_CHILDREN)
# In the script itself only an explicit address to children counts: a script can mention children without being for them.
_SCRIPT_FOR_CHILDREN = re.compile(
    r"\bnursery\s+rhymes?\b|\bfor\s+(?:toddlers|kids|children|babies|preschoolers)\b|\bkids?\s+songs?\b"
    r"|\bbedtime\s+stor(?:y|ies)\s+for\b|\u0b95\u0bc1\u0bb4\u0ba8\u0bcd\u0ba4\u0bc8\u0b95\u0bb3\u0bc1\u0b95\u0bcd\u0b95",
    re.IGNORECASE,
)
_SCRIPT_LABEL = re.compile(
    r"^\W*(?:script|voice[- ]?over|vo|narration|narrator|hook|line|dialogue|text|quote)\s*(?:\d+\s*)?:\s*",
    re.IGNORECASE,
)
_DIRECTION_LINE = re.compile(
    r"^\W*(?:visuals?|scene|shot|b-?roll|music|sfx|sound|on[- ]screen(?:\s+text)?|caption|duration|format)"
    r"\s*(?:\d+\s*)?:",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[.!?\u0964][\"'\u201d\u2019]*\s+")
# A first sentence shorter than this ("Wait.", "Stop scrolling.") is quoted together with the next one.
OPENING_MIN_WORDS = 5
# A full stop after one of these does not end the sentence.
_ABBREVIATIONS = frozenset({"mr", "mrs", "ms", "dr", "st", "vs", "no", "prof", "jr", "sr", "u.s", "u.k", "e.g", "i.e"})
# Gate notes that say this package repeats the shape of recent ones.
_TEMPLATE_CODES = frozenset({"generic_template", "recent_title_repetition", "repeated_emoji_template"})

_AI_RULE = (
    "YouTube's rule: answer Yes when realistic-looking content shows something that did not happen (a real person "
    "saying or doing what they did not, altered footage of a real event or place, or a realistic scene that never "
    "occurred), and when AI-generated music is the main focus. No is correct for clearly unrealistic or fully "
    "animated work, and using AI only to help with the script, title, thumbnail or captions needs no disclosure."
)
_AI_VOICE_NOTE = (
    " On the voice: YouTube does not say whether a text-to-speech voice that is not your own needs disclosure in an "
    "animated video; a clone of your own voice does not."
)
_AI_REASSURANCE = " A Yes adds a label to the video; YouTube says disclosure alone does not limit audience or monetization."

_STATUS_ORDER = {"action": 0, "check": 1, "ok": 2, "info": 3}


def _item(item_id: str, label: str, status: str, detail: str, source: str) -> dict[str, str]:
    return {"id": item_id, "label": label, "status": status, "detail": detail, "source": source}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _article(word: str) -> str:
    return "an" if word[:1].casefold() in "aeiou" else "a"


def _quote(text: str, limit: int = 140) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return f'"{text if len(text) <= limit else text[:limit - 1].rstrip() + "…"}"'


def _matched(pattern: re.Pattern[str], text: str) -> str:
    """The most telling word a pattern finds: "animated" rather than "2D"."""

    return max((match.group(0).casefold() for match in pattern.finditer(text)), key=len, default="")


def _spoken_sentences(script: Any) -> Iterator[str]:
    """The script's spoken sentences in order, stage directions and labels left out."""

    for raw in str(script or "").splitlines():
        line = raw.strip()
        if not line or _DIRECTION_LINE.match(line) or re.fullmatch(r"[\[(].*[\])]", line):
            continue
        line = _SCRIPT_LABEL.sub("", line)
        start = 0
        for end in _SENTENCE_END.finditer(line):
            # The word before the full stop; a short slice is enough to tell an abbreviation.
            before = re.split(r"\s", line[max(start, end.start() - 12):end.start()])[-1].strip("\"'\u201c\u201d(").casefold()
            # "Dr. Kumar", "U.S. troops" and "1. First point" go on past the full stop.
            if before in _ABBREVIATIONS or len(before) <= 1 or before.isdigit():
                continue
            sentence = line[start:end.start() + 1].strip(" \"'\u201c\u201d")
            start = end.end()
            if sentence:
                yield sentence
        rest = line[start:].strip(" \"'\u201c\u201d")
        if rest:
            yield rest


def opening_line(script: Any) -> str:
    """The first thing said: the script's first sentence, stage directions and labels left out."""

    return next(_spoken_sentences(script), "")


def opening_lines(script: Any) -> str:
    """What the script opens with, as the checklist quotes it.

    The first sentence; and the second with it when the first is under
    OPENING_MIN_WORDS words. "Wait." or "Look at this." alone tells the
    creator nothing about which opening is meant.
    """

    sentences = _spoken_sentences(script)
    first = next(sentences, "")
    if not first or len(first.split()) >= OPENING_MIN_WORDS:
        return first
    return f"{first} {next(sentences, '')}".strip()


# --- What the brief says about the video ---

def _spoken_language(brief: dict[str, Any], script: str) -> dict[str, Any]:
    """The narration's language: the creator's own choice first, the script's text second."""

    if _text(brief.get("voice_over")).casefold() == "none":
        return {"code": None, "name": "", "narrated": False, "basis": "brief"}
    given = _text(brief.get("video_language") or brief.get("spoken_language")).casefold()
    chosen = _LANGUAGE_CODES.get(given) or _LANGUAGE_CODES.get(given.replace("_", "-").split("-", 1)[0])
    # "english" is the form's default, so it may only mean nobody changed it. A script
    # written in Tamil or Devanagari script says more than an untouched default does.
    script_name = max(script_counts(script).items(), key=lambda pair: pair[1], default=("", 0))[0]
    written_in = {"tamil": "ta", "devanagari": "hi"}.get(script_name)
    # The package language names what the video is in. "tanglish" and "hinglish" are Tamil and
    # Hindi in Latin letters, so the script's own letters cannot show it; when the spoken language
    # was not given (or is the untouched default), it is taken from there and said to be assumed.
    package_code = _LANGUAGE_CODES.get(_text(brief.get("language")).casefold())
    if (given in _NOT_GIVEN or chosen == "en") and not written_in and package_code in _OWN_SCRIPT_LANGUAGES:
        return {"code": package_code, "name": language_name(package_code), "narrated": True, "basis": "package"}
    if chosen and not (chosen == "en" and written_in):
        return {"code": chosen, "name": language_name(chosen), "narrated": True, "basis": "brief"}
    if given not in _NOT_GIVEN and not chosen:
        # A language this tool has no code for is still the creator's answer.
        return {"code": given, "name": given.title(), "narrated": True, "basis": "brief"}
    if not script.strip():
        return {"code": None, "name": "", "narrated": True, "basis": "unknown"}
    guessed = written_in or _LANGUAGE_CODES.get(str(build_language_strategy(script).get("primary_language")))
    return {"code": guessed, "name": language_name(guessed) if guessed else "", "narrated": True, "basis": "script"}


def _title_words(title: str) -> list[str]:
    return [word.casefold().replace("\u2019", "'") for word in re.findall(r"[A-Za-z]+(?:['\u2019][A-Za-z]+)?", title)]


def _romanised_words(title: str, code: str | None = None) -> set[str]:
    """The everyday Hindi or Tamil words in a Latin-letter title (of one language, or of either).

    A word in capitals inside an ordinary title is an abbreviation ("KO", "KA"), not one of them.
    """

    shouted = title.isupper()
    words = {word.casefold() for word in re.findall(r"[A-Za-z]+", title) if shouted or len(word) < 2 or not word.isupper()}
    lists = [_ROMANISED_WORDS[code]] if code in _ROMANISED_WORDS else list(_ROMANISED_WORDS.values()) if code is None else []
    return {word for known in lists for word in known if word in words}


def _reads_as_english(title: str, language: str = "") -> bool:
    """Whether a title in Latin letters is English rather than Hindi or Tamil spelled in Latin letters.

    ``language`` is the language the package was written in. "hinglish" or
    "tanglish" settles it: that title is not English, whatever words it
    shares with English. So do two everyday Hindi or Tamil words in the title.

    Otherwise a title is English when it has two different words that only
    English uses ("what", "your", "of") and function words make up at least
    40% of it. A short title with one such word is English too ("Why NYC
    floods"), but only when it holds no Hindi or Tamil everyday word and a
    third of it is function words. Both shares are this tool's own lines.

    Any one function word was enough before, and "to", "do", "is", "the",
    "in" and "on" are Hindi or Tamil words as well: "Agar insaan gayab ho
    jaye to kya hoga" was called an English title over Hindi narration.
    Those shared words can no longer show that a title is English.
    """

    if language.strip().casefold() in _ROMANISED_LANGUAGE_NAMES:
        return False
    words = _title_words(title)
    romanised = len(_romanised_words(title))
    if not words or romanised >= 2:
        return False
    english_only = {word for word in words if word in _ENGLISH_ONLY_WORDS}
    function_words = sum(1 for word in words if word in _ENGLISH_ONLY_WORDS or word in _SHARED_FUNCTION_WORDS)
    share = function_words / len(words)
    if len(english_only) >= 2 and share >= _ENGLISH_FUNCTION_SHARE:
        return True
    return romanised == 0 and bool(english_only) and share >= _SHORT_ENGLISH_FUNCTION_SHARE


def _written_language(brief: dict[str, Any], package: dict[str, Any], spoken: dict[str, Any]) -> dict[str, Any]:
    """The language and script the title is written in, read from the title itself."""

    title = _text(package.get("title"))
    counts = script_counts(title)
    total = sum(counts.values())
    unknown = {"code": None, "name": "", "script": None, "mixed": False, "romanised": False}
    if not total:
        return unknown
    ranked = sorted(counts, key=lambda name: counts[name], reverse=True)
    script = ranked[0]
    result = {**unknown, "script": script, "mixed": len(ranked) > 1 and counts[ranked[1]] / total >= 0.25}
    if script == "tamil":
        code = "ta"
    elif script == "devanagari":
        # Hindi, Marathi and Nepali share the script: the narration's language says which.
        code = spoken["code"] if spoken["code"] in _DEVANAGARI_LANGUAGES else "hi"
    elif script == "latin":
        # Latin letters: the language the package was written in says which one, unless
        # that language has its own script and the title reads as plain English.
        language = _text(brief.get("language")).casefold()
        code = _LANGUAGE_CODES.get(language, "en")
        if code in _OWN_SCRIPT_LANGUAGES:
            if _reads_as_english(title, language):
                code = "en"
            else:
                result["romanised"] = True
        elif code == "en" and spoken["code"] in _ROMANISED_WORDS and len(_romanised_words(title, spoken["code"])) >= 2:
            # "english" is the form's default. A title built from everyday words of the
            # narration's own language ("Oru naal thoongaama irundha enna aagum" over Tamil
            # narration) is that language in Latin letters, not an English title.
            code = spoken["code"]
            result["romanised"] = True
    else:
        return result
    return {**result, "code": code, "name": language_name(code)}


def looks_hypothetical(brief: dict[str, Any]) -> bool:
    """A "what if" or imagined scenario, going by the script or by what the creator restricted.

    The quality gate's own reading (source_fidelity.source_is_hypothetical),
    so the checklist and the gate never disagree about whether the video's
    main event is imagined.
    """

    return source_is_hypothetical(_text(brief.get("content")), brief)


def _sound_notes(brief: dict[str, Any]) -> str:
    """Where a creator says how the video is made, voiced or scored.

    Never the script: what a video says is not how it was made. A script
    about deepfakes, about "a clone of the original iPhone", about scammers
    impersonating bank staff, or one that opens "Suno, ek baat batata hoon"
    describes no imitation, AI voice or AI music in the video itself.
    """

    fields = ("visual_requirements", "content_constraints", "creator_intent")
    # A full stop between the fields, so that a denial in one never reaches a word in the next.
    return ". ".join(text for text in (_text(brief.get(field)) for field in fields) if text)


def _rows(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _codes(notes: list[Any]) -> set[str]:
    return {str(note["code"]) for note in notes if isinstance(note, dict) and note.get("code")}


# --- Items ---

def _first_seconds(script: str, narrated: bool, short: bool) -> dict[str, str]:
    opening = opening_lines(script)
    # A very short first sentence is quoted with the one after it.
    several = opening != opening_line(script)
    opens_with = (
        f"Your script opens with {'these lines' if several else 'this line'}: "
        f"{_quote(opening, 220 if several else 140)}"
    )
    if not short:
        return _item(
            "first_seconds", "The opening, and a title that matches it (this matters most)", "check",
            "This matters most. The rest of this checklist is written from YouTube's guidance for Shorts, and the "
            "brief does not describe a Short. For a longer video YouTube's advice is that the title must represent "
            "the video, because a misleading title makes viewers leave."
            + (
                f" {opens_with} Check that the title promises what that opening starts to deliver." if opening else ""
            ),
            SRC_TITLE_TIPS,
        )
    if opening:
        heard = "heard, and readable on screen," if narrated else "readable on screen"
        pointer = (
            f"{opens_with} This tool's suggestion, not a YouTube rule: let the first frame already show what "
            f"{'those lines are' if several else 'that line is'} about, and have {'them' if several else 'the line'} "
            f"{heard} from the first frame, with no logo, greeting or title card in front of it."
        )
    else:
        pointer = (
            "This tool has no script for this video, so it cannot point at your opening line. Its suggestion, not a "
            "YouTube rule: let the first frame already show the subject, with no logo, greeting or title card in "
            "front of it."
        )
    return _item(
        "first_seconds", "The first seconds of the video (this matters most)", "action",
        "This matters more than anything else on this list, and it is the one thing the title, description and tags "
        "cannot change. In the Shorts feed the viewer is shown the Short and stays or swipes, and YouTube's ranking "
        f"reads that choice first: chose to watch or swiped away, then how much of it they watched. {pointer} After "
        "upload, Stayed to watch in YouTube Studio shows whether the opening held.",
        SRC_SHORTS_RANKING,
    )


def _language(spoken: dict[str, Any], written: dict[str, Any]) -> dict[str, str]:
    spoken_name, written_name = spoken["name"], written["name"]
    in_script = _SCRIPT_WORDS.get(written["script"] or "", "")
    settings = (
        "In the upload form, the video language setting says what is spoken and the title and description language "
        "setting says what is written."
    )
    if written["mixed"]:
        return _item(
            "language", "Language: the title uses two scripts", "check",
            f"The title is written mostly in {in_script}, with words in another script. If those words are a name or "
            "a brand, there is nothing to change. If the title is in two languages, YouTube's own way to reach "
            "viewers in two languages is a translated title and description for each one, which it shows to viewers "
            f"who use that language. {settings}",
            SRC_TRANSLATIONS,
        )
    if not spoken["narrated"]:
        return _item(
            "language", "Language: no narration", "check",
            "The brief says this video has no narration. The video language setting describes what is spoken; with "
            "nothing spoken, choosing the language of the words on screen is this tool's suggestion. Set the title "
            f"and description language to {written_name or 'the language the title is written in'}.",
            SRC_VIDEO_LANGUAGE,
        )
    if not spoken["code"] or not written["code"]:
        return _item(
            "language", "Language: set what is spoken and what is written", "check",
            "This tool could not tell "
            f"{'what language is spoken' if not spoken['code'] else 'what language the title is written in'}. "
            f"{settings} Set each one truthfully. If they are different languages, YouTube's own remedy is a "
            "translated title and description in the spoken language; it documents no penalty for a difference.",
            SRC_VIDEO_LANGUAGE,
        )
    guessed = {
        "script": " (going by the script's text: the spoken language was not given)",
        "package": " (assumed from the package language: the spoken language was not given or is the form's default)",
    }.get(spoken["basis"], "")
    if spoken["code"] != written["code"]:
        return _item(
            "language", f"Language: narration in {spoken_name}, title in {written_name}", "action",
            f"The video is narrated in {spoken_name}{guessed}, and the title is written in {written_name}. YouTube "
            "documents no penalty for that, so no rule is broken. What YouTube provides for it: (1) Set the video "
            f"language setting to {spoken_name} (what is spoken) and the title and description language setting to "
            f"{written_name} (what is written), so each is described correctly. (2) Add {_article(spoken_name)} "
            f"{spoken_name} title and description as a translation: YouTube shows the matching version to viewers "
            "who use that language and says translated titles and descriptions may increase reach. (3) If the "
            f"channel has Advanced features, multi-language audio lets you add {_article(written_name)} "
            f"{written_name} voice track to the same Short.",
            SRC_TRANSLATIONS,
        )
    if written["romanised"]:
        return _item(
            "language", f"Language: {spoken_name}, with the title in Latin letters", "ok",
            f"The narration is {spoken_name}{guessed}, and the title reads as {spoken_name} written in Latin letters: "
            f"one language. Set both the video language and the title and description language to {spoken_name}. "
            "If the title is in fact English, set the title and description language to English instead.",
            SRC_VIDEO_LANGUAGE,
        )
    return _item(
        "language", f"Language: narration and title both {spoken_name}", "ok",
        f"The narration{guessed} and the title are both {spoken_name}. {settings} Set both to {spoken_name}: YouTube "
        "uses the video language to support captions and to help viewers find videos in their language.",
        SRC_VIDEO_LANGUAGE,
    )


def _ai_disclosure(brief: dict[str, Any]) -> dict[str, str]:
    # Only the creator's description of the picture says how the video looks. The script,
    # the proof and the thumbnail idea use the same words about other things.
    look = _text(brief.get("visual_requirements"))
    # How it is made, voiced and scored: the production notes, never the script (_sound_notes).
    sound = _sound_notes(brief)
    denied = bool(_NOT_REALISTIC.search(look))
    cleaned = _NOT_REALISTIC.sub(" ", look)
    animated = _matched(_ANIMATED, cleaned) or ("not realistic" if denied else "")
    strong = _matched(_REALISTIC_STRONG, cleaned)
    mild = _matched(_REALISTIC_MILD, cleaned)
    footage = _matched(_REAL_FOOTAGE, cleaned)
    # What the creator rules out is not a cue: "no deepfakes", "no real people shown", "no AI music".
    imitation = _matched(_IMITATION, _IMITATION_DENIED.sub(" ", sound))
    if imitation and _OWN_VOICE.search(sound) and not re.search(r"deep|face", imitation):
        imitation = ""  # cloning your own voice is one of the cases YouTube says needs no disclosure
    person = _matched(_REAL_PERSON, _REAL_PERSON_DENIED.sub(" ", look))
    music = _matched(_AI_MUSIC, _AI_MUSIC_DENIED.sub(" ", sound))
    hypothetical = looks_hypothetical(brief)
    voice_note = _AI_VOICE_NOTE if _AI_VOICE.search(sound) else ""
    label = 'The "Altered or synthetic content" (AI use) answer'
    described = (
        f"The brief describes the visuals as {_quote(look, 120)}." if look else "The brief does not describe the visuals."
    )
    cannot_see = "This tool cannot see the video, so it cannot pick for you."

    if imitation:
        # A word in the notes is not the video: the answer is Yes only if somebody real is imitated.
        return _item(
            "ai_disclosure", label, "check",
            f"Answer: Yes if a real person's face or voice is imitated in the video. The brief mentions "
            f"{_quote(imitation)}, and a real person made to say or do something they did not is the first case "
            "the rule names. If nobody real is imitated, the answer follows from how the video looks. "
            f"{described} {cannot_see} {_AI_RULE}{_AI_REASSURANCE}{voice_note}",
            SRC_AI_DISCLOSURE,
        )
    # A stated animated or illustrated style never gets the flat Yes: a word such as
    # "photorealistic lighting" beside "anime style" is a question for the creator, below.
    if strong and hypothetical and not animated:
        return _item(
            "ai_disclosure", label, "action",
            f"Answer: Yes. {described} That is a realistic-looking picture ({strong}) of something the script itself "
            f"treats as not having happened, which is the case the rule names. {_AI_RULE}{_AI_REASSURANCE}{voice_note}",
            SRC_AI_DISCLOSURE,
        )
    if (strong or mild) and hypothetical:
        return _item(
            "ai_disclosure", label, "check",
            "Answer: Yes if a viewer could take the scenes for real footage; No only if they are clearly animated "
            f"or stylised. {described} The script is about something that did not happen, and the visuals are "
            f"described as {strong or mild}, so this depends on how real the finished video looks. {cannot_see} "
            f"{_AI_RULE}{_AI_REASSURANCE}{voice_note}",
            SRC_AI_DISCLOSURE,
        )
    if person or music:
        reason = (
            f"The brief mentions {_quote(person)}: answer Yes if a real person is shown saying or doing something "
            "they did not, however the rest of the video looks."
            if person else
            f"The brief mentions {_quote(music)}: answer Yes if AI-generated music is the main focus of the video."
        )
        return _item(
            "ai_disclosure", label, "check",
            f"Answer: depends on one thing. {reason} Otherwise the answer follows from how the video looks. "
            f"{described} {cannot_see} {_AI_RULE}{_AI_REASSURANCE}{voice_note}",
            SRC_AI_DISCLOSURE,
        )
    if animated and not (strong or mild or footage):
        return _item(
            "ai_disclosure", label, "ok",
            f"Answer: No, as long as the finished video looks the way the brief describes it. {described} That is "
            f"not realistic footage ({animated}), and invented characters in an animated or illustrated video need "
            "no disclosure. The answer becomes Yes if a real person's face or voice is imitated, or if any scene "
            f"could be taken for real footage of something that did not happen. {_AI_RULE}{voice_note}",
            SRC_AI_DISCLOSURE,
        )
    if strong or mild or footage:
        return _item(
            "ai_disclosure", label, "check",
            "Answer: No if this is real footage you have not altered; Yes if AI or editing made any realistic-looking "
            f"scene, person or place show something that did not happen. {described} {cannot_see} "
            f"{_AI_RULE}{_AI_REASSURANCE}{voice_note}",
            SRC_AI_DISCLOSURE,
        )
    return _item(
        "ai_disclosure", label, "check",
        "Answer: No if the video is clearly animated, illustrated or your own unaltered footage; Yes if AI or editing "
        f"made a realistic-looking scene that did not happen. {described} {cannot_see} "
        f"{_AI_RULE}{_AI_REASSURANCE}{voice_note}",
        SRC_AI_DISCLOSURE,
    )


_QUOTE_FORMATS = frozenset({"quote", "quotes", "quote_short", "quote_shorts"})
# How a script marks words as somebody's: double quotation marks, or a line that credits them ("- Seneca").
_QUOTED_IN_SCRIPT = re.compile(r"[\"\u201c\u201d\u00ab\u00bb]|(?m:^\s*[-\u2013\u2014~]\s*\w)")


def _is_quote_short(brief: dict[str, Any], quote: str) -> bool:
    """Whether the video is a Short built on a quotation.

    The brief's ``exact_quote`` is filled in from the script when the creator
    gave none, and for an explainer or a tutorial that is only the script's
    opening lines. Such an inferred "quote" counts only when the script itself
    marks words as quoted; a long video is never a quote Short.
    """

    if _text(brief.get("video_format")).casefold() in _QUOTE_FORMATS:
        return True
    script = _text(brief.get("content"))
    if not quote or not is_short_video(script, brief):
        return False
    provenance = brief.get("field_provenance")
    entry = provenance.get("exact_quote") if isinstance(provenance, dict) else None
    inferred = isinstance(entry, dict) and entry.get("source") == "inferred"
    return not inferred or bool(_QUOTED_IN_SCRIPT.search(script))


def _originality(brief: dict[str, Any], gate: dict[str, Any]) -> dict[str, str] | None:
    reasons: list[str] = []
    quote = _text(brief.get("exact_quote"))
    # Only a quote Short is "built on a quotation": an explainer or a tutorial with no quote is not.
    if _is_quote_short(brief, quote):
        reasons.append(f"it is built on a quotation ({_quote(quote, 80)})" if quote else "it is built on a quotation")
    if _AI_VOICE.search(_sound_notes(brief)):
        reasons.append("it uses a text-to-speech or AI voice")
    rejected = [note for candidate in _rows(gate.get("rejected_candidates")) if isinstance(candidate, dict)
                for note in _rows(candidate.get("issues"))]
    if _codes([*_rows(gate.get("warnings")), *_rows(gate.get("issues"))]) & _TEMPLATE_CODES:
        reasons.append("its title follows the pattern of recent packages")
    elif _codes(rejected) & _TEMPLATE_CODES:
        # The title that shipped is a different one; the writer still reached for the recent pattern.
        reasons.append("a title the quality gate rejected for this video followed the pattern of recent packages")
    if not reasons:
        return None
    listed = reasons[0] if len(reasons) == 1 else ", ".join(reasons[:-1]) + " and " + reasons[-1]
    return _item(
        "originality", "Originality: YouTube's rule on repetitive, template-made videos", "check",
        f"This video has a shape that is easy to repeat: {listed}. That is allowed; YouTube bans neither AI voices "
        "nor animation. What its monetization policy does not pay for is content that looks template-made or "
        "interchangeable from video to video. Its examples are image slideshows or scrolling text with little "
        "narrative or commentary, the same storyline template reused, and videos that only read out material the "
        "creator did not write. What it counts as original: your own script, story or commentary, with substance "
        "that differs from video to video (the same intro and outro are fine). So check two things: that this video "
        f"adds something of yours beyond the {'quotation' if quote else 'template'}, and that it does not look and "
        "sound the same as your recent uploads. The policy is judged across the channel, not on one video.",
        SRC_MONETIZATION,
    )


def _made_for_kids(brief: dict[str, Any]) -> dict[str, str]:
    fields = ("target_audience", "creator_intent", "viewer_promise", "content_constraints")
    # A full stop between the fields, so that a denial in one never reaches a word in the next.
    audience = ". ".join(text for text in (_text(brief.get(field)) for field in fields) if text)
    # "Not for kids. Adults only." names children only to rule them out.
    ruled_out = _FOR_CHILDREN_DENIED.search(audience)
    cue = (_matched(_FOR_CHILDREN, _FOR_CHILDREN_DENIED.sub(" ", audience))
           or _matched(_SCRIPT_FOR_CHILDREN, _text(brief.get("content"))))
    factors = (
        "YouTube asks for this answer on every video. It looks at child-appealing characters or toys, child actors, "
        "simple language aimed at children and marketing to children, and it lists animation that appeals to "
        "everyone as general audience."
    )
    if cue:
        return _item(
            "made_for_kids", "Made for kids answer", "check",
            f"Answer: Yes if children are the main audience; No if the video is for a general audience that happens "
            f"to include them. The brief mentions {_quote(cue)}, so decide this one deliberately. {factors}",
            SRC_KIDS,
        )
    basis = (
        f"The brief says the video is not for them ({_quote(ruled_out.group(0))})." if ruled_out
        else "Nothing this tool read in the brief says they are."
    )
    return _item(
        "made_for_kids", "Made for kids answer", "check",
        f"Answer: No, unless children are the main audience. {basis} {factors}",
        SRC_KIDS,
    )


def _captions(spoken: dict[str, Any], written: dict[str, Any], has_script: bool) -> dict[str, str]:
    purpose = (
        "YouTube uses the video language setting to support captions, so set that first. Adding captions is this "
        "tool's suggestion: none of the YouTube guidance it draws on says a captions file changes Shorts reach. "
        "Captions are for viewers who watch without sound; translated captions are for viewers who do not know "
        "the spoken language."
    )
    if not spoken["narrated"]:
        return _item(
            "captions", "Captions: nothing spoken to caption", "info",
            "The brief says there is no narration, so there is no speech to caption. The on-screen text already "
            "carries the words.",
            SRC_VIDEO_LANGUAGE,
        )
    spoken_name = spoken["name"] or "the spoken language"
    text_ready = " (your script is already the text)" if has_script else ""
    if spoken["code"] and written["code"] and spoken["code"] != written["code"]:
        return _item(
            "captions", f"Captions in {spoken_name}, and a translation in {written['name']}", "check",
            f"The narration is {spoken_name} and the title is {written['name']}, so a viewer who reads the title may "
            f"not follow the audio. Consider {spoken_name} captions{text_ready} and {_article(written['name'])} "
            f"{written['name']} translation of them. {purpose}",
            SRC_VIDEO_LANGUAGE,
        )
    return _item(
        "captions", "Captions (subtitles) file", "check",
        f"Consider a captions file in {spoken_name}{text_ready}. {purpose}",
        SRC_VIDEO_LANGUAGE,
    )


def _description(package: dict[str, Any], short: bool) -> dict[str, str]:
    description = _text(package.get("description"))
    label = "Description: first line, links and credits"
    scope = "YouTube names the description for search matching, not for the Shorts feed." if short else ""
    if not description:
        return _item(
            "description", label, "check",
            "The package has no description. YouTube's advice is to use the first lines to say what the video is, "
            f"and search matches a query against the description. {scope}".strip(),
            SRC_DESCRIPTION_TIPS,
        )
    info = description_facts(description)
    notes: list[str] = []
    sources: list[str] = []
    status = "check"
    # YouTube's own limits first. The package's own description was held to them by the quality
    # gate; the text with the channel footer joined on (with_upload_description_checked) was not.
    if len(description) > DESCRIPTION_MAX_CHARS:
        status = "action"
        label = f"Description: over YouTube's {DESCRIPTION_MAX_CHARS:,}-character limit"
        sources.append(SRC_VIDEO_API)
        notes.append(
            f"The description is {len(description):,} characters and YouTube's limit is {DESCRIPTION_MAX_CHARS:,}: "
            "shorten it before you upload."
        )
    total, different = hashtag_counts(package.get("title"), description)
    if total > HASHTAG_MAX:
        label = label if status == "action" else f"Description: more than {HASHTAG_MAX} hashtags"
        status = "action"
        sources.append(SRC_HASHTAGS)
        notes.append(
            f"The title and description carry {hashtag_count_words(total, different)}, counting every one written. "
            f"With more than {HASHTAG_MAX} hashtags on one video YouTube ignores every hashtag on it: remove some."
        )
    if info["urls"] and short:
        sources.append(SRC_SHORTS_LINKS)
        count = len(info["urls"])
        notes.append(
            f"The description has {count} link{'s' if count != 1 else ''}. Links typed into a Shorts description are "
            "not clickable (only @mentions and #hashtags are), so do not use one as your call to action; a link "
            "that a licence requires can stay."
        )
    if info["credit_chars"] >= CREDITS_MIN_CHARS and info["credit_share"] >= CREDITS_SHARE:
        notes.append(
            f"About {info['credit_chars']:,} of its {info['text_chars']:,} characters are credits or licence text "
            f"(this tool's own line is {CREDITS_MIN_CHARS} characters and {round(CREDITS_SHARE * 100)}% of the text). "
            "Keep the credits you owe to a short block below the first line: YouTube asks for a unique description "
            "for every video, and a long block works against that if it repeats on every upload."
        )
    if info["first_line_issue"] == "very_short":
        # Two words can name the topic ("Octopus anatomy"): a note to confirm, not a fault.
        notes.append(
            f"Its first line is very short: {_quote(info['first_line'], 60)} (under {FIRST_LINE_MIN_WORDS} words "
            f"and {FIRST_LINE_MIN_CHARS} characters is this tool's own line; YouTube gives no length). YouTube's "
            "advice is to use the first lines to say what the video is, since that is what viewers see first. If "
            "those words already do that, leave them."
        )
    elif info["first_line_issue"]:
        notes.append(
            f"Its first line is {FIRST_LINE_ISSUE_WORDS[info['first_line_issue']]}. YouTube's advice is to use the "
            "first lines to say what the video is, since that is what viewers see first."
        )
    source = sources[0] if sources else SRC_DESCRIPTION_TIPS
    if notes:
        return _item("description", label, status, " ".join([*notes, scope]).strip(), source)
    quoted = _quote(info["first_line"], 100)
    reminder = (
        " If you add credits, keep them short and below that line; links typed into a Shorts description are not "
        "clickable."
        if short else ""
    )
    return _item(
        "description", label, "ok",
        # No second full stop after one inside the quotation marks.
        f"The first line is {quoted}{'' if quoted[-2] in '.!?' else '.'}{reminder} {scope}".strip(),
        source,
    )


def _related_video(channel_scope: str) -> dict[str, str]:
    new_channel = (
        " If the channel has no other video yet, or no Advanced features yet, there is nothing to link: come back to "
        "this once it does."
        if channel_scope != "connected" else ""
    )
    return _item(
        "related_video", "Related video link and a closing call to action", "check",
        "After upload, add a related video in YouTube Studio: one clickable link under the channel handle to another "
        "video, Short or live stream on the same channel. Unlike a typed URL it is clickable, and it needs "
        f"Advanced features on the channel. YouTube's guide to it (14 July 2026, {SRC_RELATED_VIDEO_GUIDE}) adds: "
        "say and show the call to action in the last 5 seconds of the Short, and make the linked video deliver on "
        f"it in its first 5 to 10 seconds.{new_channel}",
        SRC_RELATED_VIDEO,
    )


def _channel_readiness(brief: dict[str, Any], channel_scope: str) -> dict[str, str] | None:
    if channel_scope not in {"other", "none_connected"}:
        return None
    name = _text(brief.get("target_channel"))
    if channel_scope == "other":
        label = f"Channel: this tool has no history for {name}" if name else "Channel: this tool has no history for it"
        opening = (
            f"This package is for {name or 'a channel other than the connected one'}. This tool has none of that "
            "channel's history, so nothing here is based on its earlier videos, its audience or its timing."
        )
    else:
        label = "Channel: none connected, so no history is used"
        opening = "No channel is connected, so nothing here is based on any channel's earlier videos, audience or timing."
    return _item(
        "channel_readiness", label, "check",
        f"{opening} If the channel is new or nearly empty, this tool's suggestion (not a YouTube rule) is to give "
        "it a description and get several videos up before reading much into any one of them: a viewer who opens "
        "the channel from a Short should find what it is about and more than one video. That is for visitors, not "
        "for ranking. YouTube says the channel's country setting is not used for recommendations, and that one "
        "under-performing video does not by itself hurt a channel.",
        SRC_PERFORMANCE_FAQ,
    )


def _tags(package: dict[str, Any], short: bool) -> dict[str, str]:
    info = tag_facts(package.get("tags"))
    minimal = (
        "YouTube says tags play a minimal role in discovery and help mainly when a topic is commonly misspelled, so "
        "nothing about tags is scored."
    )
    size = (
        f"The list is {info['count']} tag{'s' if info['count'] != 1 else ''} and {info['characters']} of the "
        f"{TAGS_MAX_CHARS} characters YouTube allows (a space inside a tag counts two extra)."
    )
    if info["over_limit"]:
        if short and info["fixed_missing"]:
            missing = " and ".join(info["fixed_missing"])
            one = len(info["fixed_missing"]) == 1
            fixed_step = (
                f" Remove tags until it fits, and add {missing}, which {'is' if one else 'are'} missing: your rule "
                f"is that every Short carries the tags {' and '.join(FIXED_TAGS)} (your rule, not YouTube's)."
            )
        else:
            fixed_step = " Remove tags until it fits" + (f", keeping {' and '.join(FIXED_TAGS)}." if short else ".")
        return _item(
            "fixed_tags", f"Tags: over YouTube's {TAGS_MAX_CHARS}-character limit", "action",
            f"{size}{fixed_step} {minimal}",
            SRC_VIDEO_API,
        )
    dropped = [*info["duplicates"], *info["single_character"], *info["too_long"]]
    if short and info["fixed_missing"]:
        missing = " and ".join(info["fixed_missing"])
        return _item(
            "fixed_tags", f"Tags: add your fixed tag{'s' if len(info['fixed_missing']) > 1 else ''} {missing}", "action",
            f"Your rule is that every Short carries the tags {' and '.join(FIXED_TAGS)}, and {missing} "
            f"{'is' if len(info['fixed_missing']) == 1 else 'are'} missing from this package: add "
            f"{'it' if len(info['fixed_missing']) == 1 else 'them'} by hand. That is your rule, not YouTube's. {size} {minimal}",
            SRC_TAGS,
        )
    if dropped:
        return _item(
            "fixed_tags", "Tags: some will be dropped by YouTube", "check",
            f"YouTube silently drops duplicate tags, one-character tags and tags over {TAG_MAX_CHARS} characters; "
            f"this list has {len(dropped)} of those ({', '.join(dropped[:5])}). {size} {minimal}",
            SRC_VIDEO_API,
        )
    if short and not info["fixed_last"]:
        # Present, but not where the owner's rule puts them. Tag order is the owner's rule only.
        return _item(
            "fixed_tags", "Tags: your fixed tags are not at the end of the list", "check",
            f"{' and '.join(FIXED_TAGS)} are in the tag list, but not at its end, where your rule puts them. Move "
            "them to the end if you want the list to follow your rule; no YouTube source says tag order matters. "
            f"{size} {minimal}",
            SRC_TAGS,
        )
    fixed = (
        f"{' and '.join(FIXED_TAGS)} are in the tag list. They are your fixed tags: your rule, harmless, and by "
        "YouTube's own account of tags they earn nothing. "
        if short else ""
    )
    return _item(
        "fixed_tags", "Tags: your fixed tags and YouTube's limit" if short else "Tags: inside YouTube's limit", "info",
        f"{fixed}{size} {minimal}",
        SRC_TAGS,
    )


def _pinned_comment() -> dict[str, str]:
    return _item(
        "pinned_comment", "Pinned comment (optional)", "info",
        "Optional. Links in Shorts comments are not clickable, so use a pinned comment for a question or to point "
        "at your related video, not for a URL. Pinning a comment needs Advanced features on the channel "
        f"({SRC_ADVANCED_FEATURES}). YouTube has published nothing saying a pinned comment changes reach.",
        SRC_SHORTS_LINKS,
    )


def _after_upload(channel_scope: str) -> dict[str, str]:
    baseline = (
        "compare with this channel's own earlier Shorts, not with one viral video or with someone else's numbers."
        if channel_scope == "connected" else
        "compare with the same channel's own earlier Shorts; if this is its first, there is nothing to compare with yet."
    )
    return _item(
        "after_upload", "After upload: what to read, and when", "info",
        "Leave it at least 48 hours first. That is this tool's rule of thumb: YouTube names no window, and says "
        "videos can be picked up later. Then open YouTube Studio Analytics for the Short and read, in this order: "
        "Shown in feed (was it distributed at all; if that is near zero, nothing can be concluded about the video), "
        "Stayed to watch (did the opening hold), average percentage viewed (did the rest hold), and engaged views "
        f"rather than public views. YouTube publishes no benchmark for any of these, so {baseline}",
        SRC_SHORTS_ANALYTICS,
    )


def build_upload_checklist(
    *, creator_brief: dict, package: dict, gate: dict, channel_scope: str,
) -> list[dict]:
    """The steps for this video that the title, description and tags cannot do.

    ``creator_brief`` is the brief saved with the run (``video_language``, when
    present, is the spoken language). ``package`` has ``title, description,
    tags, hashtags, thumbnail_texts``. ``gate`` is the quality gate's result.
    ``channel_scope`` is "connected", "other" or "none_connected".

    Each item is ``{"id", "label", "status", "detail", "source"}`` with status
    "action" (do this), "check" (decide or confirm), "ok" or "info". The opening
    seconds come first because they matter most; after that, what needs doing
    comes before what is only worth knowing. At most twelve items.
    """

    brief = creator_brief if isinstance(creator_brief, dict) else {}
    package = package if isinstance(package, dict) else {}
    gate = gate if isinstance(gate, dict) else {}
    script = _text(brief.get("content"))
    short = is_short_video(script, brief)
    spoken = _spoken_language(brief, script)
    written = _written_language(brief, package, spoken)

    first = _first_seconds(script, spoken["narrated"], short)
    last = _after_upload(channel_scope) if short else None
    # In order of importance; the sort below only moves what needs doing ahead of what does not.
    middle = [
        _language(spoken, written),
        _ai_disclosure(brief),
        _originality(brief, gate),
        _captions(spoken, written, bool(script)),
        _description(package, short),
        _made_for_kids(brief),
        _related_video(channel_scope) if short else None,
        _channel_readiness(brief, channel_scope),
        _tags(package, short),
        _pinned_comment() if short else None,
    ]
    ordered = sorted((item for item in middle if item), key=lambda item: _STATUS_ORDER[item["status"]])
    return [first, *ordered, *([last] if last else [])]


def with_upload_description_checked(payload: Any) -> Any:
    """A package payload whose checklist judges the description the creator will actually paste.

    The checklist is built with the package, from the generated description.
    The channel footer (music credit, subscribe line, links) is joined on only
    when the package is sent (``upload_description``), so its links and
    credits were never seen: a footer link in a Short is not clickable, and a
    long credit block repeats on every upload. Nor was its size: a footer can
    take the text past YouTube's 5,000 characters, or the hashtags past 60,
    after the quality gate has passed the package. Only the description item
    is judged again; a payload without a footer or a checklist comes back as it is.
    """

    if not isinstance(payload, dict) or not payload.get("description_footer"):
        return payload
    items = payload.get("upload_checklist")
    upload = payload.get("upload_description")
    if not isinstance(items, list) or not isinstance(upload, str) or upload == payload.get("description"):
        return payload
    if not any(isinstance(item, dict) and item.get("id") == "description" for item in items):
        return payload
    brief = payload.get("creator_brief") if isinstance(payload.get("creator_brief"), dict) else {}
    # With the title, so the hashtag limit is counted over the title and the whole upload text.
    checked = _description(
        {"description": upload, "title": payload.get("title")}, is_short_video(_text(brief.get("content")), brief),
    )
    entries = [checked if isinstance(item, dict) and item.get("id") == "description" else item for item in items]
    # Same order as build_upload_checklist: the opening first, the after-upload note last,
    # and between them what needs doing before what is only worth knowing.
    edges = {"first_seconds", "after_upload"}
    middle = sorted((item for item in entries if not (isinstance(item, dict) and item.get("id") in edges)),
                    key=lambda item: _STATUS_ORDER.get(item.get("status"), len(_STATUS_ORDER)) if isinstance(item, dict) else 0)
    first = [item for item in entries if isinstance(item, dict) and item.get("id") == "first_seconds"]
    last = [item for item in entries if isinstance(item, dict) and item.get("id") == "after_upload"]
    return {**payload, "upload_checklist": [*first, *middle, *last]}
