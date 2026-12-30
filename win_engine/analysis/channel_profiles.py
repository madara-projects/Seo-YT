"""How each of the creator's channels wants its package shaped.

A profile holds a channel's house rules for titles, tags, the description and
the posting plan. They come from the channels' own YouTube Studio numbers,
read on 29 December 2026, not from general advice:

* Kind of Lost (emotional story and quote Shorts). Every older Short got about
  1,200 views; the new story Shorts whose title was the film's closing quote
  did worse, and Studio's own assistant pointed at titles that "give away the
  entire punchline". Viewers leave between seconds 4 and 9. Audience: India
  (65 to 86 percent), mostly women 25 to 44. Every upload so far went out
  between 6:56 PM and 11:36 PM India time; no morning was ever tried.
* Therla Bro (science and animal Shorts). "How Does a Penguin Dad Keep His Egg
  Alive at -40°?" kept 77 of 100 viewers and reached 3,500 views in 18 hours
  on a channel with 9 subscribers; the films before it, with statement titles
  and busy openings, kept 21 to 27.

The rules shape and rank text the accuracy checks have already passed. They
never write a claim of their own.
"""

from __future__ import annotations

import re
from typing import Any

FIXED_SHORT_TAGS = ["yt", "shorts"]

KIND_OF_LOST: dict[str, Any] = {
    "key": "kind_of_lost",
    "name": "Kind of Lost",
    "channel_ids": ["UCzU9GK79bxzBfBYrc_D9jjg"],
    "names": ["kindoflost", "itskindoflost"],
    "timezone": "Asia/Kolkata",
    "audience": "India first (65 to 86 percent of views), mostly women 25 to 44",
    "title": {
        "max_chars": 50,
        "style": "tease",
        # The film's own first line and the words on screen are title candidates too:
        # every film of this channel opens on its sharpest line.
        "own_words": True,
        "case": "sentence",
        "avoid_whole_quote": True,
        "question_mark": True,
        "digits": False,
        "emoji": {
            "default": "💔",
            "by_word": {"peace": "❤️‍🩹", "midnight": "🎆", "mother": "🤍", "amma": "🤍", "tea": "☕", "friends": "🤍", "friendship": "🤍"},
        },
    },
    "title_rules": (
        "Titles for this channel: under 50 characters; a question or a teasing line that speaks to 'you'; "
        "never the closing quote and never how the story ends."
    ),
    "tags": {"min": 9, "max": 11, "fixed_last": FIXED_SHORT_TAGS, "seed_extra": ["quotes"],
             # Tags that fit every video of this channel; they only fill places search suggestions leave empty.
             "standing": ["emotional short story", "heart touching quotes", "relatable quotes",
                          "deep quotes about life", "quotes about life", "emotional shorts", "sad quotes"]},
    "description": {"lead": "quote", "hashtags": 3, "shorts_first": True, "sources_label": "Sources:",
                    "standing_hashtags": ["#quotes", "#feelings"]},
    "timing": {
        "timezone": "Asia/Kolkata",
        "uploads_per_day": 1,
        "slots": [
            # 30 December 2026: 22:00 is back. On 29 December the evening film was moved to 20:00 and a
            # morning film was added at 09:00. Both started dead (5 views in the first hour, and none in
            # almost two hours), although the viewers who did see the 20:00 film stayed. The channel's two
            # best first hours (227 and 112 views) were both at 22:00. Three films are not proof, so the
            # "why" says what was seen and no more.
            {"label": "Night", "time": "22:00",
             "why": "The hour of this channel's two best first hours so far (227 and 112 views in hour one). "
                    "Tried and weak on 29 and 30 December 2026: 8 PM (5 views in the first hour) and 9 AM "
                    "(none in almost two hours)."},
        ],
    },
    "notes": [
        "House rules from this channel's YouTube Studio numbers of 29 December 2026.",
    ],
}

THERLA_BRO: dict[str, Any] = {
    "key": "therla_bro",
    "name": "Therla Bro",
    "channel_ids": ["UC74uO-CX9OjT3eQC2E4LEFg"],
    "names": ["therlabro", "therlabro13"],
    "timezone": "Asia/Kolkata",
    "audience": "India, all ages, people who like animal and science facts",
    "title": {
        "max_chars": 60,
        "style": "question",
        "case": "title",
        "avoid_whole_quote": False,
        "question_mark": True,
        "digits": True,
        "emoji": {
            "default": "",
            "by_word": {
                "otter": "🦦", "octopus": "🐙", "frog": "🐸", "penguin": "🐧", "goose": "🦆", "geese": "🦆",
                "ant": "🐜", "ants": "🐜", "bird": "🐦", "crow": "🐦", "kuyil": "🐦", "train": "🚆",
                "lift": "🛗", "bridge": "🌉", "plane": "✈️", "whale": "🐋", "bear": "🐻", "camel": "🐪",
            },
        },
    },
    "title_rules": (
        "Titles for this channel: a question that starts with How or Why and names the animal or thing; "
        "under 60 characters; do not give the answer away in the title; numbers as digits."
    ),
    "tags": {"min": 9, "max": 11, "fixed_last": FIXED_SHORT_TAGS, "seed_extra": ["facts"],
             "standing": ["science facts", "amazing facts", "did you know facts", "facts in english",
                          "science explained", "interesting facts"]},
    "description": {"lead": "opening", "hashtags": 3, "shorts_first": True, "sources_label": "Sources:",
                    "standing_hashtags": ["#animals", "#sciencefacts"]},
    "timing": {
        "timezone": "Asia/Kolkata",
        "uploads_per_day": 1,
        "slots": [
            # 30 December 2026: the morning slot (08:00) is gone. Its first film got 14 views in the first
            # hour; the two films before it, both at 19:00, got 281 and 306.
            {"label": "Evening", "time": "19:00",
             "why": "The hour where films started well (281 and 306 views in the first hour, the penguin film "
                    "included). Tried and weak on 30 December 2026: 8 AM (14 views in the first hour)."},
        ],
    },
    "notes": [
        "House rules from this channel's YouTube Studio numbers of 29 December 2026.",
        "This channel is not connected to the app: its saved packages and private analytics are not used, only its public upload list.",
    ],
}

PROFILES: tuple[dict[str, Any], ...] = (KIND_OF_LOST, THERLA_BRO)


def _key(value: Any) -> str:
    """"@Therla Bro " and "therlabro" are the same name."""
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def profile_for(channel: dict[str, Any] | None) -> dict[str, Any] | None:
    """The profile of the channel a package is for, or None when the app holds none for it.

    ``channel`` is the brief's channel fields (``channel_id``, ``channel_title``,
    ``target_channel``). A channel is matched by its id first, then by its
    name; a name may also be a pasted channel address or a bare channel id. An
    unknown channel gets no profile, so its package is left as the generators
    wrote it.
    """

    if not isinstance(channel, dict):
        return None
    from win_engine.analysis.creator_brief import channel_key

    channel_id = str(channel.get("channel_id") or "").strip()
    named = {channel_key(channel.get(field)) for field in ("channel_title", "target_channel")} - {""}
    names = {_key(name) for name in named} - {""}
    for profile in PROFILES:
        if channel_id and channel_id in profile["channel_ids"]:
            return profile
    for profile in PROFILES:
        if named & {channel_key(known) for known in profile["channel_ids"]}:
            return profile
    for profile in PROFILES:
        if names & ({_key(profile["name"])} | set(profile["names"])):
            return profile
    return None


def channel_id_for(profile: dict[str, Any] | None, channel: dict[str, Any] | None) -> str:
    """The YouTube channel id to read public uploads from: the brief's own, else the profile's."""
    own = str((channel or {}).get("channel_id") or "").strip()
    if own:
        return own
    ids = (profile or {}).get("channel_ids") or []
    return str(ids[0]) if ids else ""
