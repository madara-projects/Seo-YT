"""Upload checklist: the steps for one video that the copy cannot do, each with its source."""
from __future__ import annotations

import copy
import unittest
from pathlib import Path

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.upload_checklist import build_upload_checklist, looks_hypothetical, opening_line

GUIDANCE = (Path(__file__).resolve().parents[1] / "docs" / "YOUTUBE_SHORTS_GUIDANCE.md").read_text(encoding="utf-8")
ITEM_KEYS = {"id", "label", "status", "detail", "source"}
STATUSES = {"action", "check", "ok", "info"}
FORBIDDEN = (
    "feed rewards", "high-ctr", "algorithm", "go viral", "viral score", "guarantee", "will get more views",
    "boost", "optimised for", "optimized for", "ask yourself", "you will be banned", "will be demonetized",
    "will be demonetised", "will be terminated",
)

SLEEP_SCRIPT = (
    "Pull one all-nighter, and your body starts changing within hours. By morning your brain is clearing less waste. "
    "Your reaction time drops like you have had two drinks. Hunger hormones rise, so you crave sugar. "
    "One good night of sleep starts to undo it."
)
QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
CHENNAI_SCRIPT = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 "
    "degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. "
    "Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth "
    "returns. And your snowman on Marina Beach is just a carrot in the sand."
)
SUBWAY_SCRIPT = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining."
)


def sleep_brief(**overrides) -> dict:
    """(a) A science Short narrated in Tamil, packaged in English, for a channel that is not the connected one."""
    brief = build_creator_brief(
        script=SLEEP_SCRIPT, video_format="youtube_shorts", language="english", duration_seconds=48, voice_over="present",
        visual_requirements="2D animated explainer with an illustrated body diagram",
        unique_angle="What one night without sleep does inside the body, hour by hour",
    )
    return {**brief, "video_language": "tamil", "target_channel": "@newfactschannel", "channel_scope": "other", **overrides}


def sleep_package(**overrides) -> dict:
    return {
        "title": "What an all-nighter does inside your body",
        "description": "One night without sleep changes more than your mood.\n\n#sleep #science #shorts",
        "tags": ["all nighter", "sleep deprivation", "sleep science", "yt", "shorts"],
        "hashtags": ["#sleep", "#science", "#shorts"],
        "thumbnail_texts": ["ONE NIGHT, NO SLEEP"],
        **overrides,
    }


def quote_brief(**overrides) -> dict:
    """(b) An English quote Short for the connected channel."""
    brief = build_creator_brief(
        script=QUOTE, video_format="youtube_shorts", language="english", duration_seconds=14, exact_quote=QUOTE,
        voice_over="present", visual_requirements="Watercolour illustration of an empty chair by a lit window, slow zoom",
    )
    return {**brief, "video_language": "english", "channel_scope": "connected", **overrides}


def quote_package(**overrides) -> dict:
    return {
        "title": "It's lonely because you used to be here",
        "description": "A line for anyone missing someone this Christmas.\n\n#christmas #missingyou #shorts",
        "tags": ["christmas quotes", "missing someone", "yt", "shorts"],
        "hashtags": ["#christmas", "#missingyou", "#shorts"], "thumbnail_texts": ["YOU USED TO BE HERE"],
        **overrides,
    }


def chennai_brief(visuals: str, **overrides) -> dict:
    """(c) A hypothetical about a real place."""
    brief = build_creator_brief(
        script=CHENNAI_SCRIPT, video_format="youtube_shorts", language="english", duration_seconds=40,
        voice_over="present", visual_requirements=visuals,
        claim_restrictions="The snow is imaginary. Never suggest it really snowed or is forecast.",
    )
    return {**brief, "video_language": "english", "channel_scope": "connected", **overrides}


def chennai_package() -> dict:
    return {"title": "What if it snowed in Chennai? Marina Beach turns white",
            "description": "Imagine snow on Marina Beach for one December night.\n\n#chennai #whatif #shorts",
            "tags": ["snow in chennai", "what if", "yt", "shorts"], "hashtags": ["#chennai", "#whatif", "#shorts"],
            "thumbnail_texts": ["SNOW IN CHENNAI?"]}


def build(brief: dict, package: dict, *, gate: dict | None = None, scope: str | None = None) -> list[dict]:
    return build_upload_checklist(
        creator_brief=brief, package=package, gate=gate or {}, channel_scope=scope or brief.get("channel_scope", "connected"),
    )


def by_id(items: list[dict]) -> dict[str, dict]:
    return {item["id"]: item for item in items}


class ContractMixin:
    items: list[dict]

    def test_every_item_has_the_contract_shape_and_a_source_from_the_sheet(self):
        self.assertLessEqual(len(self.items), 12)
        self.assertEqual(len({item["id"] for item in self.items}), len(self.items))
        for item in self.items:
            self.assertEqual(set(item), ITEM_KEYS, item["id"])
            self.assertIn(item["status"], STATUSES, item["id"])
            self.assertTrue(item["label"].strip() and item["detail"].strip(), item["id"])
            self.assertTrue(item["source"].startswith("https://"), item["id"])
            self.assertIn(item["source"], GUIDANCE, item["id"])

    def test_no_sentence_promises_reach_or_threatens(self):
        text = " ".join(f"{item['label']} {item['detail']}" for item in self.items).casefold()
        for phrase in FORBIDDEN:
            self.assertNotIn(phrase, text)

    def test_the_opening_comes_first_and_what_to_read_afterwards_comes_last(self):
        self.assertEqual(self.items[0]["id"], "first_seconds")
        self.assertEqual(self.items[-1]["id"], "after_upload")
        middle = [item["status"] for item in self.items[1:-1]]
        order = {"action": 0, "check": 1, "ok": 2, "info": 3}
        self.assertEqual(middle, sorted(middle, key=order.__getitem__))


class TamilVoiceEnglishTitleTests(ContractMixin, unittest.TestCase):
    def setUp(self):
        self.items = build(sleep_brief(), sleep_package())
        self.by_id = by_id(self.items)

    def test_the_first_item_points_at_the_scripts_opening_line_and_says_it_matters_most(self):
        first = self.items[0]
        self.assertEqual(first["status"], "action")
        self.assertIn("matters most", first["label"])
        self.assertIn("matters more than anything else on this list", first["detail"])
        self.assertIn('"Pull one all-nighter, and your body starts changing within hours."', first["detail"])
        self.assertIn("first frame", first["detail"])
        self.assertIn("chose to watch or swiped away", first["detail"])

    def test_the_language_difference_is_an_action_with_youtubes_own_remedies(self):
        item = self.by_id["language"]
        self.assertEqual(item["status"], "action")
        self.assertIn("narration in Tamil, title in English", item["label"])
        for phrase in ("documents no penalty", "video language setting to Tamil", "title and description language setting to English",
                       "Tamil title and description as a translation", "may increase reach", "multi-language audio"):
            self.assertIn(phrase, item["detail"])
        self.assertNotIn("going by the script's text", item["detail"])

    def test_captions_are_asked_for_in_both_languages(self):
        item = self.by_id["captions"]
        # A suggestion of this tool's, so a "check" and labelled as such: no YouTube rule asks for captions.
        self.assertEqual(item["status"], "check")
        self.assertIn("Tamil captions (your script is already the text)", item["detail"])
        self.assertIn("English translation", item["detail"])
        self.assertIn("this tool's suggestion", item["detail"])

    def test_animated_visuals_get_the_answer_no_with_the_rule(self):
        item = self.by_id["ai_disclosure"]
        self.assertEqual(item["status"], "ok")
        self.assertIn("Answer: No, as long as", item["detail"])
        self.assertIn("YouTube's rule: answer Yes when realistic-looking content shows something that did not happen", item["detail"])

    def test_another_channel_gets_the_readiness_reminder_and_no_borrowed_history(self):
        item = self.by_id["channel_readiness"]
        self.assertEqual(item["status"], "check")
        self.assertIn("@newfactschannel", item["label"])
        self.assertIn("has none of that channel's history", item["detail"])
        for phrase in ("description", "country", "several videos", "not used for recommendations"):
            self.assertIn(phrase, item["detail"])
        self.assertIn("if this is its first, there is nothing to compare with yet", self.by_id["after_upload"]["detail"])

    def test_fixed_tags_are_information_and_earn_nothing(self):
        item = self.by_id["fixed_tags"]
        self.assertEqual(item["status"], "info")
        self.assertIn("yt and shorts are in the tag list", item["detail"])
        self.assertIn("earn nothing", item["detail"])
        self.assertIn("5 tags and 59 of the 500 characters", item["detail"])

    def test_after_upload_names_the_four_figures_and_admits_there_is_no_benchmark(self):
        detail = self.by_id["after_upload"]["detail"]
        for phrase in ("48 hours", "Shown in feed", "Stayed to watch", "average percentage viewed", "engaged views",
                       "publishes no benchmark", "names no window"):
            self.assertIn(phrase, detail)

    def test_the_remaining_reminders_are_present(self):
        self.assertEqual(self.by_id["made_for_kids"]["status"], "check")
        self.assertIn("Answer: No, unless children are the main audience.", self.by_id["made_for_kids"]["detail"])
        self.assertIn("Advanced features", self.by_id["related_video"]["detail"])
        self.assertIn("last 5 seconds", self.by_id["related_video"]["detail"])
        self.assertEqual(self.by_id["pinned_comment"]["status"], "info")
        self.assertIn("optional", self.by_id["pinned_comment"]["label"].casefold())
        self.assertIn("published nothing saying a pinned comment changes reach", self.by_id["pinned_comment"]["detail"])
        self.assertEqual(self.by_id["description"]["status"], "ok")
        # An original script with drawn visuals and no stated AI voice is not template content.
        self.assertNotIn("originality", self.by_id)

    def test_inputs_are_not_changed_and_the_result_repeats(self):
        brief, package, gate = sleep_brief(), sleep_package(), {"warnings": [{"code": "x"}]}
        before = copy.deepcopy((brief, package, gate))
        first = build(brief, package, gate=gate)
        self.assertEqual((brief, package, gate), before)
        self.assertEqual(first, build(brief, package, gate=gate))


class EnglishQuoteOnConnectedChannelTests(ContractMixin, unittest.TestCase):
    def setUp(self):
        self.items = build(quote_brief(), quote_package())
        self.by_id = by_id(self.items)

    def test_one_language_is_ok_and_still_says_which_settings_to_set(self):
        item = self.by_id["language"]
        self.assertEqual(item["status"], "ok")
        self.assertIn("both English", item["label"])
        self.assertIn("Set both to English", item["detail"])
        self.assertEqual(self.by_id["captions"]["status"], "check")

    def test_the_connected_channel_gets_no_readiness_item(self):
        self.assertNotIn("channel_readiness", self.by_id)
        self.assertIn("this channel's own earlier Shorts", self.by_id["after_upload"]["detail"])

    def test_a_quote_short_gets_the_policy_wording_without_alarm(self):
        item = self.by_id["originality"]
        self.assertEqual(item["status"], "check")
        self.assertIn("built on a quotation", item["detail"])
        for phrase in ("That is allowed", "template-made or interchangeable from video to video",
                       "only read out material the creator did not write", "your own script, story or commentary",
                       "judged across the channel"):
            self.assertIn(phrase, item["detail"])
        self.assertIn("answer/1311392", item["source"])

    def test_an_illustrated_quote_needs_no_disclosure(self):
        self.assertEqual(self.by_id["ai_disclosure"]["status"], "ok")
        self.assertIn("Answer: No, as long as", self.by_id["ai_disclosure"]["detail"])

    def test_the_opening_line_is_the_quote(self):
        self.assertIn("Christmas isn't lonely because I'm alone.", self.items[0]["detail"])


class RealisticHypotheticalTests(ContractMixin, unittest.TestCase):
    def setUp(self):
        self.items = build(chennai_brief("Realistic cinematic shots of Marina Beach covered in snow at night"), chennai_package())
        self.by_id = by_id(self.items)

    def test_realistic_visuals_of_an_imagined_event_are_a_check_with_the_rule_and_a_stated_answer(self):
        item = self.by_id["ai_disclosure"]
        self.assertEqual(item["status"], "check")
        self.assertIn("Answer: Yes if a viewer could take the scenes for real footage", item["detail"])
        self.assertIn("YouTube's rule: answer Yes when realistic-looking content shows something that did not happen", item["detail"])
        self.assertIn("disclosure alone does not limit audience or monetization", item["detail"])
        self.assertNotIn("ask yourself", item["detail"].casefold())

    def test_photorealistic_visuals_of_an_imagined_event_require_yes(self):
        for visuals in ("Photorealistic AI video of Marina Beach under snow", "Hyper-realistic drone view, looks like real news footage"):
            with self.subTest(visuals=visuals):
                item = by_id(build(chennai_brief(visuals), chennai_package()))["ai_disclosure"]
                self.assertEqual(item["status"], "action")
                self.assertIn("Answer: Yes.", item["detail"])

    def test_the_same_story_drawn_needs_no_disclosure(self):
        item = by_id(build(chennai_brief("Hand-drawn watercolour animation of Marina Beach"), chennai_package()))["ai_disclosure"]
        self.assertEqual(item["status"], "ok")
        self.assertIn("Answer: No, as long as", item["detail"])


class AiDisclosureEdgeTests(unittest.TestCase):
    def item(self, visuals: str, script: str = SLEEP_SCRIPT, **overrides) -> dict:
        brief = build_creator_brief(script=script, video_format="youtube_shorts", duration_seconds=40, visual_requirements=visuals)
        return by_id(build({**brief, **overrides}, sleep_package()))["ai_disclosure"]

    def test_a_denied_realism_is_not_read_as_realism(self):
        for visuals in ("Flat 2D animation, not realistic", "Unrealistic cartoon style", "Non-realistic paper collage"):
            with self.subTest(visuals=visuals):
                item = self.item(visuals, script=CHENNAI_SCRIPT)
                self.assertEqual(item["status"], "ok")
                self.assertIn("Answer: No, as long as", item["detail"])

    def test_animation_described_as_realistic_is_not_waved_through(self):
        item = self.item("Realistic 3D animation of the subway tunnels", script=SUBWAY_SCRIPT)
        self.assertEqual(item["status"], "check")
        self.assertIn("Answer: Yes if", item["detail"])

    def test_real_footage_of_a_real_subject_is_a_check_that_states_both_answers(self):
        item = self.item("My own camera footage from the sleep lab")
        self.assertEqual(item["status"], "check")
        self.assertIn("Answer: No if this is real footage you have not altered; Yes if", item["detail"])

    def test_an_unknown_look_is_a_check_that_still_gives_the_rule_and_the_answers(self):
        item = self.item("")
        self.assertEqual(item["status"], "check")
        self.assertIn("Answer: No if the video is clearly animated", item["detail"])
        self.assertIn("YouTube's rule", item["detail"])

    def test_the_narration_saying_realistic_is_not_a_description_of_the_visuals(self):
        item = self.item("Flat cartoon animation", script="Imagine a photorealistic painting that fools the eye. It is not real.")
        self.assertEqual(item["status"], "ok")

    def test_an_ai_voice_gets_the_honest_note_that_youtube_does_not_say(self):
        item = self.item("2D animation with an AI voice (text-to-speech)")
        self.assertEqual(item["status"], "ok")
        self.assertIn("YouTube does not say whether a text-to-speech voice", item["detail"])

    def test_hypothetical_is_read_from_the_script_or_the_creators_restriction(self):
        self.assertTrue(looks_hypothetical({"content": SUBWAY_SCRIPT}))
        self.assertTrue(looks_hypothetical({"content": CHENNAI_SCRIPT}))
        self.assertTrue(looks_hypothetical({"content": "Snow fell on the beach.", "claim_restrictions": "The snow is imaginary."}))
        self.assertFalse(looks_hypothetical({"content": SLEEP_SCRIPT}))
        self.assertFalse(looks_hypothetical({}))


class LanguageEdgeTests(unittest.TestCase):
    def test_tamil_written_in_latin_letters_is_one_language(self):
        brief = sleep_brief(language="tanglish")
        item = by_id(build(brief, sleep_package(title="Oru naal thoongaama irundha enna aagum")))["language"]
        self.assertEqual(item["status"], "ok")
        self.assertIn("Tamil written in Latin letters", item["detail"])
        self.assertEqual(by_id(build(brief, sleep_package(title="Oru naal thoongaama irundha enna aagum")))["captions"]["status"], "check")

    def test_a_tamil_title_over_tamil_narration_is_ok(self):
        item = by_id(build(sleep_brief(language="tamil"), sleep_package(title="ஒரு இரவு தூங்காவிட்டால் என்ன ஆகும்")))["language"]
        self.assertEqual(item["status"], "ok")
        self.assertIn("both Tamil", item["label"])

    def test_a_tamil_title_over_english_narration_is_the_same_action_reversed(self):
        brief = sleep_brief(video_language="english")
        item = by_id(build(brief, sleep_package(title="ஒரு இரவு தூங்காவிட்டால் என்ன ஆகும்")))["language"]
        self.assertEqual(item["status"], "action")
        self.assertIn("narration in English, title in Tamil", item["label"])

    def test_a_title_in_two_scripts_is_pointed_at_translations(self):
        item = by_id(build(sleep_brief(), sleep_package(title="All-nighter effects தூக்கமின்மை விளைவுகள்")))["language"]
        self.assertEqual(item["status"], "check")
        self.assertIn("translated title and description for each one", item["detail"])
        self.assertIn("a name or a brand", item["detail"])

    def test_without_a_stated_spoken_language_the_scripts_text_is_used_and_said_to_be(self):
        brief = sleep_brief(content="ஒரு இரவு தூங்காமல் இருந்தால் உங்கள் உடலில் என்ன நடக்கும் தெரியுமா. மூளை குறைவாக சுத்தம் செய்கிறது.")
        del brief["video_language"]
        item = by_id(build(brief, sleep_package()))["language"]
        self.assertEqual(item["status"], "action")
        self.assertIn("narration in Tamil, title in English", item["label"])
        self.assertIn("going by the script's text", item["detail"])

    def test_the_creators_choice_beats_the_scripts_text(self):
        # An English script pasted for a video that is narrated in Tamil: the form's answer decides.
        item = by_id(build(sleep_brief(video_language="Tamil"), sleep_package()))["language"]
        self.assertEqual(item["status"], "action")

    def test_the_forms_default_english_does_not_outvote_a_script_written_in_tamil(self):
        tamil_script = "ஒரு இரவு தூங்காமல் இருந்தால் உங்கள் உடலில் என்ன நடக்கும் தெரியுமா. மூளை குறைவாக சுத்தம் செய்கிறது."
        item = by_id(build(sleep_brief(video_language="english", content=tamil_script), sleep_package()))["language"]
        self.assertEqual(item["status"], "action")
        self.assertIn("narration in Tamil, title in English", item["label"])
        self.assertIn("going by the script's text", item["detail"])
        # A Hindi choice is a choice, not a default: it stands even over a Tamil script.
        hindi = by_id(build(sleep_brief(video_language="hindi", content=tamil_script), sleep_package()))["language"]
        self.assertIn("narration in Hindi", hindi["label"])

    def test_no_narration_means_nothing_to_caption_and_a_language_to_set(self):
        items = by_id(build(quote_brief(voice_over="none"), quote_package()))
        self.assertEqual(items["captions"]["status"], "info")
        self.assertIn("no speech to caption", items["captions"]["detail"])
        self.assertEqual(items["language"]["status"], "check")
        self.assertIn("words on screen", items["language"]["detail"])
        self.assertIn("readable on screen from the first frame", items["first_seconds"]["detail"])

    def test_an_unknown_spoken_language_is_a_check_not_a_guess(self):
        for not_given in ("auto", "", "unknown"):
            with self.subTest(not_given=not_given):
                item = by_id(build(sleep_brief(video_language=not_given, content=""), sleep_package()))["language"]
                self.assertEqual(item["status"], "check")
                self.assertIn("could not tell what language is spoken", item["detail"])

    def test_a_language_this_tool_has_no_code_for_is_still_the_creators_answer(self):
        item = by_id(build(sleep_brief(video_language="Swahili"), sleep_package()))["language"]
        self.assertIn("narration in Swahili, title in English", item["label"])
        regional = by_id(build(sleep_brief(video_language="ta-IN"), sleep_package()))["language"]
        self.assertIn("narration in Tamil, title in English", regional["label"])


class DescriptionAndTagTests(unittest.TestCase):
    def test_links_and_long_credits_in_a_shorts_description_are_checks_with_the_house_line_stated(self):
        credits = "\n".join(f"Music: Track {i} by Artist {i}, licensed under Creative Commons Attribution 4.0" for i in range(5))
        description = f"One night without sleep changes more than your mood.\n\n{credits}\nhttps://creativecommons.org/licenses/by/4.0/"
        item = by_id(build(sleep_brief(), sleep_package(description=description)))["description"]
        self.assertEqual(item["status"], "check")
        self.assertIn("not clickable", item["detail"])
        self.assertIn("credits or licence text", item["detail"])
        self.assertIn("this tool's own line", item["detail"])
        self.assertIn("if it repeats on every upload", item["detail"])
        self.assertIn("answer/13748639", item["source"])

    def test_a_description_that_opens_with_hashtags_is_a_check(self):
        item = by_id(build(sleep_brief(), sleep_package(description="#sleep #science #shorts")))["description"]
        self.assertEqual(item["status"], "check")
        self.assertIn("only hashtags", item["detail"])

    def test_an_empty_description_is_a_check(self):
        self.assertEqual(by_id(build(sleep_brief(), sleep_package(description="")))["description"]["status"], "check")

    def test_a_missing_fixed_tag_is_an_action_labelled_as_the_owners_rule(self):
        item = by_id(build(sleep_brief(), sleep_package(tags=["all nighter", "sleep", "shorts"])))["fixed_tags"]
        self.assertEqual(item["status"], "action")
        self.assertIn("yt", item["label"])
        self.assertIn("your rule, not YouTube's", item["detail"])

    def test_tags_over_the_limit_are_an_action_that_keeps_the_fixed_tags(self):
        tags = [f"keyword number {i}" for i in range(40)] + ["yt", "shorts"]
        item = by_id(build(sleep_brief(), sleep_package(tags=tags)))["fixed_tags"]
        self.assertEqual(item["status"], "action")
        self.assertIn("keeping yt and shorts", item["detail"])
        self.assertIn("developers.google.com", item["source"])

    def test_tags_youtube_would_drop_are_a_check(self):
        item = by_id(build(sleep_brief(), sleep_package(tags=["sleep", "Sleep", "z", "yt", "shorts"])))["fixed_tags"]
        self.assertEqual(item["status"], "check")
        self.assertIn("silently drops", item["detail"])

    def test_a_comma_separated_tag_string_is_read_as_a_list(self):
        item = by_id(build(sleep_brief(), sleep_package(tags="all nighter, sleep science, yt, shorts")))["fixed_tags"]
        self.assertEqual(item["status"], "info")
        self.assertIn("4 tags", item["detail"])

    def test_more_tags_never_reads_better_than_fewer(self):
        few = by_id(build(sleep_brief(), sleep_package(tags=["sleep", "yt", "shorts"])))["fixed_tags"]
        many = by_id(build(sleep_brief(), sleep_package(tags=[f"tag{i}" for i in range(30)] + ["yt", "shorts"])))["fixed_tags"]
        self.assertEqual((few["status"], few["label"]), (many["status"], many["label"]))


class TemplateAndAudienceTests(unittest.TestCase):
    def test_the_gates_repetition_notes_bring_the_originality_item(self):
        for gate in (
            {"warnings": [{"code": "recent_title_repetition", "severity": "warning"}]},
            {"rejected_candidates": [{"title": "x", "issues": [{"code": "generic_template"}]}]},
            {"issues": [{"code": "repeated_emoji_template"}]},
        ):
            with self.subTest(gate=gate):
                item = by_id(build(sleep_brief(), sleep_package(), gate=gate))["originality"]
                self.assertIn("pattern of recent packages", item["detail"])
                # A rejected title did not ship: the item must not say the shipped title repeats.
                self.assertEqual("rejected_candidates" in gate, "a title the quality gate rejected" in item["detail"])
        self.assertNotIn("originality", by_id(build(sleep_brief(), sleep_package(), gate={"warnings": [{"code": "unrelated_tag"}]})))

    def test_an_ai_voice_brings_it_too_and_says_ai_voices_are_not_banned(self):
        brief = sleep_brief(visual_requirements="2D animated explainer, AI voice narration")
        item = by_id(build(brief, sleep_package()))["originality"]
        self.assertIn("text-to-speech or AI voice", item["detail"])
        self.assertIn("bans neither AI voices nor animation", item["detail"])

    def test_a_brief_aimed_at_children_makes_the_kids_answer_a_real_decision(self):
        item = by_id(build(sleep_brief(target_audience="Bedtime facts for kids aged 5 to 8"), sleep_package()))["made_for_kids"]
        self.assertEqual(item["status"], "check")
        self.assertIn("Answer: Yes if children are the main audience", item["detail"])

    def test_a_script_that_merely_mentions_children_does_not(self):
        brief = sleep_brief(content="Children need more sleep than adults. " + SLEEP_SCRIPT)
        self.assertIn("Answer: No, unless children are the main audience.", by_id(build(brief, sleep_package()))["made_for_kids"]["detail"])

    def test_a_script_addressed_to_children_does(self):
        for content in ("ABC song for toddlers. A is for apple.", "A nursery rhyme about the moon.", "குழந்தைகளுக்கான கதை. ஒரு ஊரில் ஒரு முயல்."):
            with self.subTest(content=content):
                item = by_id(build(sleep_brief(content=content), sleep_package()))["made_for_kids"]
                self.assertIn("Answer: Yes if children are the main audience", item["detail"])

    def test_no_connected_channel_is_said_plainly(self):
        item = by_id(build(sleep_brief(target_channel=""), sleep_package(), scope="none_connected"))["channel_readiness"]
        self.assertIn("No channel is connected", item["detail"])

    def test_another_channel_without_a_name_still_gets_the_item(self):
        item = by_id(build(sleep_brief(target_channel=""), sleep_package(), scope="other"))["channel_readiness"]
        self.assertIn("a channel other than the connected one", item["detail"])


class ReviewedAiDisclosureTests(unittest.TestCase):
    """Cases an independent review found the first version answered "No" to on a single word."""

    def item(self, visuals: str, script: str = SUBWAY_SCRIPT, **overrides) -> dict:
        brief = build_creator_brief(script=script, video_format="youtube_shorts", duration_seconds=40, visual_requirements=visuals)
        return by_id(build({**brief, **overrides}, sleep_package()))["ai_disclosure"]

    def test_innocent_words_never_give_the_answer_no(self):
        for visuals in (
            "AI video of Elon Musk painting a wall in his house",
            "long drawn out drone shots of the real city",
            "stylish drone shots",
            "stock clips that illustrate the point",
            "live sketch comedy filmed in studio",
            "clips of a stand-up comic on stage, real footage",
            "me at a whiteboard, filmed on my phone",
            "real microscope footage of a disease vector mosquito",
            "never live-action; photoreal CGI",
            "AI voice clone of Modi over cartoon",
        ):
            with self.subTest(visuals=visuals):
                item = self.item(visuals)
                self.assertNotEqual(item["status"], "ok")
                self.assertNotIn("Answer: No, as long as", item["detail"])

    def test_photoreal_cgi_of_a_what_if_requires_yes(self):
        item = self.item("never live-action; photoreal CGI")
        self.assertEqual(item["status"], "action")
        self.assertIn("Answer: Yes.", item["detail"])

    def test_imitating_a_real_person_requires_yes_whatever_the_style_or_script(self):
        # Round 2 (REVIEW2 M6): a word in the notes is not the video, so the item states the
        # condition for Yes and leads with it; it no longer says a flat "Answer: Yes."
        for visuals, script in (("AI voice clone of Modi over cartoon", SUBWAY_SCRIPT),
                                ("Deepfake of the Prime Minister speaking", SLEEP_SCRIPT),
                                ("Face swap with a film star, cartoon background", SLEEP_SCRIPT)):
            with self.subTest(visuals=visuals):
                item = self.item(visuals, script=script)
                self.assertEqual(item["status"], "check")
                self.assertTrue(item["detail"].startswith(
                    "Answer: Yes if a real person's face or voice is imitated in the video."), item["detail"])
                self.assertIn("a real person made to say or do something they did not is the first case", item["detail"])
                self.assertNotIn("Answer: Yes.", item["detail"])
                self.assertNotIn("Answer: No", item["detail"])
        own = self.item("2D animation, narrated with a voice clone of my own voice", script=SLEEP_SCRIPT)
        self.assertEqual(own["status"], "ok")

    def test_a_named_kind_of_real_person_is_a_check_that_says_when_yes_applies(self):
        item = self.item("Cartoon of a politician giving a speech", script=SLEEP_SCRIPT)
        self.assertEqual(item["status"], "check")
        self.assertIn("answer Yes if a real person is shown saying or doing something they did not", item["detail"])

    def test_ai_music_as_the_subject_is_a_check_and_the_rule_names_it(self):
        item = self.item("Animated visualiser for my AI-generated song (Suno)", script=SLEEP_SCRIPT)
        self.assertEqual(item["status"], "check")
        self.assertIn("answer Yes if AI-generated music is the main focus", item["detail"])
        self.assertIn("when AI-generated music is the main focus", item["detail"])

    def test_pictures_not_meant_to_look_real_are_not_called_realistic(self):
        item = self.item("AI images, not meant to look real")
        self.assertNotEqual(item["status"], "action")
        self.assertNotIn("Answer: Yes.", item["detail"])

    def test_only_the_visual_description_says_how_the_video_looks(self):
        item = self.item("", script=SLEEP_SCRIPT, proof="I painted my house last year", thumbnail_idea="2D text over photo",
                         creator_intent="An animated tone of voice")
        self.assertEqual(item["status"], "check")
        self.assertIn("The brief does not describe the visuals.", item["detail"])
        self.assertNotIn("youtube_shorts", item["detail"])

    def test_the_no_answer_is_conditional_and_says_what_would_change_it(self):
        item = self.item("Flat 2D cartoon animation of the subway", script=SLEEP_SCRIPT)
        self.assertEqual(item["status"], "ok")
        self.assertIn("as long as the finished video looks the way the brief describes it", item["detail"])
        self.assertIn("becomes Yes if a real person's face or voice is imitated", item["detail"])

    def test_figures_of_speech_are_not_thought_experiments(self):
        for content in ("Imagine Dragons released a new album.", "I can't imagine a better phone.",
                        "Suppose you save 100 rupees a day.", "What if I told you the pumps run all day?"):
            with self.subTest(content=content):
                self.assertFalse(looks_hypothetical({"content": content}))
        self.assertFalse(looks_hypothetical({"content": "x", "content_constraints": "no fiction"}))
        self.assertFalse(looks_hypothetical({"content": "x", "claim_restrictions": "This is not real estate advice"}))
        # The gate's own reading decides (source_fidelity.source_is_hypothetical): one "imagine"
        # beside a plain statement is not yet a thought experiment, two framing cues are.
        self.assertFalse(looks_hypothetical({"content": "The city is quiet. Imagine the pumps stopping."}))
        self.assertTrue(looks_hypothetical({"content": (
            "The city is quiet. Imagine the pumps stopping. In this version, the tunnels would fill within days.")}))
        self.assertTrue(looks_hypothetical({"content": "x", "claim_restrictions": "This is not real."}))


class ReviewedLanguageTests(unittest.TestCase):
    def test_a_brief_straight_from_the_builder_has_no_spoken_language_and_the_item_says_it_guessed(self):
        brief = build_creator_brief(script=SLEEP_SCRIPT, video_format="youtube_shorts", duration_seconds=48)
        self.assertNotIn("video_language", brief)
        item = by_id(build(brief, sleep_package()))["language"]
        self.assertIn("going by the script's text: the spoken language was not given", item["detail"])

    def test_an_english_title_under_a_hindi_or_tamil_package_language_is_not_called_romanised(self):
        for language in ("hindi", "tamil"):
            with self.subTest(language=language):
                brief = sleep_brief(video_language=language, language=language)
                item = by_id(build(brief, sleep_package(title="Why NYC floods")))["language"]
                self.assertEqual(item["status"], "action")
                self.assertIn("title in English", item["label"])

    def test_a_marathi_title_under_marathi_narration_is_one_language(self):
        brief = sleep_brief(video_language="marathi", language="marathi")
        item = by_id(build(brief, sleep_package(title="झोप न घेतल्यास काय होते")))["language"]
        self.assertEqual(item["status"], "ok")
        self.assertIn("both Marathi", item["label"])

    def test_a_brand_name_in_a_tamil_title_is_not_told_to_pick_one_language(self):
        item = by_id(build(sleep_brief(language="tamil"), sleep_package(title="iPhone 16 Pro Max விமர்சனம்")))["language"]
        self.assertIn("If those words are a name or a brand, there is nothing to change", item["detail"])
        self.assertNotIn("Pick one language", item["detail"])

    def test_the_language_item_does_not_predict_what_viewers_will_do(self):
        detail = by_id(build(sleep_brief(), sleep_package()))["language"]["detail"]
        self.assertNotIn("swipe", detail)
        self.assertIn("documents no penalty", detail)

    def test_captions_without_a_script_do_not_claim_the_script_is_the_text(self):
        item = by_id(build(sleep_brief(content=""), sleep_package()))["captions"]
        self.assertNotIn("your script is already the text", item["detail"])

    def test_the_first_frame_advice_is_labelled_as_this_tools_own(self):
        for brief in (sleep_brief(), {"video_format": "youtube_shorts"}):
            detail = build(brief, sleep_package())[0]["detail"]
            self.assertIn("suggestion, not a YouTube rule", detail)


class LongFormAndGarbageTests(unittest.TestCase):
    def test_a_long_video_gets_no_shorts_only_items_and_is_told_why(self):
        brief = build_creator_brief(script="How to set up a home studio, step by step. First pick the room.",
                                    video_format="tutorial", duration_seconds=600)
        items = build({**brief, "video_language": "english"}, {"title": "How to set up a home studio", "description":
                      "A step by step home studio setup.\nGear list: https://example.com/gear", "tags": ["home studio"]})
        ids = [item["id"] for item in items]
        self.assertEqual(ids[0], "first_seconds")
        for shorts_only in ("related_video", "pinned_comment", "after_upload"):
            self.assertNotIn(shorts_only, ids)
        self.assertIn("does not describe a Short", items[0]["detail"])
        found = by_id(items)
        # A link in a long video's description is clickable, and no fixed tags are owed.
        self.assertEqual(found["description"]["status"], "ok")
        self.assertNotIn("no links", found["description"]["detail"])
        self.assertNotIn("not clickable", found["description"]["detail"])
        self.assertEqual(found["fixed_tags"]["status"], "info")
        self.assertNotIn("yt and shorts", found["fixed_tags"]["detail"])
        for item in items:
            self.assertIn(item["source"], GUIDANCE)

    def test_empty_and_wrong_typed_input_gives_a_list_not_an_error(self):
        for brief, package, gate, scope in (
            ({}, {}, {}, ""),
            (None, None, None, None),
            ({"content": None, "voice_over": None}, {"tags": None, "title": None, "description": None}, {"warnings": "x"}, "other"),
            ({"video_format": "youtube_shorts"}, {"tags": [None, 3, ""], "title": 42}, {"rejected_candidates": [None, "x"]}, "connected"),
            ({"video_format": "youtube_shorts", "content": 7}, {"tags": True, "description": ["x"]}, {"warnings": True, "issues": 3}, 5),
            ({"visual_requirements": ["realistic"], "voice_over": 0}, {"tags": {"a": 1}}, {"rejected_candidates": [{"issues": True}]}, None),
        ):
            with self.subTest(brief=brief):
                items = build_upload_checklist(creator_brief=brief, package=package, gate=gate, channel_scope=scope)
                self.assertTrue(items)
                self.assertEqual(items[0]["id"], "first_seconds")
                for item in items:
                    self.assertEqual(set(item), ITEM_KEYS)
                    self.assertIn(item["status"], STATUSES)

    def test_a_null_in_the_tag_list_is_not_counted_as_a_tag(self):
        item = by_id(build(sleep_brief(), sleep_package(tags=[None, "sleep", "yt", "shorts"])))["fixed_tags"]
        self.assertIn("3 tags", item["detail"])

    def test_a_short_without_a_script_says_it_cannot_point_at_the_opening(self):
        items = build({"video_format": "youtube_shorts"}, sleep_package())
        self.assertIn("has no script for this video", items[0]["detail"])


class OpeningLineTests(unittest.TestCase):
    def test_labels_and_stage_directions_are_not_the_opening_line(self):
        script = "Visual: a dark bedroom, clock at 3 AM\n[Scene 1]\nVoice-over: Pull one all-nighter, and your body changes. Then more."
        self.assertEqual(opening_line(script), "Pull one all-nighter, and your body changes.")
        self.assertEqual(opening_line("\n\n  “Stay.” She said nothing else."), "Stay.")
        self.assertEqual(opening_line("ஒரு இரவு தூங்காவிட்டால் என்ன ஆகும்? மூளை சோர்வடையும்."), "ஒரு இரவு தூங்காவிட்டால் என்ன ஆகும்?")
        self.assertEqual(opening_line(""), "")
        for script, expected in (
            ("Mr. Smith went home. Then he slept.", "Mr. Smith went home."),
            ("U.S. troops landed. It was dawn.", "U.S. troops landed."),
            ("1. First point is sleep. Second is food.", "1. First point is sleep."),
            ("Dr. Kumar says 3.5 hours is not enough. He is right.", "Dr. Kumar says 3.5 hours is not enough."),
            ("Visuals - they matter more than you think. Here is why.", "Visuals - they matter more than you think."),
        ):
            with self.subTest(script=script):
                self.assertEqual(opening_line(script), expected)
        self.assertEqual(opening_line(None), "")
