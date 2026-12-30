"""Round 2 fixes to the upload checklist and the public video check.

Each test uses the input REVIEW2 reproduced the fault with (M6, M7, M8 and
the "video check and checklist" minors), plus the lead's live-run note on the
checklist's first item. Every sentence asserted here was read against
docs/YOUTUBE_SHORTS_GUIDANCE.md: rules are stated as rules, this tool's own
lines are called its own.
"""
from __future__ import annotations

import re
import unittest
from datetime import datetime, timezone
from pathlib import Path

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.public_video_check import (
    NOT_A_CAUSE,
    check_public_video,
    description_facts,
    find_urls,
    hashtag_count_words,
    hashtag_counts,
    tag_facts,
)
from win_engine.analysis.upload_checklist import (
    _reads_as_english,
    build_upload_checklist,
    opening_line,
    opening_lines,
    with_upload_description_checked,
)

NOW = datetime(2026, 12, 24, 7, 0, tzinfo=timezone.utc)
GUIDANCE = (Path(__file__).resolve().parents[1] / "docs" / "YOUTUBE_SHORTS_GUIDANCE.md").read_text(encoding="utf-8")
SLEEP = (
    "Pull one all-nighter, and your body starts changing within hours. By morning your brain is clearing less waste. "
    "Your reaction time drops like you have had two drinks."
)
ANIMATED = "2D animated explainer with an illustrated body diagram"
AI_USE = "ai_disclosure"


def brief(script: str = SLEEP, visuals: str = ANIMATED, *, language: str = "english", video_language: str = "english",
          video_format: str = "youtube_shorts", duration: int = 48, **fields) -> dict:
    built = build_creator_brief(
        script=script, video_format=video_format, language=language, duration_seconds=duration, voice_over="present",
        visual_requirements=visuals, **fields,
    )
    return {**built, "video_language": video_language, "channel_scope": "connected"}


def package(**overrides) -> dict:
    return {
        "title": "What an all-nighter does inside your body",
        "description": "One night without sleep changes more than your mood.\n\n#sleep #science #shorts",
        "tags": ["all nighter", "sleep science", "yt", "shorts"], "hashtags": ["#sleep"], "thumbnail_texts": ["X"],
        **overrides,
    }


def items(creator_brief: dict, pkg: dict | None = None) -> dict[str, dict]:
    built = build_upload_checklist(creator_brief=creator_brief, package=pkg or package(), gate={}, channel_scope="connected")
    return {item["id"]: item for item in built}


def video(*, title: str = "Why octopuses have three hearts",
          description: str = "An octopus has three hearts and blue blood. Here is why.", duration: str = "PT48S",
          audio: str | None = "en", text: str | None = "en", **snippet) -> dict:
    fields = {"publishedAt": "2026-12-20T07:00:00Z", "channelId": "UC1", "title": title, "description": description,
              "categoryId": "27", "tags": ["octopus", "yt", "shorts"], **snippet}
    if audio:
        fields["defaultAudioLanguage"] = audio
    if text:
        fields["defaultLanguage"] = text
    return {"id": "ySFJOI7G5a0", "snippet": fields,
            "statistics": {"viewCount": "120", "likeCount": "3", "commentCount": "0"},
            "contentDetails": {"duration": duration, "caption": "false"},
            "status": {"privacyStatus": "public", "madeForKids": False}}


CHANNEL = {"id": "UC1", "snippet": {"title": "Ch", "description": "About", "country": "IN"},
           "statistics": {"subscriberCount": "5000", "videoCount": "80"},
           "brandingSettings": {"channel": {"keywords": "facts"}}}


def report(**kwargs) -> dict:
    return check_public_video(video(**kwargs), CHANNEL, now=NOW)


def findings(**kwargs) -> dict[str, dict]:
    return {finding["id"]: finding for finding in report(**kwargs)["findings"]}


def urls_in(text: str) -> list[str]:
    return re.findall(r"https?://[^\s)]+", text)


# --- M6: the AI-use item ---

class AiUseReadsTheNotesNotTheScriptTests(unittest.TestCase):
    def test_a_script_about_clones_deepfakes_or_impersonation_does_not_decide_the_answer(self):
        for script, visuals, word in (
            ("This phone is a clone of the original iPhone, and it costs ten dollars.", "2D animated explainer", "clone of"),
            ("Deepfakes are getting harder to spot. Here are three signs a video is fake.", "2D animated explainer", "deepfake"),
            ("Scammers are impersonating bank staff on WhatsApp. Here is how to spot them.", "motion graphics", "impersonat"),
        ):
            with self.subTest(word=word):
                item = items(brief(script, visuals))[AI_USE]
                self.assertEqual(item["status"], "ok")
                self.assertTrue(item["detail"].startswith("Answer: No, as long as the finished video looks the way"))
                self.assertNotIn(f'mentions "{word}', item["detail"])
                self.assertNotIn("Answer: Yes.", item["detail"])

    def test_suno_in_a_hinglish_script_is_a_word_not_a_music_tool(self):
        hinglish = brief("Suno, ek baat batata hoon. Octopus ke teen dil hote hain.", "2D animated explainer",
                         language="hinglish", video_language="hindi")
        item = items(hinglish)[AI_USE]
        self.assertEqual(item["status"], "ok")
        self.assertNotIn("suno", item["detail"].casefold())
        self.assertNotIn("answer Yes if AI-generated music is the main focus", item["detail"])

    def test_suno_alone_in_the_notes_is_not_a_music_cue_either(self):
        for intent in ("Suno, yeh video sabke liye hai", "Suno! Ek minute mein samjho", "Audio mixed in a studio"):
            with self.subTest(intent=intent):
                self.assertEqual(items(brief(creator_intent=intent))[AI_USE]["status"], "ok")

    def test_a_music_tool_named_as_one_in_the_notes_is_a_check(self):
        for intent in ("AI-generated song made with Suno", "Background music from Suno AI", "Track made with Udio",
                       "A Suno track under the narration", "Soundtrack: suno.com"):
            with self.subTest(intent=intent):
                item = items(brief(visuals="animated lyric video", creator_intent=intent))[AI_USE]
                self.assertEqual(item["status"], "check")
                self.assertIn("answer Yes if AI-generated music is the main focus of the video", item["detail"])

    def test_a_script_that_mentions_text_to_speech_says_nothing_about_this_videos_voice(self):
        got = items(brief("I tested five text-to-speech voices and one AI voice clone. Here is the best."))
        self.assertNotIn("On the voice:", got[AI_USE]["detail"])
        self.assertNotIn("originality", got)
        said = items(brief(creator_intent="Narrated with ElevenLabs text-to-speech"))
        self.assertIn("On the voice:", said[AI_USE]["detail"])
        self.assertIn("it uses a text-to-speech or AI voice", said["originality"]["detail"])

    def test_imitation_named_in_the_notes_is_a_check_with_the_condition_not_a_flat_yes(self):
        for fields in ({"visuals": "Deepfake of the Prime Minister speaking"},
                       {"creator_intent": "Voice clone of a famous actor reads the script"},
                       {"content_constraints": "Uses a face swap in the second scene"}):
            with self.subTest(fields=fields):
                item = items(brief(**fields))[AI_USE]
                self.assertEqual(item["status"], "check")
                self.assertTrue(item["detail"].startswith(
                    "Answer: Yes if a real person's face or voice is imitated in the video."), item["detail"])
                self.assertIn("If nobody real is imitated, the answer follows from how the video looks.", item["detail"])
                self.assertIn("This tool cannot see the video", item["detail"])
                self.assertIn("YouTube's rule: answer Yes when realistic-looking content shows", item["detail"])
                self.assertNotIn("Answer: Yes.", item["detail"])

    def test_cloning_your_own_voice_still_needs_no_disclosure(self):
        item = items(brief(visuals="2D animated explainer", creator_intent="voice clone of my own voice"))[AI_USE]
        self.assertEqual(item["status"], "ok")
        self.assertIn("a clone of your own voice does not", item["detail"])


class AiUseNegationTests(unittest.TestCase):
    def test_what_the_creator_rules_out_is_not_a_cue(self):
        for fields in ({"visuals": "2D animation, flat colours, no real people shown"},
                       {"visuals": "Cartoon mascot, not a real person, drawn by hand"},
                       {"visuals": "2D animation without any celebrity likeness"},
                       {"visuals": ANIMATED, "content_constraints": "No deepfakes. No face swaps. No AI music."},
                       {"visuals": ANIMATED, "creator_intent": "Never impersonating anyone"}):
            with self.subTest(fields=fields):
                item = items(brief(**fields))[AI_USE]
                self.assertEqual(item["status"], "ok", item["detail"])
                self.assertTrue(item["detail"].startswith("Answer: No, as long as"))
                self.assertNotIn("The brief mentions", item["detail"])

    def test_a_cue_that_is_not_denied_still_counts(self):
        for visuals in ("Cartoon of a politician giving a speech", "Not only celebrities: real people from the street too",
                        "No music. Real people on camera"):
            with self.subTest(visuals=visuals):
                item = items(brief(visuals=visuals))[AI_USE]
                self.assertEqual(item["status"], "check")
                self.assertIn("answer Yes if a real person is shown saying or doing something they did not", item["detail"])

    def test_a_denial_in_one_field_does_not_reach_the_next(self):
        item = items(brief(visuals=ANIMATED, content_constraints="No swearing", creator_intent="Deepfake of a singer"))[AI_USE]
        self.assertEqual(item["status"], "check")
        self.assertIn('The brief mentions "deepfake"', item["detail"])


# --- M7: Hinglish and Tanglish titles ---

HINGLISH_TITLES = (
    "Agar insaan gayab ho jaye to kya hoga", "Yeh do cheezein kabhi mat karna", "Is raaz ko koi nahi jaanta",
    "Woh log the jo chale gaye", "Dil me jo hai keh do", "Kya aap ye jaante ho", "Ek baat batao",
)
TANGLISH_TITLES = (
    "Unga phone la ithu on la irukka", "Oru naal thoongaama irundha enna aagum", "Indha oru vishayam theriyuma",
    "Life la ithu mattum pannatha",
)
ENGLISH_TITLES = (
    "What an all-nighter does inside your body", "Why NYC floods", "Why NYC Subways Could Flood on a Sunny Day",
    "The Physics of Santa", "What Happens to Your Body in Space", "It's lonely because you used to be here.",
    "What if humans vanished? NYC's subway could flood on a sunny day", "The KO that shocked the world",
)


class RomanisedTitleTests(unittest.TestCase):
    def test_hinglish_and_tanglish_titles_do_not_read_as_english(self):
        for title in (*HINGLISH_TITLES, *TANGLISH_TITLES):
            for language in ("", "hindi", "tamil", "hinglish", "tanglish"):
                with self.subTest(title=title, language=language):
                    self.assertFalse(_reads_as_english(title, language))

    def test_english_titles_still_read_as_english(self):
        for title in ENGLISH_TITLES:
            for language in ("", "hindi", "tamil"):
                with self.subTest(title=title, language=language):
                    self.assertTrue(_reads_as_english(title, language))

    def test_the_briefs_own_language_wins_when_it_says_hinglish_or_tanglish(self):
        for title in ENGLISH_TITLES:
            for language in ("hinglish", "tanglish", "Hinglish ", "hinglish_or_hindi"):
                with self.subTest(title=title, language=language):
                    self.assertFalse(_reads_as_english(title, language))

    def test_a_word_shared_with_hindi_or_tamil_cannot_show_that_a_title_is_english(self):
        for title in ("Phone to do list", "Chennai in rain", "Mumbai on fire", "Snow in Chennai", "Is the on"):
            with self.subTest(title=title):
                self.assertFalse(_reads_as_english(title, "hindi"))

    def test_a_hinglish_title_over_hindi_narration_is_one_language(self):
        hinglish = brief(language="hinglish", video_language="hindi")
        got = items(hinglish, package(title="Agar insaan gayab ho jaye to kya hoga"))
        self.assertEqual(got["language"]["status"], "ok")
        self.assertEqual(got["language"]["label"], "Language: Hindi, with the title in Latin letters")
        self.assertIn("the title reads as Hindi written in Latin letters: one language", got["language"]["detail"])
        for wrong in ("title in English", "as a translation", "English voice track"):
            self.assertNotIn(wrong, got["language"]["label"] + got["language"]["detail"])
        self.assertEqual(got["captions"]["label"], "Captions (subtitles) file")
        self.assertNotIn("translation in English", got["captions"]["label"] + got["captions"]["detail"])

    def test_every_reviewed_hinglish_title_gets_the_romanised_item_under_hindi_too(self):
        for title in HINGLISH_TITLES:
            for language in ("hinglish", "hindi"):
                with self.subTest(title=title, language=language):
                    item = items(brief(language=language, video_language="hindi"), package(title=title))["language"]
                    self.assertEqual(item["status"], "ok")
                    self.assertIn("with the title in Latin letters", item["label"])

    def test_a_tanglish_title_under_the_forms_default_language_is_tamil_in_latin_letters(self):
        # "english" is only the form's default; the title is built from everyday Tamil words.
        default = brief(language="english", video_language="tamil")
        for title in ("Oru naal thoongaama irundha enna aagum", "Unga phone la ithu on la irukka"):
            with self.subTest(title=title):
                got = items(default, package(title=title))
                self.assertEqual(got["language"]["status"], "ok")
                self.assertEqual(got["language"]["label"], "Language: Tamil, with the title in Latin letters")
                self.assertEqual(got["captions"]["label"], "Captions (subtitles) file")

    def test_an_english_title_over_tamil_narration_is_still_the_mismatch_it_is(self):
        for language in ("english", "tamil"):
            for title in ("What an all-nighter does inside your body", "Why NYC floods"):
                with self.subTest(language=language, title=title):
                    item = items(brief(language=language, video_language="tamil"), package(title=title))["language"]
                    self.assertEqual(item["status"], "action")
                    self.assertEqual(item["label"], "Language: narration in Tamil, title in English")


# --- M8 and the checklist's description item: hashtags are counted as written ---

class HashtagLimitTests(unittest.TestCase):
    def test_sixty_one_times_the_same_hashtag_is_over_the_limit(self):
        found = findings(description="Octopus facts explained here.\n" + " ".join(["#shorts"] * 61))
        self.assertNotIn("hashtags_count", found)
        over = found["hashtags_over_limit"]
        self.assertEqual(over["severity"], "problem")
        self.assertEqual(over["title"], "61 hashtags (1 different): over YouTube's limit of 60")
        self.assertIn("With more than 60 hashtags on one video YouTube ignores every hashtag on it", over["detail"])
        self.assertIn("YouTube's page does not say whether a repeated hashtag counts once", over["detail"])
        self.assertIn("Without repeats that is 1 different hashtag.", over["detail"])

    def test_eighty_hashtags_forty_of_them_different_are_over_the_limit(self):
        lower = " ".join(f"#t{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(40))
        found = findings(description=f"Octopus facts explained here.\n{lower}\n{lower.upper().replace('#T', '#T')}")
        self.assertNotIn("hashtags_count", found)
        self.assertEqual(found["hashtags_over_limit"]["title"], "80 hashtags (40 different): over YouTube's limit of 60")

    def test_more_than_sixty_different_hashtags_need_no_note_about_repeats(self):
        many = " ".join(f"#tag{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(61))
        over = findings(description=f"Octopus facts explained here.\n{many}")["hashtags_over_limit"]
        self.assertEqual(over["title"], "61 hashtags: over YouTube's limit of 60")
        self.assertNotIn("repeated hashtag", over["detail"])

    def test_sixty_is_inside_the_limit_and_the_title_counts_toward_it(self):
        sixty = " ".join(f"#tag{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(60))
        inside = findings(description=f"Octopus facts explained here.\n{sixty}")
        self.assertNotIn("hashtags_over_limit", inside)
        self.assertEqual(inside["hashtags_count"]["title"], "60 hashtags, inside the limit of 60")
        with_title = findings(title="Why octopuses have three hearts #octopus",
                              description=f"Octopus facts explained here.\n{sixty}")
        self.assertEqual(with_title["hashtags_over_limit"]["title"], "61 hashtags: over YouTube's limit of 60")

    def test_a_repeat_inside_the_limit_is_worded_with_both_numbers(self):
        found = findings(title="Three hearts #shorts", description="An octopus has three hearts.\n#shorts #octopus")
        self.assertEqual(found["hashtags_count"]["title"], "3 hashtags (2 different), inside the limit of 60")
        self.assertIn("counting every one written", found["hashtags_count"]["detail"])
        # The list of hashtags in the facts stays one entry per hashtag.
        self.assertEqual(report(title="Three hearts #shorts", description="An octopus.\n#shorts #octopus")["video"]["hashtags"],
                         ["#shorts", "#octopus"])

    def test_the_counting_helpers(self):
        self.assertEqual(hashtag_counts("a #One #one", "#two https://x.com/#frag #1"), (3, 2))
        self.assertEqual(hashtag_counts(None, ""), (0, 0))
        self.assertEqual(hashtag_count_words(1, 1), "1 hashtag")
        self.assertEqual(hashtag_count_words(80, 40), "80 hashtags (40 different)")


# --- Video check wording ---

class VideoCheckLanguageTests(unittest.TestCase):
    def test_nothing_is_built_on_a_title_language_setting_already_called_wrong(self):
        found = findings(title="タコの心臓はなぜ三つ", audio="ja", text="en")
        self.assertIn("language_setting_mismatch", found)
        self.assertNotIn("language_mismatch", found)
        self.assertNotIn("language_ok", found)
        said = " ".join(f"{item['title']} {item['detail']}" for item in found.values())
        for untrue in ("A viewer who reads the English title", "add an English audio track", "spelled in those letters"):
            self.assertNotIn(untrue, said)

    def test_a_setting_that_is_wrong_is_not_also_called_right(self):
        found = findings(title="タコの心臓はなぜ三つ", audio="en", text="en")
        self.assertIn("language_setting_mismatch", found)
        for other in ("language_ok", "language_script_note", "language_mismatch"):
            self.assertNotIn(other, found)

    def test_a_romanised_title_with_the_title_language_unset_gets_the_note_not_a_mismatch(self):
        for title, audio, name in (("Oru naal thoongaama irundha enna aagum", "ta", "Tamil"),
                                   ("Agar insaan gayab ho jaye to kya hoga", "hi", "Hindi")):
            with self.subTest(audio=audio):
                found = findings(title=title, audio=audio, text=None)
                self.assertNotIn("language_mismatch", found)
                note = found["language_script_note"]
                self.assertEqual(note["severity"], "info")
                self.assertEqual(note["title"], f"Title written in Latin letters, spoken language {name}")
                self.assertIn(f"That is one language if the title is {name} spelled in those letters", note["detail"])
                self.assertIn("YouTube documents no penalty", note["detail"])
                self.assertNotIn("not in that language's own script", note["detail"])
                self.assertIn("language_fields_unset", found)

    def test_the_same_title_with_the_setting_filled_in_gets_the_same_kind_of_note(self):
        found = findings(title="Oru naal thoongaama irundha enna aagum", audio="ta", text="ta")
        self.assertEqual(found["language_script_note"]["severity"], "info")
        self.assertNotIn("language_mismatch", found)

    def test_a_title_in_another_script_with_the_setting_unset_is_still_a_mismatch(self):
        found = findings(title="タコの心臓はなぜ三つ", audio="ta", text=None)
        self.assertEqual(found["language_mismatch"]["severity"], "improve")


class VideoCheckLinkTests(unittest.TestCase):
    def test_a_link_under_a_video_whose_shape_is_unknown_states_the_shorts_rule_as_a_condition(self):
        found = findings(duration="PT2M30S", description="Full tutorial on octopus hearts.\nhttps://example.com/notes")
        link = found["description_links_not_clickable"]
        self.assertEqual(link["title"], "1 link in the description")
        self.assertIn("If this is a Short (the public API cannot confirm its shape), links typed into its description "
                      "are not clickable", link["detail"])
        self.assertNotIn("in a Shorts description", link["title"] + link["detail"])
        self.assertIn(NOT_A_CAUSE, link["detail"])

    def test_a_long_video_gets_no_link_finding(self):
        found = findings(duration="PT10M", description="Full tutorial on octopus hearts.\nhttps://example.com/notes")
        self.assertNotIn("description_links_not_clickable", found)

    def test_dotted_words_that_are_not_addresses_are_not_links(self):
        for text in ("Node.js/Express in 60 seconds, explained simply.", "Node.js/Express tutorial",
                     "Mr.Beast/Dude Perfect collab", "end.Next/line", "the dot.com bubble", "The Dot.com crash",
                     "It costs 3.5 dollars", "e.g. this and i.e. that", "Open 9 a.m./5 p.m. daily", "and/or 24/7",
                     "U.S.A./Canada", "mail me: name@example.com", "v2.0/final", "file.mp4/export", "Part 1.Part 2/3",
                     "he said...what/ever", "body.In the morning", "ratio 16:9 vs. 9:16", "instagram: @handle",
                     "the end.in fact it was", "wait.to see more", "love.me or not", "ok.live your life"):
            with self.subTest(text=text):
                self.assertEqual(find_urls(text), [])

    def test_real_links_are_still_found(self):
        for text, expected in (
            ("Read more at https://example.com/x", ["https://example.com/x"]),
            ("http://creativecommons.org/licenses/by/4.0/", ["http://creativecommons.org/licenses/by/4.0/"]),
            ("see www.site.io for more", ["www.site.io"]), ("made on replit.io and twitch.tv", ["replit.io", "twitch.tv"]),
            ("Visit example.com today", ["example.com"]),
            ("Visit Example.com/page now.", ["Example.com/page"]),
            ("Kevin MacLeod (incompetech.com)", ["incompetech.com"]),
            ("data from mocap.cs.cmu.edu and nasa.gov/data", ["mocap.cs.cmu.edu", "nasa.gov/data"]),
            ("bit.ly/abc", ["bit.ly/abc"]), ("t.me/chan", ["t.me/chan"]), ("wa.me/911", ["wa.me/911"]),
            ("youtu.be/dQw4w9WgXcQ", ["youtu.be/dQw4w9WgXcQ"]), ("linktr.ee/name", ["linktr.ee/name"]),
            ("discord.gg/abc", ["discord.gg/abc"]), ("shop at store.example.in/item", ["store.example.in/item"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(find_urls(text), expected)

    def test_the_checklist_no_longer_counts_node_js_as_a_link(self):
        item = items(brief(), package(description="Node.js/Express in 60 seconds, explained simply."))["description"]
        self.assertEqual(item["status"], "ok")
        self.assertNotIn("link.", item["detail"].split("YouTube names")[0].replace("links typed", ""))


class FirstLineTests(unittest.TestCase):
    def test_a_short_topical_line_is_called_very_short_and_never_general(self):
        for line in ("Octopus anatomy", "Octopus facts!", "Three hearts."):
            with self.subTest(line=line):
                info = description_facts(f"{line}\nTwo hearts pump blood through the gills.")
                self.assertEqual(info["first_line_issue"], "very_short")
                finding = findings(description=f"{line}\nTwo hearts pump blood through the gills.")["description_first_line"]
                self.assertEqual(finding["severity"], "info")
                self.assertEqual(finding["title"], "The description opens with a very short line")
                self.assertIn("under 3 words and 20 characters, which is this tool's own line", finding["detail"])
                self.assertIn("YouTube gives no length", finding["detail"])
                self.assertIn("If these words already do that, there is nothing to change.", finding["detail"])
                self.assertNotIn("general", finding["title"] + finding["detail"])

    def test_a_first_line_in_another_script_is_not_judged_by_its_length(self):
        for line in ("タコの心臓はなぜ三つあるのか", "ஆக்டோபஸ் இதயம்", "ऑक्टोपस के दिल", "문어 심장"):
            with self.subTest(line=line):
                info = description_facts(line)
                self.assertEqual((info["first_line_issue"], info["first_line_specific"]), ("", True))
                found = findings(description=line)
                self.assertNotIn("description_first_line", found)
                self.assertIn("description_ok", found)

    def test_a_call_to_action_is_named_as_one(self):
        info = description_facts("Subscribe for more!\nTwo hearts pump blood through the gills.")
        self.assertEqual(info["first_line_issue"], "call_to_action")
        finding = findings(description="Subscribe for more!\nTwo hearts pump blood.")["description_first_line"]
        self.assertEqual(finding["severity"], "improve")
        self.assertEqual(finding["title"], "The description opens with a call to action that does not say what the video is")

    def test_hashtags_links_and_credits_keep_their_names_and_ordinary_lines_have_no_issue(self):
        for description, issue in (("#octopus #sea\nTwo hearts.", "hashtags"), ("https://example.com/x\nTwo hearts.", "link"),
                                   ("Music: Ocean Drift by Some Artist\nTwo hearts.", "credit"),
                                   ("Sleep matters. Here is what one night without it does.", ""),
                                   ("A short about octopus hearts", ""), ('"You used to be here."', "")):
            with self.subTest(description=description):
                info = description_facts(description)
                self.assertEqual(info["first_line_issue"], issue)
                self.assertEqual(info["first_line_specific"], not issue)

    def test_the_checklist_words_a_very_short_first_line_the_same_way(self):
        item = items(brief(), package(description="Octopus anatomy\n\n#octopus #shorts"))["description"]
        self.assertEqual(item["status"], "check")
        self.assertIn('Its first line is very short: "Octopus anatomy" (under 3 words and 20 characters is this tool\'s '
                      "own line; YouTube gives no length).", item["detail"])
        self.assertIn("If those words already do that, leave them.", item["detail"])
        self.assertNotIn("general", item["detail"])
        cta = items(brief(), package(description="Subscribe for more!\nSleep facts.\n#sleep"))["description"]
        self.assertIn("Its first line is a call to action that does not say what the video is.", cta["detail"])


class VideoCheckWordingTests(unittest.TestCase):
    def setUp(self):
        self.report = report()
        self.found = {finding["id"]: finding for finding in self.report["findings"]}

    def test_the_category_sentence_claims_only_what_youtube_has_published(self):
        detail = self.found["category"]["detail"]
        self.assertIn("YouTube has published nothing that ties the category to recommendations, search or reach", detail)
        self.assertNotIn("no bearing", detail)

    def test_ok_findings_say_what_was_read(self):
        self.assertEqual(self.found["description_ok"]["title"], "Nothing this check reads in the description breaks a rule")
        self.assertIn("whether it is accurate to the video cannot be told from public data", self.found["description_ok"]["detail"])
        self.assertEqual(self.found["title_ok"]["title"], "Nothing this check reads in the title breaks a rule")
        for finding in self.found.values():
            self.assertNotIn("breaks no rule", finding["title"])

    def test_the_closing_note_names_personalization_beside_viewer_behaviour(self):
        closing = self.report["unknowable"][-1]
        self.assertIn("YouTube names two things that rank a Short in the feed", closing)
        self.assertIn("personalization: each viewer's own watch and search history", closing)
        self.assertIn("This report cannot name a reason for low reach.", closing)

    def test_public_views_are_said_to_include_tv_co_viewers(self):
        detail = self.found["views_are_starts"]["detail"]
        self.assertIn("Since November 2026 the public count also includes estimated co-viewers on TV screens", detail)
        self.assertIn("with replays and TV co-viewers left out", detail)

    def test_every_source_and_every_address_written_in_a_finding_is_in_the_sheet(self):
        reports = (self.report, report(description="x.\nhttps://example.com/a " + " ".join(["#a"] * 61)),
                   report(title="タコの心臓はなぜ三つ", audio="ja", text="en"), report(title="Oru naal enna aagum", audio="ta", text=None))
        for one in reports:
            for finding in one["findings"]:
                self.assertIn(finding["source"], GUIDANCE)
                for address in urls_in(finding["detail"]):
                    if "example.com" not in address:
                        self.assertIn(address.rstrip(".,"), GUIDANCE)


# --- Checklist items ---

class ChecklistTagItemTests(unittest.TestCase):
    def item(self, tags, **kwargs) -> dict:
        return items(brief(**kwargs), package(tags=list(tags)))["fixed_tags"]

    def test_over_the_limit_with_the_fixed_tags_missing_says_to_add_them(self):
        item = self.item(f"long tag number {i}" for i in range(30))
        self.assertEqual(item["status"], "action")
        self.assertEqual(item["label"], "Tags: over YouTube's 500-character limit")
        self.assertIn("Remove tags until it fits, and add yt and shorts, which are missing: your rule is that every "
                      "Short carries the tags yt and shorts (your rule, not YouTube's).", item["detail"])
        self.assertNotIn("keeping yt and shorts", item["detail"])

    def test_over_the_limit_with_one_fixed_tag_missing_names_that_one(self):
        item = self.item([*(f"long tag number {i}" for i in range(30)), "yt"])
        self.assertIn("and add shorts, which is missing", item["detail"])

    def test_over_the_limit_with_the_fixed_tags_present_says_to_keep_them(self):
        item = self.item([*(f"long tag number {i}" for i in range(30)), "yt", "shorts"])
        self.assertEqual(item["status"], "action")
        self.assertIn("Remove tags until it fits, keeping yt and shorts.", item["detail"])

    def test_a_long_video_over_the_limit_is_not_told_about_the_fixed_tags(self):
        item = self.item((f"long tag number {i}" for i in range(30)), video_format="tutorial", duration=600)
        self.assertIn("Remove tags until it fits.", item["detail"])
        self.assertNotIn("yt", item["detail"].replace("YouTube", ""))

    def test_fixed_tags_that_are_not_last_are_pointed_out_as_the_owners_rule_only(self):
        item = self.item(("yt", "shorts", "octopus", "sea life"))
        self.assertEqual(item["status"], "check")
        self.assertEqual(item["label"], "Tags: your fixed tags are not at the end of the list")
        self.assertIn("yt and shorts are in the tag list, but not at its end, where your rule puts them.", item["detail"])
        self.assertIn("no YouTube source says tag order matters", item["detail"])

    def test_fixed_tags_at_the_end_are_information_only(self):
        for tags in (("octopus", "sea life", "yt", "shorts"), ("octopus", "YT", "Shorts"), ("yt", "shorts")):
            with self.subTest(tags=tags):
                item = self.item(tags)
                self.assertEqual(item["status"], "info")
                self.assertIn("yt and shorts are in the tag list. They are your fixed tags", item["detail"])
        self.assertTrue(tag_facts(["a", "yt", "shorts"])["fixed_last"])
        self.assertFalse(tag_facts(["yt", "a", "shorts"])["fixed_last"])
        self.assertFalse(tag_facts(["a"])["fixed_last"])

    def test_missing_fixed_tags_are_still_an_action(self):
        item = self.item(("octopus", "shorts"))
        self.assertEqual(item["status"], "action")
        self.assertEqual(item["label"], "Tags: add your fixed tag yt")


class ChecklistKidsItemTests(unittest.TestCase):
    def item(self, **fields) -> dict:
        return items(brief(**fields))["made_for_kids"]

    def test_children_named_only_to_rule_them_out_are_not_a_cue(self):
        for constraint, quoted in (("Not for kids. Adults only.", "Not for kids"),
                                   ("This is not made for children", "not made for children")):
            with self.subTest(constraint=constraint):
                item = self.item(content_constraints=constraint)
                self.assertEqual(item["status"], "check")
                self.assertIn(f'Answer: No, unless children are the main audience. The brief says the video is not for '
                              f'them ("{quoted}").', item["detail"])
                self.assertNotIn("so decide this one deliberately", item["detail"])

    def test_school_children_and_ages_of_twelve_or_under_are_a_cue(self):
        for audience, quoted in (("school students aged 8", "school students aged 8"),
                                 ("primary school pupils", "primary school pupils"),
                                 ("curious 7 year olds and their parents", "7 year olds"),
                                 ("viewers aged 6 to 10", "aged 6 to 10"), ("ages 5-9", "ages 5-9"),
                                 ("anyone under 13 years old", "under 13 years old"),
                                 ("girls aged 9 years old", "aged 9"), ("parents of toddlers", "toddlers")):
            with self.subTest(audience=audience):
                item = self.item(target_audience=audience)
                self.assertIn("Answer: Yes if children are the main audience; No if the video is for a general audience",
                              item["detail"])
                self.assertIn(f'The brief mentions "{quoted}", so decide this one deliberately.', item["detail"])

    def test_adults_and_older_ages_are_not_a_cue(self):
        for audience in ("students aged 18 to 24", "college students", "adults aged 30+", "25 year olds", "under 30s",
                         "people managing a 10 year mortgage", "whisky aged 12 years in oak", "cheese aged 6 months",
                         "learn it in under 5 minutes", "under 10 seconds", "adults aged 9+ years into a career"):
            with self.subTest(audience=audience):
                self.assertIn("Nothing this tool read in the brief says they are.", self.item(target_audience=audience)["detail"])

    def test_not_only_for_kids_denies_nothing(self):
        self.assertIn("so decide this one deliberately", self.item(content_constraints="Not only for kids")["detail"])

    def test_a_denial_in_one_field_does_not_hide_a_cue_in_another(self):
        item = self.item(content_constraints="No swearing", target_audience="kids who like animals")
        self.assertIn('The brief mentions "kids"', item["detail"])


class ChecklistDescriptionLimitTests(unittest.TestCase):
    def test_a_description_over_five_thousand_characters_is_an_action(self):
        item = items(brief(), package(description="Octopus facts explained here. " + "x" * 5000))["description"]
        self.assertEqual(item["status"], "action")
        self.assertEqual(item["label"], "Description: over YouTube's 5,000-character limit")
        self.assertIn("The description is 5,030 characters and YouTube's limit is 5,000: shorten it before you upload.",
                      item["detail"])
        self.assertEqual(item["source"], "https://developers.google.com/youtube/v3/docs/videos")

    def test_more_than_sixty_hashtags_is_an_action(self):
        seventy = " ".join(f"#t{i}a" for i in range(70))
        item = items(brief(), package(description=f"Octopus facts explained here.\n{seventy}"))["description"]
        self.assertEqual(item["status"], "action")
        self.assertEqual(item["label"], "Description: more than 60 hashtags")
        self.assertIn("The title and description carry 70 hashtags, counting every one written.", item["detail"])
        self.assertIn("With more than 60 hashtags on one video YouTube ignores every hashtag on it: remove some.", item["detail"])
        self.assertEqual(item["source"], "https://support.google.com/youtube/answer/6390658")

    def test_exactly_at_the_limits_is_still_ok(self):
        sixty = " ".join(f"#t{i}a" for i in range(60))
        text = f"Octopus facts explained here.\n{sixty}"
        item = items(brief(), package(description=text + "\n" + "x" * (5000 - len(text) - 1)))["description"]
        self.assertEqual(item["status"], "ok")

    def footer_payload(self, footer: str) -> dict:
        creator_brief, pkg = brief(), package()
        checklist = build_upload_checklist(creator_brief=creator_brief, package=pkg, gate={}, channel_scope="connected")
        return {**pkg, "creator_brief": creator_brief, "upload_checklist": checklist, "description_footer": footer,
                "upload_description": f"{pkg['description']}\n\n{footer}"}

    def test_a_footer_that_takes_the_upload_text_past_the_limit_turns_the_item_into_an_action(self):
        payload = self.footer_payload("Thanks for watching and see you soon friends.\n" + "y" * 5000)
        before = {item["id"]: item for item in payload["upload_checklist"]}["description"]
        self.assertEqual(before["status"], "ok")
        checked = with_upload_description_checked(payload)["upload_checklist"]
        after = {item["id"]: item for item in checked}["description"]
        self.assertEqual(after["status"], "action")
        self.assertIn(f"The description is {len(payload['upload_description']):,} characters and YouTube's limit is 5,000",
                      after["detail"])
        # What needs doing sits right after the opening item, and the after-upload note stays last.
        self.assertEqual([item["id"] for item in checked][:2], ["first_seconds", "description"])
        self.assertEqual(checked[-1]["id"], "after_upload")
        self.assertEqual(before["status"], "ok")  # the payload passed in is not changed

    def test_a_footer_of_seventy_hashtags_turns_the_item_into_an_action(self):
        payload = self.footer_payload(" ".join(f"#f{i}x" for i in range(70)))
        after = {item["id"]: item for item in with_upload_description_checked(payload)["upload_checklist"]}["description"]
        self.assertEqual(after["status"], "action")
        # 70 in the footer and the 3 the package's own description ends with.
        self.assertIn("The title and description carry 73 hashtags", after["detail"])

    def test_a_plain_footer_changes_nothing(self):
        payload = self.footer_payload("Thanks for watching.")
        after = {item["id"]: item for item in with_upload_description_checked(payload)["upload_checklist"]}["description"]
        self.assertEqual(after["status"], "ok")


class ChecklistSourceTests(unittest.TestCase):
    def setUp(self):
        self.items = items(brief())

    def test_the_closing_call_to_action_advice_names_the_guide_it_comes_from(self):
        item = self.items["related_video"]
        self.assertEqual(item["source"], "https://support.google.com/youtube/answer/14075157")
        self.assertIn("YouTube's guide to it (14 July 2026, "
                      "https://blog.youtube/creator-and-artist-stories/youtube-related-videos-traffic-guide/) adds: say "
                      "and show the call to action in the last 5 seconds of the Short", item["detail"])

    def test_the_advanced_features_claim_names_the_page_it_comes_from(self):
        item = self.items["pinned_comment"]
        self.assertIn("Pinning a comment needs Advanced features on the channel "
                      "(https://support.google.com/youtube/answer/9890437).", item["detail"])
        self.assertEqual(item["source"], "https://support.google.com/youtube/answer/13748639")

    def test_every_source_and_every_address_written_in_an_item_is_in_the_sheet(self):
        many = [self.items, items(brief(), package(description="x " * 2600)),
                items(brief(), package(tags=["yt", "shorts", "octopus"])),
                items(brief(visuals="Deepfake of a singer"), package(description=" ".join(["#a"] * 61)))]
        for group in many:
            for item in group.values():
                self.assertIn(item["source"], GUIDANCE)
                for address in urls_in(item["detail"]):
                    self.assertIn(address.rstrip(".,"), GUIDANCE)

    def test_the_channel_readiness_advice_is_called_this_tools_suggestion(self):
        other = build_upload_checklist(creator_brief={**brief(), "target_channel": "@new"}, package=package(), gate={},
                                       channel_scope="other")
        detail = {item["id"]: item for item in other}["channel_readiness"]["detail"]
        self.assertIn("this tool's suggestion (not a YouTube rule) is to give it a description and get several videos up",
                      detail)
        self.assertIn("YouTube says the channel's country setting is not used for recommendations", detail)


class OpeningLinesTests(unittest.TestCase):
    """The lead's live run: a first sentence of one or two words told the creator nothing."""

    def test_a_very_short_first_sentence_is_quoted_with_the_next_one(self):
        for script, expected in (
            ("Wait. Stop scrolling. Your phone is listening to you right now.", "Wait. Stop scrolling."),
            ("Look at the tracks. Water seeps in, even when it isn't raining.",
             "Look at the tracks. Water seeps in, even when it isn't raining."),
            ('"Wait." Stop scrolling.', "Wait. Stop scrolling."),
            ("Stop.\nVisual: a city at night\nVO: What if the sun vanished? Eight minutes later, dark.",
             "Stop. What if the sun vanished?"),
            ("ஏன் தெரியுமா? உடல் மாறத் தொடங்கும். பிறகு தூக்கம்.", "ஏன் தெரியுமா? உடல் மாறத் தொடங்கும்."),
        ):
            with self.subTest(script=script):
                self.assertEqual(opening_lines(script), expected)

    def test_a_first_sentence_of_five_words_or_more_stands_alone(self):
        for script in (SLEEP, "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai.",
                       "Hook: Dr. Kumar says sleep matters most. Then more."):
            with self.subTest(script=script):
                self.assertEqual(opening_lines(script), opening_line(script))
        self.assertEqual(opening_lines("One two three four five. Six."), "One two three four five.")
        self.assertEqual(opening_lines("One two three four. Five six."), "One two three four. Five six.")

    def test_a_script_of_one_short_sentence_or_none_is_quoted_as_it_is(self):
        self.assertEqual(opening_lines("No."), "No.")
        self.assertEqual(opening_lines(""), "")
        self.assertEqual(opening_lines(None), "")
        self.assertEqual(opening_lines("[music]\nVisual: a city"), "")

    def test_the_first_item_quotes_both_sentences_and_words_them_as_lines(self):
        detail = items(brief("Wait. Stop scrolling. Your phone is listening to you right now."))["first_seconds"]["detail"]
        self.assertIn('Your script opens with these lines: "Wait. Stop scrolling."', detail)
        self.assertIn("let the first frame already show what those lines are about, and have them heard, and readable "
                      "on screen, from the first frame", detail)
        self.assertIn("This tool's suggestion, not a YouTube rule", detail)

    def test_the_first_item_keeps_its_wording_for_an_ordinary_opening(self):
        detail = items(brief())["first_seconds"]["detail"]
        self.assertIn('Your script opens with this line: "Pull one all-nighter, and your body starts changing within '
                      'hours."', detail)
        self.assertIn("let the first frame already show what that line is about, and have the line heard", detail)

    def test_a_long_video_quotes_the_same_way(self):
        long_form = brief("Wait. Stop scrolling. Today we descale a kettle with citric acid, step by step.",
                          video_format="tutorial", duration=600)
        detail = items(long_form)["first_seconds"]["detail"]
        self.assertIn('Your script opens with these lines: "Wait. Stop scrolling."', detail)
        self.assertIn("Check that the title promises what that opening starts to deliver.", detail)
