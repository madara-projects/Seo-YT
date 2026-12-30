"""Public video check: facts, sourced findings, and what public data cannot show.

The first fixture is the real case that prompted the feature: a Short with 2
views 13 hours after publishing, on a channel with 8 subscribers and one
public video, narrated in Tamil under an English title.
"""
from __future__ import annotations

import copy
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from win_engine.analysis.public_video_check import (
    NOT_A_CAUSE,
    check_public_video,
    count_emoji,
    description_facts,
    dominant_script,
    extract_hashtags,
    find_urls,
    longest_caps_run,
    tag_facts,
    youtube_tag_length,
)

NOW = datetime(2026, 12, 24, 7, 0, tzinfo=timezone.utc)
GUIDANCE = (Path(__file__).resolve().parents[1] / "docs" / "YOUTUBE_SHORTS_GUIDANCE.md").read_text(encoding="utf-8")
REPORT_KEYS = {"video", "channel", "findings", "too_early", "unknowable", "checked_at"}
VIDEO_KEYS = {
    "id", "title", "description", "tags", "hashtags", "published_at", "age_hours", "duration_seconds", "is_short",
    "category", "audio_language", "text_language", "captions", "views", "likes", "comments",
}
CHANNEL_KEYS = {"title", "subscribers", "video_count", "description_present", "country", "keywords_present"}
# Wording a report must never use: a stated cause, or a promise about reach.
FORBIDDEN = (
    "feed rewards", "high-ctr", "algorithm", "go viral", "viral score", "guarantee", "will get more views",
    "boost", "optimised for", "optimized for", "the reason your", "because your title", "is why your",
    "caused the low", "explains the low", "explains why",
)

CREDITS = "\n".join([
    "Credits:",
    'Music: "Deep Relaxation" by Kevin MacLeod (incompetech.com), licensed under Creative Commons: By Attribution 4.0',
    "https://creativecommons.org/licenses/by/4.0/",
    "Brain scan footage: Wellcome Collection, CC BY 4.0, https://wellcomecollection.org/works",
    "Sound effects from Pixabay (Pixabay Content License) https://pixabay.com/sound-effects/",
    "Clock and bedroom illustrations: generated for this video; additional icons by Freepik via Flaticon (Flaticon licence).",
    "Sleep cycle diagram adapted from Wikimedia Commons, CC BY-SA 3.0, https://commons.wikimedia.org/wiki/File:Sleep_Hypnogram.svg",
    "Research summarised from public health pages of the CDC and the NHS; this video is general information, not medical advice.",
    "Fonts: Noto Sans Tamil and Inter, SIL Open Font License 1.1, https://openfontlicense.org",
    "Disclaimer: all trademarks and copyrighted material belong to their respective owners and are used under fair use.",
])
# The description and tags of the published Short, as the public API returned them on 24 Dec 2026.
REAL_DESCRIPTION = (
    "நைட் ஃபுல்லா தூங்காம இருந்தா, உடம்புக்குள்ள என்ன நடக்கும்? What happens inside your body if you stay "
    "up all night?\n"
    "\n"
    "This video explains how the body works. It is not medical advice.\n"
    "\n"
    "Source for the 17-hour claim: Williamson & Feyer (2000), \"Moderate sleep deprivation produces "
    "impairments in cognitive and motor performance equivalent to legally prescribed levels of alcohol "
    "intoxication\", Occupational and Environmental Medicine 57(10).\n"
    "\n"
    "Tamil narration voice: AI4Bharat Indic-TTS (FastPitch + HiFi-GAN), MIT License - "
    "https://github.com/AI4Bharat/Indic-TTS (G. K. Kumar, Praveen S V, P. Kumar, M. M. Khapra, K. "
    "Nandakumar, \"Towards Building Text-To-Speech Systems for the Next Billion Users\", ICASSP 2023). "
    "Trained on the IndicTTS database, IIT Madras (CC BY 4.0). English narration voice: Kokoro-82M "
    "(hexgrad/Kokoro-82M), Apache License 2.0. Motion data: CMU Graphics Lab Motion Capture Database "
    "(mocap.cs.cmu.edu), created with funding from NSF EIA-0196217.\n"
    "\n"
    "#shorts #tamil #science #sleep"
)
REAL_TAGS = [
    "நைட்", "தூக்கம்", "அடினோசின்", "மைக்ரோஸ்லீப்", "tamil science", "tamil facts", "therla bro", "all nighter",
    "all nighter effects", "adenosine sleep pressure", "coffee and adenosine", "sleep science facts",
    "sleep deprivation effects", "microsleep", "body clock", "circadian rhythm", "yt", "shorts",
]
# Thirteen hours after it was published.
REAL_NOW = datetime(2026, 12, 24, 5, 30, 19, tzinfo=timezone.utc)


def real_video() -> dict:
    return {
        "id": "ySFJOI7G5a0",
        "snippet": {
            "publishedAt": "2026-12-23T16:30:19Z", "channelId": "UCnewchannel0000000000000",
            "title": "What an all-nighter does inside your body #shorts",
            "description": REAL_DESCRIPTION, "tags": list(REAL_TAGS), "categoryId": "22",
            "defaultLanguage": "en", "defaultAudioLanguage": "ta", "liveBroadcastContent": "none",
        },
        "statistics": {"viewCount": "2", "likeCount": "0", "commentCount": "0"},
        "contentDetails": {"duration": "PT49S", "caption": "false"},
        "status": {"privacyStatus": "public", "madeForKids": False},
    }


def real_channel() -> dict:
    return {
        "id": "UCnewchannel0000000000000",
        "snippet": {"title": "Therla Bro", "description": "", "publishedAt": "2026-12-20T00:00:00Z"},
        "statistics": {"subscriberCount": "8", "videoCount": "1", "hiddenSubscriberCount": False},
        "brandingSettings": {"channel": {"title": "Therla Bro"}},
    }


def healthy_video(**snippet) -> dict:
    return {
        "id": "healthyvid1",
        "snippet": {
            "publishedAt": "2026-12-10T07:00:00Z", "channelId": "UCbig",
            "title": "Why octopuses have three hearts",
            "description": "Two hearts pump blood through the gills and one sends it round the body.\n\n#octopus #biology",
            "tags": ["octopus", "octopus hearts", "marine biology", "yt", "shorts"],
            "categoryId": "27", "defaultLanguage": "en", "defaultAudioLanguage": "en", **snippet,
        },
        "statistics": {"viewCount": "4200", "likeCount": "310", "commentCount": "12"},
        "contentDetails": {"duration": "PT41S", "caption": "true"},
        "status": {"privacyStatus": "public", "madeForKids": False},
    }


def healthy_channel() -> dict:
    return {
        "id": "UCbig",
        "snippet": {"title": "Sea Facts", "description": "Short explainers about the ocean.", "country": "IN"},
        "statistics": {"subscriberCount": "52000", "videoCount": "210"},
        "brandingSettings": {"channel": {"keywords": "ocean biology explainers"}},
    }


def flat_short(video_id: str, views: int, *, duration: str = "PT40S") -> dict:
    """A row as YouTubeClient.list_channel_videos returns it."""
    return {"video_id": video_id, "channel_id": "UCbig", "title": video_id, "description": "",
            "published_at": "2026-11-01T00:00:00Z", "duration": duration, "view_count": str(views)}


def by_id(report: dict) -> dict[str, dict]:
    return {finding["id"]: finding for finding in report["findings"]}


def all_text(report: dict) -> str:
    parts = [f"{finding['title']} {finding['detail']}" for finding in report["findings"]]
    return " ".join([*parts, *report["unknowable"]]).casefold()


class RealCaseTests(unittest.TestCase):
    def setUp(self):
        self.report = check_public_video(real_video(), real_channel(), channel_videos=None, now=REAL_NOW)
        self.findings = by_id(self.report)

    def test_the_report_has_the_contract_shape(self):
        self.assertEqual(set(self.report), REPORT_KEYS)
        self.assertEqual(set(self.report["video"]), VIDEO_KEYS)
        self.assertEqual(set(self.report["channel"]), CHANNEL_KEYS)
        for finding in self.report["findings"]:
            self.assertEqual(set(finding), {"id", "severity", "title", "detail", "source", "group"})
            self.assertIn(finding["group"], {"context", "check"})
            self.assertIn(finding["severity"], {"problem", "improve", "ok", "info"})
        self.assertEqual(self.report["checked_at"], REAL_NOW.isoformat())

    def test_the_facts_are_read_from_the_public_record(self):
        video, channel = self.report["video"], self.report["channel"]
        self.assertEqual((video["id"], video["views"], video["likes"], video["comments"]), ("ySFJOI7G5a0", 2, 0, 0))
        self.assertEqual(video["age_hours"], 13.0)
        self.assertEqual((video["duration_seconds"], video["is_short"]), (49, True))
        self.assertEqual(video["category"], "People & Blogs")
        self.assertEqual((video["audio_language"], video["text_language"]), ("ta", "en"))
        self.assertIs(video["captions"], False)
        self.assertEqual(len(video["tags"]), 18)
        self.assertEqual(video["hashtags"], ["#shorts", "#tamil", "#science", "#sleep"])
        self.assertEqual((channel["subscribers"], channel["video_count"]), (8, 1))
        self.assertIs(channel["description_present"], False)
        self.assertIsNone(channel["country"])
        self.assertIs(channel["keywords_present"], False)

    def test_thirteen_hours_is_too_early_and_the_report_says_so_first(self):
        self.assertIs(self.report["too_early"], True)
        first = self.report["findings"][0]
        self.assertEqual(first["id"], "too_early")
        self.assertIn("13 hours", first["title"])
        self.assertIn("too early to judge", first["detail"])
        self.assertIn("picked up", first["detail"])
        # The 48 hours is the tool's own line, and the finding owns up to that.
        self.assertIn("not YouTube's", first["detail"])

    def test_two_views_are_described_as_starts_not_as_watching(self):
        finding = self.findings["views_are_starts"]
        self.assertEqual(finding["severity"], "info")
        self.assertIn("starts to play", finding["detail"])

    def test_the_spoken_and_written_languages_are_reported_as_different(self):
        finding = self.findings["language_mismatch"]
        self.assertEqual(finding["severity"], "improve")
        self.assertIn("Tamil", finding["title"])
        self.assertIn("English", finding["title"])
        self.assertIn("documents no penalty", finding["detail"])
        self.assertIn("translation", finding["detail"])

    def test_shorts_hashtag_in_the_title_is_flagged_as_unneeded(self):
        finding = self.findings["title_hashtag_shorts"]
        # Information, not a fault: YouTube calls the hashtag harmless and optional.
        self.assertEqual(finding["severity"], "info")
        self.assertIn("shape", finding["detail"])
        self.assertIn("harmless and optional", finding["detail"])
        self.assertIn("7 of the title's 49 characters", finding["detail"])
        self.assertIn(NOT_A_CAUSE, finding["detail"])

    def test_the_credits_share_of_the_description_is_measured(self):
        finding = self.findings["description_credits_share"]
        self.assertEqual(finding["severity"], "improve")
        # 522 characters of voice, data and licence credits out of 955; the cited study is not counted as a credit.
        self.assertIn("About 55% of the description", finding["title"])
        self.assertIn("About 522 of the description's 955 characters", finding["detail"])
        self.assertIn("this tool's own", finding["detail"])
        # The line that says what the video is was found, so the opening is not the complaint.
        self.assertNotIn("description_first_line", self.findings)
        # The typed https link and the bare "mocap.cs.cmu.edu".
        # The public API never confirms a video's shape, so the Shorts rule is stated as a condition (REVIEW2).
        self.assertIn("2 links in the description", self.findings["description_links_not_clickable"]["title"])
        self.assertIn("If this is a Short (the public API cannot confirm its shape)",
                      self.findings["description_links_not_clickable"]["detail"])
        self.assertIn("at least 200 characters and 50% of the text", finding["detail"])

    def test_the_channel_is_described_as_new_and_its_page_as_empty(self):
        small = self.findings["channel_new_or_small"]
        self.assertEqual(small["severity"], "info")
        self.assertIn("8 subscribers and 1 public video", small["title"])
        self.assertIn("not a penalty", small["detail"])
        self.assertIn("this tool's own line", small["detail"])
        self.assertIn("every Short gets a chance", small["detail"])
        self.assertIn("searchenginejournal.com", small["source"])
        empty = self.findings["channel_profile_incomplete"]
        self.assertEqual(empty["severity"], "info")
        self.assertIn("description, country or keywords", empty["title"])
        self.assertIn("not used for recommendations", empty["detail"])
        self.assertIn("this tool's suggestion, not a YouTube rule", empty["detail"])

    def test_category_tags_and_fixed_tags_are_information_only(self):
        self.assertEqual(self.findings["category"]["severity"], "info")
        self.assertIn("People & Blogs", self.findings["category"]["title"])
        self.assertIn("YouTube has published nothing that ties the category to", self.findings["category"]["detail"])
        self.assertNotIn("no bearing on reach", self.findings["category"]["detail"])
        self.assertEqual(self.findings["tags_fixed"]["severity"], "info")
        self.assertIn("earn nothing", self.findings["tags_fixed"]["detail"])
        self.assertEqual(self.findings["tags_mixed_scripts"]["severity"], "info")
        self.assertIn(self.findings["tags_summary"]["severity"], {"ok", "info"})

    def test_missing_captions_are_information_and_called_this_tools_suggestion(self):
        finding = self.findings["captions_missing"]
        self.assertEqual(finding["severity"], "info")
        self.assertIn("this tool's suggestion", finding["detail"])
        self.assertIn(NOT_A_CAUSE, finding["detail"])

    def test_hashtags_are_counted_across_title_and_description_without_a_recommended_number(self):
        finding = self.findings["hashtags_count"]
        self.assertEqual(finding["severity"], "ok")
        # "#shorts" is written twice, in the title and in the description. The limit counts every
        # hashtag written (REVIEW2 M8), so that is five, four of them different.
        self.assertIn("5 hashtags (4 different)", finding["title"])
        self.assertEqual(len(self.report["video"]["hashtags"]), 4)
        self.assertIn("Up to three", finding["detail"])
        self.assertIn("gives no ideal number", finding["detail"])

    def test_nothing_in_this_video_breaks_a_hard_rule(self):
        self.assertEqual([f["id"] for f in self.report["findings"] if f["severity"] == "problem"], [])

    def test_the_unknowable_list_names_the_private_figures_and_where_to_read_them(self):
        unknowable = self.report["unknowable"]
        joined = " ".join(unknowable)
        for figure in ("Shown in feed", "Stayed to watch", "Average percentage viewed", "Traffic sources",
                       "retention curve", "Engaged views"):
            self.assertIn(figure, joined)
        studio_lines = [line for line in unknowable if "YouTube Studio" in line]
        self.assertGreaterEqual(len(studio_lines), 6)
        self.assertIn("not the metadata checks in this report", unknowable[-1])
        self.assertIn("seasonality", unknowable[-1])
        self.assertIn("cannot name a reason for low reach", unknowable[-1])
        # No uploads were given, so the comparison is listed as unknown rather than left out silently.
        self.assertTrue(any("other recent Shorts" in line for line in unknowable))
        self.assertNotIn("views_vs_channel", self.findings)

    def test_the_report_never_claims_a_cause(self):
        text = all_text(self.report)
        for phrase in FORBIDDEN:
            self.assertNotIn(phrase, text)

    def test_every_finding_cites_a_page_from_the_guidance_sheet(self):
        for finding in self.report["findings"]:
            self.assertTrue(finding["source"].startswith("https://"), finding["id"])
            self.assertIn(finding["source"], GUIDANCE, finding["id"])

    def test_cosmetic_findings_say_they_do_not_explain_low_reach(self):
        for finding_id in ("title_hashtag_shorts", "description_credits_share", "description_links_not_clickable",
                           "channel_profile_incomplete", "captions_missing"):
            self.assertIn("would not explain low reach by itself", self.findings[finding_id]["detail"], finding_id)

    def test_the_check_is_pure_and_repeatable(self):
        video, channel = real_video(), real_channel()
        before = copy.deepcopy((video, channel))
        again = check_public_video(video, channel, channel_videos=None, now=REAL_NOW)
        self.assertEqual((video, channel), before)
        self.assertEqual(again, self.report)


class HealthyVideoTests(unittest.TestCase):
    def setUp(self):
        self.uploads = [flat_short(f"other{i:06d}", views) for i, views in enumerate([900, 1500, 2600, 3100, 5200, 8000])]
        self.uploads.append(flat_short("healthyvid1", 4200))
        self.uploads.append(flat_short("longvideo01", 990000, duration="PT12M"))
        self.report = check_public_video(healthy_video(), healthy_channel(), channel_videos=self.uploads, now=NOW)
        self.findings = by_id(self.report)

    def test_a_clean_short_on_an_established_channel_has_nothing_to_fix(self):
        severities = {finding["severity"] for finding in self.report["findings"]}
        self.assertNotIn("problem", severities)
        self.assertNotIn("improve", severities)
        self.assertIs(self.report["too_early"], False)
        for finding_id in ("title_ok", "language_ok", "description_ok", "hashtags_count", "tags_summary", "format_short",
                           "captions_present"):
            self.assertEqual(self.findings[finding_id]["severity"], "ok", finding_id)
        self.assertNotIn("channel_new_or_small", self.findings)
        self.assertNotIn("channel_profile_incomplete", self.findings)

    def test_views_are_ranked_against_the_channels_other_shorts_only(self):
        finding = self.findings["views_vs_channel"]
        self.assertEqual(finding["severity"], "info")
        # Six other Shorts: the video itself and the 12-minute video are left out.
        self.assertIn("6 other recent Shorts", finding["detail"])
        self.assertIn("median of 2,850", finding["detail"])
        self.assertIn("ranks 3rd of 7", finding["detail"])
        self.assertIn("not a verdict", finding["detail"])
        self.assertFalse(any("other recent Shorts" in line for line in self.report["unknowable"]))

    def test_even_a_clean_report_lists_what_it_cannot_know_and_claims_nothing(self):
        self.assertIn("Shown in feed", " ".join(self.report["unknowable"]))
        text = all_text(self.report)
        for phrase in FORBIDDEN:
            self.assertNotIn(phrase, text)
        for finding in self.report["findings"]:
            self.assertIn(finding["source"], GUIDANCE, finding["id"])


class TimingTests(unittest.TestCase):
    def report(self, published: datetime, now: datetime = NOW) -> dict:
        video = healthy_video(publishedAt=published.isoformat().replace("+00:00", "Z"))
        return check_public_video(video, healthy_channel(), channel_videos=None, now=now)

    def test_forty_eight_hours_is_the_line(self):
        self.assertIs(self.report(NOW - timedelta(hours=47, minutes=59))["too_early"], True)
        at_line = self.report(NOW - timedelta(hours=48))
        self.assertIs(at_line["too_early"], False)
        self.assertNotIn("too_early", by_id(at_line))

    def test_a_publish_time_ahead_of_the_clock_is_age_zero_not_negative(self):
        report = self.report(NOW + timedelta(minutes=5))
        self.assertEqual(report["video"]["age_hours"], 0.0)
        self.assertIs(report["too_early"], True)
        self.assertIn("less than an hour", by_id(report)["too_early"]["title"])

    def test_a_clock_without_a_zone_is_read_as_utc(self):
        report = self.report(NOW - timedelta(hours=5), now=NOW.replace(tzinfo=None))
        self.assertEqual(report["video"]["age_hours"], 5.0)

    def test_a_missing_publish_time_is_unknown_not_early(self):
        video = healthy_video()
        del video["snippet"]["publishedAt"]
        report = check_public_video(video, healthy_channel(), now=NOW)
        self.assertIs(report["too_early"], False)
        self.assertIsNone(report["video"]["age_hours"])
        self.assertIn("age_unknown", by_id(report))

    def test_a_young_video_is_not_ranked_as_if_it_had_had_its_time(self):
        video = healthy_video(publishedAt="2026-12-24T01:00:00Z")
        uploads = [flat_short(f"other{i:06d}", views) for i, views in enumerate([900, 1500, 2600])]
        finding = by_id(check_public_video(video, healthy_channel(), channel_videos=uploads, now=NOW))["views_vs_channel"]
        self.assertIn("says little yet", finding["detail"])


class ComparisonTests(unittest.TestCase):
    def test_fewer_than_three_other_shorts_is_no_baseline(self):
        uploads = [flat_short("other000001", 10), flat_short("other000002", 20), flat_short("healthyvid1", 4200)]
        finding = by_id(check_public_video(healthy_video(), healthy_channel(), channel_videos=uploads, now=NOW))["views_vs_channel"]
        self.assertIn("too few to compare", finding["detail"])
        self.assertNotIn("median", finding["detail"])

    def test_an_empty_upload_list_is_a_known_absence_not_an_unknown(self):
        report = check_public_video(real_video(), real_channel(), channel_videos=[], now=REAL_NOW)
        self.assertIn("0 other recent public Shorts", by_id(report)["views_vs_channel"]["detail"])
        self.assertFalse(any("were not available" in line for line in report["unknowable"]))

    def test_api_resources_work_as_the_upload_list_too(self):
        uploads = [
            {"id": f"raw{i:08d}", "snippet": {}, "statistics": {"viewCount": str(views)}, "contentDetails": {"duration": "PT30S"}}
            for i, views in enumerate([100, 200, 300])
        ]
        finding = by_id(check_public_video(healthy_video(), healthy_channel(), channel_videos=uploads, now=NOW))["views_vs_channel"]
        self.assertIn("ranks 1st of 4", finding["detail"])

    def test_rows_without_views_or_length_are_left_out(self):
        uploads = [flat_short("other000001", 5), {"video_id": "nostats0001", "duration": "PT30S"},
                   {"video_id": "nolength001", "view_count": "9"}, "not a row"]
        finding = by_id(check_public_video(healthy_video(), healthy_channel(), channel_videos=uploads, now=NOW))["views_vs_channel"]
        self.assertIn("1 other recent public Short ", finding["detail"])


class TitleTests(unittest.TestCase):
    def findings(self, title: str) -> dict[str, dict]:
        return by_id(check_public_video(healthy_video(title=title), healthy_channel(), now=NOW))

    def test_angle_brackets_and_overlength_are_problems(self):
        found = self.findings("A <b>bold</b> claim " + "x" * 90)
        self.assertEqual(found["title_angle_brackets"]["severity"], "problem")
        self.assertEqual(found["title_too_long"]["severity"], "problem")

    def test_exactly_one_hundred_characters_is_allowed(self):
        self.assertNotIn("title_too_long", self.findings("x" * 100))

    def test_caps_runs_punctuation_and_emoji_are_improvements_with_the_house_line_stated(self):
        found = self.findings("YOU WONT BELIEVE this octopus!! 🐙🐙🐙")
        self.assertEqual(found["title_all_caps"]["severity"], "improve")
        self.assertIn("this tool's own line", found["title_all_caps"]["detail"])
        self.assertEqual(found["title_repeated_punctuation"]["severity"], "improve")
        self.assertEqual(found["title_emoji"]["severity"], "improve")
        self.assertIn("gives no number", found["title_emoji"]["detail"])

    def test_one_acronym_or_one_emphasis_word_is_not_a_caps_run(self):
        for title in ("Why NASA picked this crater", "This octopus is REALLY clever", "AI vs USA chips 🐙"):
            with self.subTest(title=title):
                found = self.findings(title)
                self.assertNotIn("title_all_caps", found)
                self.assertIn("title_ok", found)

    def test_a_topic_hashtag_in_the_title_is_allowed_and_said_to_be(self):
        found = self.findings("Why octopuses have three hearts #octopus")
        self.assertEqual(found["title_hashtags"]["severity"], "info")
        self.assertIn("breaks no rule", found["title_hashtags"]["detail"])
        self.assertNotIn("title_hashtag_shorts", found)

    def test_a_tamil_title_is_not_called_all_caps(self):
        found = by_id(check_public_video(
            healthy_video(title="தூக்கம் இல்லாத ஒரு இரவு", defaultLanguage="ta", defaultAudioLanguage="ta"),
            healthy_channel(), now=NOW,
        ))
        self.assertIn("title_ok", found)
        self.assertEqual(found["language_ok"]["severity"], "ok")

    def test_a_missing_title_is_a_problem(self):
        self.assertEqual(self.findings("  ")["title_missing"]["severity"], "problem")


class LanguageTests(unittest.TestCase):
    def findings(self, **snippet) -> dict[str, dict]:
        return by_id(check_public_video(healthy_video(**snippet), healthy_channel(), now=NOW))

    def test_regional_codes_of_one_language_agree(self):
        found = self.findings(defaultLanguage="en-GB", defaultAudioLanguage="en-US")
        self.assertIn("language_ok", found)
        self.assertNotIn("language_mismatch", found)

    def test_unset_fields_are_named(self):
        found = self.findings(defaultLanguage=None, defaultAudioLanguage=None)
        self.assertEqual(found["language_fields_unset"]["severity"], "improve")
        self.assertIn("video (spoken) language and title and description language are not set", found["language_fields_unset"]["title"])
        self.assertIn("publishes no figure", found["language_fields_unset"]["detail"])
        self.assertNotIn("language_mismatch", found)

    def test_tamil_audio_under_a_latin_title_with_no_text_language_is_a_note_not_a_mismatch(self):
        # Latin letters under Tamil audio can be Tanglish: the same note the title gets when the
        # title language is set to Tamil, not an "improve" mismatch (REVIEW2).
        found = self.findings(defaultLanguage=None, defaultAudioLanguage="ta")
        self.assertIn("language_fields_unset", found)
        self.assertNotIn("language_mismatch", found)
        self.assertEqual(found["language_script_note"]["severity"], "info")
        self.assertIn("Latin letters", found["language_script_note"]["title"])
        self.assertIn("if the title is Tamil spelled in those letters", found["language_script_note"]["detail"])

    def test_tamil_written_in_latin_letters_is_a_note_not_a_mismatch(self):
        found = self.findings(title="Thookam illatha oru iravu", defaultLanguage="ta", defaultAudioLanguage="ta")
        self.assertEqual(found["language_script_note"]["severity"], "info")
        self.assertNotIn("language_mismatch", found)

    def test_english_audio_under_a_tamil_title_is_the_same_mismatch_the_other_way(self):
        found = self.findings(title="தூக்கம் இல்லாத ஒரு இரவு", defaultLanguage="ta", defaultAudioLanguage="en")
        self.assertIn("Spoken language English, title written in Tamil script", found["language_mismatch"]["title"])
        self.assertNotIn("language_setting_mismatch", found)

    def test_a_language_this_module_has_no_script_for_is_not_guessed_at(self):
        found = self.findings(defaultLanguage="sw", defaultAudioLanguage="sw")
        self.assertIn("language_ok", found)


class DescriptionTests(unittest.TestCase):
    def findings(self, description: str, **kwargs) -> dict[str, dict]:
        video = healthy_video(description=description)
        video["contentDetails"].update(kwargs)
        return by_id(check_public_video(video, healthy_channel(), now=NOW))

    def test_an_empty_description_is_an_improvement_named_for_search_only(self):
        found = self.findings("")
        self.assertEqual(found["description_missing"]["severity"], "improve")
        self.assertIn("not for the Shorts feed", found["description_missing"]["detail"])

    def test_opening_with_hashtags_a_link_or_a_credit_is_flagged(self):
        for description, kind in (
            ("#octopus #sea #shorts\nTwo hearts pump blood through the gills.", "only hashtags"),
            ("https://example.com/octopus\nTwo hearts pump blood through the gills.", "only a link"),
            ("Music: Ocean Drift by Some Artist\nTwo hearts pump blood through the gills.", "a credit or licence line"),
            ("Subscribe for more!\nTwo hearts pump blood through the gills.", "a call to action"),
        ):
            with self.subTest(kind=kind):
                self.assertIn(kind, self.findings(description)["description_first_line"]["title"])

    def test_a_subject_that_sounds_like_a_credit_word_is_still_a_first_line(self):
        for line in ("Copyright explained in thirty seconds for new creators.",
                     "Why this painting entered the public domain is a strange story of one missed form."):
            with self.subTest(line=line):
                facts = description_facts(line)
                self.assertEqual(facts["first_line_kind"], "text")
                self.assertTrue(facts["first_line_specific"])
        for credit in ("Music: Ocean Drift (public domain)", "Footage: NASA, public domain, https://images.nasa.gov",
                       "Copyright 2026 Sea Facts. All rights reserved.", "Disclaimer: clips are used under fair use."):
            with self.subTest(credit=credit):
                self.assertEqual(description_facts(credit)["first_line_kind"], "credit")

    def test_a_description_that_is_nearly_all_credits_is_measured_as_such(self):
        found = self.findings(f"One night without sleep changes more than your mood.\n\n{CREDITS}\n\n#sleep #science")
        self.assertRegex(found["description_credits_share"]["title"], r"About 9\d% of the description")
        self.assertIn("6 links", found["description_links_not_clickable"]["title"])
        self.assertNotIn("description_first_line", found)

    def test_a_short_credit_line_is_not_a_credits_problem(self):
        found = self.findings("Two hearts pump blood through the gills and one sends it round the body.\nMusic: Ocean Drift by Some Artist")
        self.assertNotIn("description_credits_share", found)

    def test_more_than_sixty_hashtags_is_a_problem_and_sixty_is_not(self):
        base = "Two hearts pump blood through the gills.\n"
        sixty = self.findings(base + " ".join(f"#tag{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(60)))
        self.assertNotIn("hashtags_over_limit", sixty)
        self.assertIn("60 hashtags", sixty["hashtags_count"]["title"])
        over = self.findings(base + " ".join(f"#tag{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(61)))
        self.assertEqual(over["hashtags_over_limit"]["severity"], "problem")
        self.assertNotIn("hashtags_count", over)
        self.assertIn("ignores every hashtag", over["hashtags_over_limit"]["detail"])

    def test_a_bare_keyword_list_is_a_problem_but_a_sentence_that_lists_things_is_not(self):
        stuffed = self.findings(
            "Two hearts pump blood through the gills.\noctopus, octopus facts, sea animals, ocean, marine life, biology facts, animal facts"
        )
        # Inferred from the wording, so an improvement with both readings stated, not a rule broken.
        self.assertEqual(stuffed["description_keyword_list"]["severity"], "improve")
        self.assertIn("If that is what it is", stuffed["description_keyword_list"]["detail"])
        self.assertIn("If it is a real list", stuffed["description_keyword_list"]["detail"])
        sentence = self.findings("Sleep, memory, mood, focus, appetite, and immunity all take a hit after one night awake.")
        self.assertNotIn("description_keyword_list", sentence)
        labelled = self.findings("Two hearts pump blood through the gills.\nTags: octopus, sea animals, ocean facts")
        self.assertEqual(labelled["description_keyword_list"]["severity"], "problem")

    def test_keywords_written_one_per_line_are_the_same_list(self):
        found = self.findings("Two hearts pump blood through the gills.\n" + "\n".join(
            ["octopus", "octopus facts", "octopus hearts", "sea animals", "ocean animals", "marine life"]
        ))
        self.assertIn("description_keyword_list", found)

    def test_a_sentence_repeated_three_times_is_a_problem(self):
        found = self.findings("Two hearts pump blood through the gills. " * 3)
        self.assertEqual(found["description_repeated_sentences"]["severity"], "improve")
        self.assertIn("If this is a lyric or a quotation, leave it", found["description_repeated_sentences"]["detail"])
        self.assertNotIn("description_repeated_sentences", self.findings("Two hearts pump blood. Two hearts pump blood."))

    def test_links_matter_only_in_a_short(self):
        description = "Two hearts pump blood through the gills.\nRead more: https://example.com/octopus"
        self.assertIn("description_links_not_clickable", self.findings(description))
        self.assertNotIn("description_links_not_clickable", self.findings(description, duration="PT12M"))


class TagTests(unittest.TestCase):
    def test_youtube_counts_separators_and_quotes_spaced_tags(self):
        for tags, expected in (
            ([], 0),
            (["Foo-Baz"], 7),
            (["Foo Baz"], 9),
            (["a b", "c"], 3 + 2 + 1 + 1),
            (["yt", "shorts"], 2 + 1 + 6),
            (["  padded  ", "", "   "], 6),
            ("one, two words, three", 3 + 1 + 9 + 2 + 1 + 5),
            (["தமிழ்"], 5),
        ):
            with self.subTest(tags=tags):
                self.assertEqual(youtube_tag_length(tags), expected)

    def test_the_five_hundred_limit_is_exact(self):
        at_limit = ["x" * 99] * 5  # 5 * 99 + 4 separators = 499
        self.assertEqual(youtube_tag_length(at_limit), 499)
        self.assertFalse(tag_facts([*["x" * 99] * 4, "y" * 100])["over_limit"])  # exactly 500
        self.assertTrue(tag_facts([*["x" * 99] * 4, "y" * 100, "z"])["over_limit"])
        # 498 characters of letters fit, but not once the spaces are counted as quoted.
        self.assertTrue(tag_facts(["ab cd"] * 72)["over_limit"])

    def findings(self, tags) -> dict[str, dict]:
        return by_id(check_public_video(healthy_video(tags=tags), healthy_channel(), now=NOW))

    def test_over_the_limit_is_a_problem(self):
        found = self.findings([f"keyword number {i}" for i in range(40)])
        self.assertEqual(found["tags_over_limit"]["severity"], "problem")
        self.assertNotIn("tags_summary", found)

    def test_dropped_tags_are_named(self):
        found = self.findings(["octopus", "Octopus", "x", "sea", "yt", "shorts"])
        self.assertEqual(found["tags_dropped"]["severity"], "improve")
        self.assertIn("Octopus", found["tags_dropped"]["detail"])
        self.assertIn("one character long: x", found["tags_dropped"]["detail"])

    def test_no_tags_is_information_not_a_fault(self):
        found = self.findings([])
        self.assertEqual(found["tags_none"]["severity"], "info")
        self.assertNotIn("tags_fixed", found)

    def test_missing_fixed_tags_are_only_the_owners_rule(self):
        found = self.findings(["octopus", "sea", "shorts"])
        self.assertEqual(found["tags_fixed"]["severity"], "info")
        self.assertIn("yt", found["tags_fixed"]["title"])
        self.assertIn("YouTube asks for neither", found["tags_fixed"]["detail"])

    def test_tag_volume_is_never_praised_or_scored(self):
        many = self.findings([f"tag{i}" for i in range(40)] + ["yt", "shorts"])
        few = self.findings(["octopus", "yt", "shorts"])
        self.assertEqual(many["tags_summary"]["severity"], few["tags_summary"]["severity"])
        self.assertIn("No YouTube source says that filling the limit helps", many["tags_summary"]["detail"])


class SettingTests(unittest.TestCase):
    def test_a_long_video_is_not_treated_as_a_short(self):
        video = healthy_video()
        video["contentDetails"]["duration"] = "PT3M1S"
        report = check_public_video(video, healthy_channel(), now=NOW)
        self.assertIs(report["video"]["is_short"], False)
        self.assertEqual(by_id(report)["format_not_short"]["severity"], "info")
        self.assertNotIn("views_are_starts", by_id(report))
        self.assertNotIn("Shown in feed", " ".join(report["unknowable"]))
        self.assertIn("cannot name a reason", report["unknowable"][-1])

    def test_three_minutes_exactly_is_a_short_and_the_shape_is_admitted_unknown(self):
        video = healthy_video()
        video["contentDetails"]["duration"] = "PT3M"
        report = check_public_video(video, healthy_channel(), now=NOW)
        self.assertIs(report["video"]["is_short"], True)
        self.assertIn("cannot confirm it is vertical or square", by_id(report)["format_short"]["detail"])
        self.assertIn("copyright claim", by_id(report)["format_short"]["detail"])
        self.assertTrue(any("vertical or square" in line for line in report["unknowable"]))

    def test_an_unknown_length_is_unknown(self):
        video = healthy_video()
        video["contentDetails"]["duration"] = "P0D"
        report = check_public_video(video, healthy_channel(), now=NOW)
        self.assertIsNone(report["video"]["is_short"])
        self.assertIn("format_unknown", by_id(report))

    def test_made_for_kids_asks_for_a_second_look(self):
        video = healthy_video()
        video["status"]["madeForKids"] = True
        finding = by_id(check_public_video(video, healthy_channel(), now=NOW))["made_for_kids"]
        self.assertEqual(finding["severity"], "improve")
        self.assertIn(finding["source"], GUIDANCE)

    def test_a_disclosed_ai_video_is_told_disclosure_costs_nothing(self):
        video = healthy_video()
        video["status"]["containsSyntheticMedia"] = True
        finding = by_id(check_public_video(video, healthy_channel(), now=NOW))["ai_disclosed"]
        self.assertEqual(finding["severity"], "info")
        self.assertIn("does not limit", finding["detail"])

    def test_an_unknown_category_id_is_shown_not_named(self):
        report = check_public_video(healthy_video(categoryId="999"), healthy_channel(), now=NOW)
        self.assertEqual(report["video"]["category"], "Category 999")


class ChannelTests(unittest.TestCase):
    def test_no_channel_record_is_said_plainly(self):
        report = check_public_video(healthy_video(), None, now=NOW)
        self.assertEqual(report["channel"], dict.fromkeys(CHANNEL_KEYS))
        self.assertIn("channel_unavailable", by_id(report))

    def test_a_hidden_subscriber_count_is_unknown_not_zero(self):
        channel = healthy_channel()
        channel["statistics"] = {"subscriberCount": "0", "hiddenSubscriberCount": True, "videoCount": "210"}
        report = check_public_video(healthy_video(), channel, now=NOW)
        self.assertIsNone(report["channel"]["subscribers"])
        self.assertNotIn("channel_new_or_small", by_id(report))

    def test_few_videos_on_a_channel_with_an_audience_is_not_called_new(self):
        channel = healthy_channel()
        channel["statistics"] = {"subscriberCount": "52000", "videoCount": "3"}
        self.assertNotIn("channel_new_or_small", by_id(check_public_video(healthy_video(), channel, now=NOW)))

    def test_a_full_profile_raises_nothing(self):
        self.assertNotIn("channel_profile_incomplete", by_id(check_public_video(healthy_video(), healthy_channel(), now=NOW)))


class FlatClientShapeTests(unittest.TestCase):
    """The rows YouTubeClient.get_video and get_channel return today."""

    def setUp(self):
        self.video = {
            "video_id": "ySFJOI7G5a0", "channel_id": "UCnew", "channel_title": "New Facts Channel",
            "title": "What an all-nighter does inside your body #shorts",
            "description": "One night without sleep changes more than your mood.\n\n#sleep #shorts",
            "published_at": "2026-12-23T18:00:00Z", "default_language": "en", "duration": "PT48S",
            "view_count": "2", "like_count": "0", "comment_count": "0", "thumbnails": {},
        }
        self.channel = {
            "channel_id": "UCnew", "title": "New Facts Channel", "description": "", "thumbnail_url": None,
            "subscriber_count": "8", "video_count": "1", "view_count": "2", "hidden_subscriber_count": False,
            "uploads_playlist_id": "UUnew",
        }
        self.report = check_public_video(self.video, self.channel, channel_videos=[], now=NOW)
        self.findings = by_id(self.report)

    def test_what_the_row_holds_is_still_checked(self):
        self.assertIs(self.report["too_early"], True)
        self.assertEqual(self.report["video"]["views"], 2)
        self.assertIn("title_hashtag_shorts", self.findings)
        self.assertIn("channel_new_or_small", self.findings)
        self.assertEqual(self.report["channel"]["subscribers"], 8)

    def test_fields_the_row_lacks_are_unknown_and_listed(self):
        video = self.report["video"]
        self.assertIsNone(video["tags"])
        self.assertIsNone(video["category"])
        self.assertIsNone(video["captions"])
        # "default_language" is the text language or else the audio language: it answers neither question.
        self.assertIsNone(video["audio_language"])
        self.assertIsNone(video["text_language"])
        missing = self.findings["not_fetched"]
        self.assertEqual(missing["severity"], "info")
        for name in ("tags", "category", "language", "captions", "made-for-kids"):
            self.assertIn(name, missing["detail"])
        for absent in ("language_mismatch", "language_fields_unset", "tags_none", "tags_fixed", "category", "captions_missing"):
            self.assertNotIn(absent, self.findings)

    def test_an_unknown_country_or_keyword_field_is_not_called_missing(self):
        self.assertIsNone(self.report["channel"]["keywords_present"])
        self.assertIn("no description set", self.findings["channel_profile_incomplete"]["title"])
        self.assertNotIn("country", self.findings["channel_profile_incomplete"]["title"])

    def test_additive_keys_fill_the_gaps(self):
        video = {**self.video, "tags": ["sleep", "yt", "shorts"], "category_id": "27", "default_audio_language": "ta",
                 "default_text_language": "en", "caption": "false", "made_for_kids": False}
        report = check_public_video(video, self.channel, now=NOW)
        self.assertNotIn("not_fetched", by_id(report))
        self.assertEqual(report["video"]["category"], "Education")
        self.assertIn("language_mismatch", by_id(report))


class GarbageInputTests(unittest.TestCase):
    def test_empty_or_wrong_typed_input_gives_a_report_not_an_error(self):
        for video in ({}, {"snippet": None}, {"snippet": {}, "statistics": None, "contentDetails": None}, None):
            with self.subTest(video=video):
                report = check_public_video(video, {"snippet": "oops"}, channel_videos=["x", None], now=NOW)
                self.assertEqual(set(report), REPORT_KEYS)
                self.assertIs(report["too_early"], False)

    def test_wrong_typed_tags_and_uploads_are_unknown_not_invented(self):
        # Found by feeding random shapes: a null in the tag list became the tag "None".
        self.assertEqual(tag_facts([None, 3, "", "  sleep  ", ["nested"]])["count"], 1)
        self.assertEqual(youtube_tag_length(True), 0)
        self.assertEqual(youtube_tag_length({"a": 1}), 0)
        report = check_public_video(healthy_video(tags=[None, "octopus"]), healthy_channel(), channel_videos=7, now=NOW)
        self.assertEqual(report["video"]["tags"], ["octopus"])
        self.assertNotIn("views_vs_channel", by_id(report))
        self.assertTrue(any("were not available" in line for line in report["unknowable"]))

    def test_wrong_typed_numbers_are_unknown(self):
        video = healthy_video()
        video["statistics"] = {"viewCount": "many", "likeCount": None}
        report = check_public_video(video, healthy_channel(), now=NOW)
        self.assertIsNone(report["video"]["views"])
        self.assertNotIn("views_are_starts", by_id(report))


class OrdinaryTextIsNotAccusedTests(unittest.TestCase):
    """Legitimate descriptions an independent review found the first version flagged."""

    def findings(self, description: str, **snippet) -> dict[str, dict]:
        return by_id(check_public_video(healthy_video(description=description, **snippet), healthy_channel(), now=NOW))

    def test_real_lists_are_not_keyword_lists(self):
        opening = "Two hearts pump blood through the gills and one sends it round the body.\n"
        for name, body in (
            ("recipe, one per line", "Ingredients\nPaneer\nButter\nTomatoes\nOnions\nCream\nGaram masala\nSalt"),
            ("recipe, labelled line", "Ingredients: paneer, butter, tomatoes, onions, cream, garam masala, salt"),
            ("recipe, sentence", "You need paneer, butter, tomatoes, onions, cream, garam masala, salt"),
            ("chapters", "Intro 0:00\nPumps 0:30\nFlooding 1:00\nPlants 1:30\nBridges 2:00\nOutro 2:30"),
            ("gear, one per line", "Sony A7 IV\nSigma 24-70\nZoom H5\nRode NTG\nGodox SL60\nManfrotto tripod"),
            ("gear, bars", "Camera: Sony A7 IV | Lens: Sigma 24-70 | Audio: Zoom H5 | Light: Godox | Mic: Rode | Tripod: Manfrotto"),
            ("socials", "Instagram: @sea\nTikTok: @sea\nX: @sea\nThreads: @sea\nFacebook: @sea\nWeb: sea.example"),
            ("cast", "Director\nA. Kumar\nEditor\nB. Devi\nMusic\nC. Raj\nVoice\nD. Mani"),
            ("colours", "Red, green, blue, yellow, pink, and orange."),
            ("hindi sentence", "नींद, याददाश्त, मूड, ध्यान, भूख, और रोग प्रतिरोधक क्षमता सब पर असर पड़ता है।"),
        ):
            with self.subTest(name=name):
                self.assertNotIn("description_keyword_list", self.findings(opening + body))

    def test_a_chorus_is_an_improvement_with_the_lyric_reading_stated_never_a_problem(self):
        found = self.findings("Row row row your boat.\nGently down the stream.\nRow row row your boat.\nMerrily.\nRow row row your boat.")
        self.assertEqual(found["description_repeated_sentences"]["severity"], "improve")
        self.assertNotIn("problem", {finding["severity"] for finding in found.values()})

    def test_ordinary_first_lines_are_not_called_credits(self):
        for line in (
            "Music: why the tritone sounds scary and how composers use it.",
            "Images by the James Webb telescope show a galaxy 13 billion years old.",
            "The pumps are powered by electricity provided by the city grid.",
            "A lesson in courtesy of the old school.",
            "Source: NASA says the subway pumps remove 13 million gallons a day.",
            "He was licensed to fly at 16, the youngest pilot in India.",
            "Copyright 2024 changed everything for AI art: here is what the ruling says.",
            "Why the © symbol exists.",
            "I compared Pexels and Unsplash for a week.",
            "Voice - the one instrument everybody already owns.",
        ):
            with self.subTest(line=line):
                facts = description_facts(line)
                self.assertEqual(facts["first_line_kind"], "text")
                self.assertTrue(facts["first_line_specific"])

    def test_real_credit_lines_are_still_credits(self):
        for line in (
            "Music: Ocean Drift by Some Artist",
            "Music by Kevin MacLeod",
            "Footage courtesy of NASA",
            "Sound effects from Pixabay",
            "Tamil narration voice: AI4Bharat Indic-TTS, MIT License - https://github.com/AI4Bharat/Indic-TTS",
            "English narration voice: Kokoro-82M, Apache License 2.0.",
            "© 2026 Sea Facts",
            "Licensed under CC BY 4.0",
        ):
            with self.subTest(line=line):
                self.assertEqual(description_facts(line)["first_line_kind"], "credit")

    def test_a_credits_heading_ends_at_the_next_blank_line(self):
        description = (
            "What if every human vanished from New York tomorrow morning?\n\nSources\nMTA pump figures, 2019 report\n\n"
            + "The subway takes in water every day, rain or no rain, and the pumps never stop. " * 4 + "\n\n"
            + "Above ground the story is slower: plants first, then the bridges. " * 4
        )
        facts = description_facts(description)
        self.assertLess(facts["credit_share"], 0.1)
        self.assertNotIn("description_credits_share", self.findings(description))

    def test_a_first_line_that_starts_with_a_verb_is_not_a_call_to_action(self):
        for line in ("Watch what happens to New York when the pumps stop.", "Like a river, the subway fills up.",
                     "Share of renewable energy in India hit 40%.", "Follow the water down into the tunnels."):
            with self.subTest(line=line):
                self.assertTrue(description_facts(line)["first_line_specific"])
        for line in ("Subscribe for more!", "Like, share and subscribe", "Follow me for more facts", "Thanks for watching!"):
            with self.subTest(line=line):
                self.assertFalse(description_facts(line)["first_line_specific"])

    def test_acronyms_side_by_side_are_not_shouting(self):
        for title in ("NASA ISS docking explained", "DIY LED lamp", "IPL RCB vs CSK", "Top 10 PS5 RPG games", "CR7 GOAT", "What?!"):
            with self.subTest(title=title):
                found = self.findings("Two hearts pump blood through the gills.", title=title)
                self.assertNotIn("title_all_caps", found)
                self.assertNotIn("title_repeated_punctuation", found)
        for title in ("STOP DOING this to your phone", "NEW YORK CITY flooded", "THIS IS HUGE news"):
            with self.subTest(title=title):
                self.assertIn("title_all_caps", self.findings("Two hearts pump blood.", title=title))

    def test_a_film_hashtag_is_not_the_shorts_hashtag_and_the_character_count_is_right(self):
        found = self.findings("Two hearts pump blood through the gills.", title="Winners #Short film festival")
        self.assertIn("title_hashtags", found)
        self.assertNotIn("title_hashtag_shorts", found)
        whole = self.findings("Two hearts pump blood through the gills.", title="#shorts")
        self.assertIn("7 of the title's 7 characters", whole["title_hashtag_shorts"]["detail"])


class ReviewedEdgeTests(unittest.TestCase):
    def test_a_long_video_is_not_ranked_against_shorts_and_owes_no_fixed_tags(self):
        video = healthy_video(tags=["pump repair"])
        video["contentDetails"]["duration"] = "PT12M"
        uploads = [flat_short(f"other{i:06d}", views) for i, views in enumerate([50, 100, 300, 900])]
        channel = healthy_channel()
        channel["statistics"] = {"subscriberCount": "40", "videoCount": "9"}
        report = check_public_video(video, channel, channel_videos=uploads, now=NOW - timedelta(days=13, hours=20))
        found = by_id(report)
        self.assertNotIn("views_vs_channel", found)
        self.assertNotIn("tags_fixed", found)
        self.assertNotIn("views_are_starts", found)
        # Wording written for Shorts is not used on a long video.
        self.assertNotIn("Short", found["channel_new_or_small"]["detail"].replace("Shorts feed", ""))
        self.assertNotIn("Shown in feed", found["too_early"]["detail"])
        self.assertIn("a video can still be picked up", found["too_early"]["detail"])

    def test_a_video_from_before_the_three_minute_rule_is_not_assumed_to_be_a_short(self):
        video = healthy_video(publishedAt="2023-05-01T00:00:00Z")
        video["contentDetails"]["duration"] = "PT2M"
        report = check_public_video(video, healthy_channel(), now=NOW)
        self.assertIsNone(report["video"]["is_short"])
        self.assertIn("before 15 October 2024", by_id(report)["format_unknown"]["detail"])
        self.assertNotIn("description_links_not_clickable", by_id(report))
        video["contentDetails"]["duration"] = "PT45S"
        self.assertIs(check_public_video(video, healthy_channel(), now=NOW)["video"]["is_short"], True)

    def test_a_title_language_setting_the_script_contradicts_is_named_as_a_wrong_setting(self):
        tamil_title = "தூக்கம் இல்லாத ஒரு இரவு"
        found = by_id(check_public_video(
            healthy_video(title=tamil_title, defaultLanguage="en", defaultAudioLanguage="ta"), healthy_channel(), now=NOW))
        self.assertIn("set to English, but the title is written in Tamil script", found["language_setting_mismatch"]["title"])
        # The audio and the title are both Tamil: there is no mismatch to report, only the setting.
        self.assertNotIn("language_mismatch", found)
        self.assertNotIn("language_ok", found)
        both_english = by_id(check_public_video(
            healthy_video(title=tamil_title, defaultLanguage="en", defaultAudioLanguage="en"), healthy_channel(), now=NOW))
        self.assertIn("language_setting_mismatch", both_english)
        self.assertIn("language_mismatch", both_english)

    def test_marathi_in_devanagari_is_not_called_a_mismatch(self):
        found = by_id(check_public_video(
            healthy_video(title="झोप न घेतल्यास काय होते", defaultLanguage="mr", defaultAudioLanguage="mr"), healthy_channel(), now=NOW))
        self.assertIn("language_ok", found)

    def test_no_speech_old_codes_and_a_title_without_letters(self):
        silent = by_id(check_public_video(healthy_video(defaultAudioLanguage="zxx"), healthy_channel(), now=NOW))
        self.assertNotIn("language_fields_unset", silent)
        self.assertNotIn("language_mismatch", silent)
        hebrew = by_id(check_public_video(
            healthy_video(title="למה לתמנון יש שלושה לבבות", defaultLanguage="he", defaultAudioLanguage="iw"), healthy_channel(), now=NOW))
        self.assertNotIn("language_mismatch", hebrew)
        numbers = by_id(check_public_video(
            healthy_video(title="2025 🔥", defaultLanguage="en", defaultAudioLanguage="ta"), healthy_channel(), now=NOW))
        self.assertIn("without letters", numbers["language_mismatch"]["detail"])
        self.assertNotIn("unknown script", numbers["language_mismatch"]["detail"])

    def test_small_channel_line_is_labelled_and_a_hidden_count_does_not_trigger_it(self):
        def finding(subscribers, videos, hidden=False):
            channel = healthy_channel()
            channel["statistics"] = {"subscriberCount": subscribers, "videoCount": videos, "hiddenSubscriberCount": hidden}
            return by_id(check_public_video(healthy_video(), channel, now=NOW)).get("channel_new_or_small")
        self.assertIsNone(finding("0", "3", hidden=True))
        self.assertIsNone(finding("1000", "4"))
        self.assertIsNone(finding("100", "5"))
        self.assertIn("this tool's own line", finding("900", "4")["detail"])
        self.assertIn("this tool's own line", finding("50", "2000")["detail"])

    def test_only_a_missing_description_gets_the_visitor_sentence(self):
        channel = healthy_channel()
        channel["brandingSettings"] = {"channel": {}}
        finding = by_id(check_public_video(healthy_video(), channel, now=NOW))["channel_profile_incomplete"]
        self.assertEqual(finding["severity"], "info")
        self.assertIn("no keywords set", finding["title"])
        self.assertNotIn("finds nothing", finding["detail"])

    def test_a_scheduled_video_has_no_age_and_ages_round_down(self):
        scheduled = check_public_video(healthy_video(publishedAt="2026-12-25T07:00:00Z"), healthy_channel(), now=NOW)
        self.assertIsNone(scheduled["video"]["age_hours"])
        self.assertIs(scheduled["too_early"], False)
        self.assertIn("age_unknown", by_id(scheduled))
        nearly = check_public_video(
            healthy_video(publishedAt=(NOW - timedelta(hours=47, minutes=59, seconds=59)).isoformat()), healthy_channel(), now=NOW)
        self.assertEqual((nearly["video"]["age_hours"], nearly["too_early"]), (47.9, True))

    def test_parts_of_the_wrong_type_are_unknown_not_a_crash(self):
        video = {"id": "x", "snippet": {"title": "t"}, "statistics": "x", "contentDetails": "x", "status": 3, "topicDetails": "x"}
        channel = {"snippet": {"title": "c"}, "statistics": "x", "brandingSettings": {"channel": "str"}}
        report = check_public_video(video, channel, now=NOW)
        self.assertIsNone(report["video"]["views"])
        self.assertIsNone(report["channel"]["subscribers"])

    def test_every_finding_any_scenario_can_raise_cites_the_sheet(self):
        long_video = healthy_video(tags=["a", "a", "x" * 101], title="YOU WONT BELIEVE <this>!! 🐙🐙🐙 " + "x" * 80,
                                   description="#a\n" + " ".join(f"#t{i}x" for i in range(70)) + "\nTags: a, b, c\n" + "Buy it now today. " * 3)
        long_video["status"].update(madeForKids=True, containsSyntheticMedia=True, privacyStatus="unlisted")
        old = healthy_video(publishedAt="2023-05-01T00:00:00Z", defaultLanguage="ta", defaultAudioLanguage="ta", tags=[])
        old["contentDetails"] = {"duration": "PT2M", "caption": "false"}
        silent = healthy_video(defaultLanguage=None, defaultAudioLanguage=None, title="தூக்கம்", tags=[f"keyword number {i}" for i in range(40)])
        silent["contentDetails"]["duration"] = "P0D"
        del silent["snippet"]["publishedAt"]
        reports = [
            check_public_video(real_video(), real_channel(), channel_videos=[], now=REAL_NOW),
            check_public_video(long_video, None, now=NOW),
            check_public_video(old, healthy_channel(), now=NOW),
            check_public_video(silent, healthy_channel(), now=NOW),
            check_public_video(healthy_video(title="தூக்கம்", defaultLanguage="en"), healthy_channel(), now=NOW),
            check_public_video({"video_id": "abc", "title": "t"}, {"title": "c", "description": ""}, now=NOW),
        ]
        seen = set()
        for report in reports:
            for finding in report["findings"]:
                seen.add(finding["id"])
                self.assertIn(finding["source"], GUIDANCE, finding["id"])
                self.assertIn(finding["severity"], {"problem", "improve", "ok", "info"})
            text = all_text(report)
            for phrase in FORBIDDEN:
                self.assertNotIn(phrase, text)
        for expected in ("age_unknown", "channel_unavailable", "format_unknown", "not_public", "tags_over_limit", "tags_dropped",
                         "hashtags_over_limit", "language_script_note", "language_setting_mismatch", "language_fields_unset",
                         "description_keyword_list", "description_repeated_sentences", "made_for_kids", "ai_disclosed",
                         "title_too_long", "title_angle_brackets", "title_all_caps", "title_emoji", "not_fetched", "tags_none"):
            self.assertIn(expected, seen)


class TextHelperTests(unittest.TestCase):
    def test_hashtags_keep_tamil_words_whole_and_skip_fragments_and_numbers(self):
        text = "Sleep #தூக்கம் facts (#sleep), see https://example.com/page#section and #1 tip. C# is a language. #மனநலம்!"
        self.assertEqual(extract_hashtags(text), ["#தூக்கம்", "#sleep", "#மனநலம்"])
        self.assertEqual(extract_hashtags("*#bold* —#dash •#bullet #x… #y” #a@b #c&d"), ["#bold", "#dash", "#bullet", "#x", "#y", "#a", "#c"])

    def test_urls_are_found_with_or_without_a_scheme(self):
        self.assertEqual(find_urls("See https://a.example/x. Or www.b.example, (http://c.example/y)"),
                         ["https://a.example/x", "www.b.example", "http://c.example/y"])
        self.assertEqual(find_urls("No link here: example dot com"), [])
        self.assertEqual(find_urls("Guide at mysite.com/guide, bit.ly/xyz and wa.me/123. Mail me@gmail.com"),
                         ["mysite.com/guide", "bit.ly/xyz", "wa.me/123"])
        # A missing space after a full stop is not a link.
        self.assertEqual(find_urls("It changes your body.In the morning you crash.So sleep. Version 1.2/3 and and/or."), [])

    def test_scripts_are_told_apart_and_links_do_not_count(self):
        self.assertEqual(dominant_script("What an all-nighter does"), "latin")
        self.assertEqual(dominant_script("தூக்கம் இல்லாத இரவு"), "tamil")
        self.assertEqual(dominant_script("नींद के बिना एक रात"), "devanagari")
        self.assertEqual(dominant_script("தூக்கம் https://example.com/a-very-long-latin-path #latinhashtag"), "tamil")
        self.assertIsNone(dominant_script("123 !!! 🐙"))

    def test_emoji_are_counted_as_a_reader_sees_them(self):
        self.assertEqual(count_emoji("no emoji here"), 0)
        self.assertEqual(count_emoji("🐙🐙"), 2)
        self.assertEqual(count_emoji("👨‍👩‍👧 family"), 1)
        self.assertEqual(count_emoji("🇮🇳 India"), 1)
        self.assertEqual(count_emoji("👍🏽 ok ❤️"), 2)
        self.assertEqual(count_emoji("wait for it 1️⃣2️⃣3️⃣ ▶️ ⏰"), 5)
        self.assertEqual(count_emoji("Top 10 facts, 100% true"), 0)

    def test_caps_runs_ignore_hashtags_and_single_letters(self):
        self.assertEqual(longest_caps_run("I AM NOT shouting #SHORTS"), ["AM", "NOT"])
        self.assertEqual(longest_caps_run("Top 10 PS5 RPG games"), ["RPG"])
        self.assertEqual(longest_caps_run("A B C"), [])
