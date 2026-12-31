import copy
import itertools
import re

import pytest

from tests.test_channel_description import HEAVY, LONGEST_SCRIPT, timed
from win_engine.analysis import channel_titles
from win_engine.analysis.channel_titles import style_titles

BY_WORD = {"otter": "🦦", "octopus": "🐙", "frog": "🐸", "penguin": "🐧", "tea": "☕", "midnight": "🎆"}
LOST = {"title": {
    "max_chars": 50, "style": "tease", "case": "sentence", "avoid_whole_quote": True,
    "digits": False, "question_mark": False, "emoji": {"default": "💔", "by_word": {}},
}}
THERLA = {"title": {
    "max_chars": 60, "style": "question", "case": "title", "avoid_whole_quote": False,
    "digits": True, "question_mark": True, "emoji": {"default": "", "by_word": BY_WORD},
}}
QUOTE = "Peace is not when they stop calling. It's when your heart stops running."


HEAL = "❤️‍🩹"
OWN = {"title": {**LOST["title"], "own_words": True, "question_mark": True,
                 "emoji": {"default": "💔", "by_word": {"peace": HEAL, "midnight": "🎆"}}}}


def shape(title, **rules):
    return style_titles([title], profile={"title": rules})["title"]


# --- the two channels ---

def test_story_channel_puts_the_teasing_question_first_and_the_quote_last():
    result = style_titles(
        [QUOTE, "The night an old name stopped hurting", "Does an old name still make your heart race?"],
        profile=LOST, exact_quote=QUOTE)
    assert result["title"] == "Does an old name still make your heart race? 💔"
    assert result["titles"][1] == "The night an old name stopped hurting 💔"
    assert result["titles"][-1] == QUOTE.rstrip(".") + " 💔"
    assert result["moved_down"] == [
        {"title": result["titles"][-1], "reason": "gives the closing line away"}]
    assert result["notes"] == []


def test_science_channel_shapes_a_flat_title_into_its_house_style():
    result = style_titles(
        ["Why a sea otter mother wraps her baby in kelp",
         "How does a sea otter mom keep her baby from floating away"], profile=THERLA)
    assert result["titles"] == [
        "How Does a Sea Otter Mom Keep Her Baby From Floating Away? 🦦",
        "Why a Sea Otter Mother Wraps Her Baby in Kelp 🦦"]


def test_the_best_performing_title_is_already_right_and_stays_unchanged():
    best = "How Does a Penguin Dad Keep His Egg Alive at -40°? 🐧"
    assert style_titles([best], profile=THERLA)["title"] == best
    plain = "how does a penguin dad keep his egg alive at -40°"
    assert style_titles([plain], profile=THERLA)["title"] == best


def test_shaping_twice_gives_the_same_result():
    first = style_titles(["how six months of ice changes a frog.", QUOTE], profile=THERLA)
    assert style_titles(first["titles"], profile=THERLA)["titles"] == first["titles"]


# --- spoilers ---

@pytest.mark.parametrize("title, spoils", [
    ("PEACE is not when they stop calling, it’s when your heart stops running! 💔", True),
    ("alpha bravo charlie delta echoes foxtrot golfing", True),        # 7 of 10
    ("alpha bravo charlie delta echoes foxtrot", False),               # 6 of 10
    ("When your heart stops running", False),
])
def test_spoiler_is_the_whole_quote_or_seventy_percent_of_its_words(title, spoils):
    ten = "Alpha bravo charlie delta echoes foxtrot golfing hotel india juliet."
    quote = ten if title.startswith("alpha") else QUOTE
    result = style_titles([title, "A quiet room"], profile=LOST, exact_quote=quote)
    assert bool(result["moved_down"]) is spoils
    assert (result["titles"][0] == "A quiet room 💔") is spoils


def test_a_quote_of_four_words_or_fewer_is_never_a_spoiler():
    result = style_titles(["Some doors stay closed"], profile=LOST, exact_quote="Some doors stay closed.")
    assert result["moved_down"] == []


def test_spoiler_rule_is_off_without_the_flag_or_the_quote():
    assert style_titles([QUOTE], profile={"title": {}}, exact_quote=QUOTE)["moved_down"] == []
    assert style_titles([QUOTE], profile=LOST)["moved_down"] == []


def test_notes_when_every_title_spoils_or_only_spoilers_fit():
    only = style_titles([QUOTE], profile=LOST, exact_quote=QUOTE)
    assert only["title"].startswith("Peace") and "Every title" in only["notes"][0]
    quote = "Love never leaves without reason"
    long_title = "The long and winding story of a man who waited by the station"
    result = style_titles([quote, long_title], profile=LOST, exact_quote=quote)
    assert result["title"].startswith("The long")
    assert "only titles within 50 characters" in result["notes"][0]
    assert [row["reason"] for row in result["moved_down"]] == ["gives the closing line away"]


# --- letter case ---

@pytest.mark.parametrize("title, expected", [
    ("how a sea otter mother keeps her baby from drifting away",
     "How a Sea Otter Mother Keeps Her Baby From Drifting Away"),
    ("the frog that is frozen for the winter", "The Frog That is Frozen for the Winter"),
    ("why NASA and iPhone users love DNA", "Why NASA and iPhone Users Love DNA"),
    ("What Is A Black Hole Made Of", "What is a Black Hole Made of"),
    ("what does vitamin A do", "What Does Vitamin A Do"),
    ("What Does Vitamin A Do", "What Does Vitamin A Do"),
    ("a deep-sea mother-in-law: the story", "A Deep-Sea Mother-in-Law: The Story"),
    ("it's 3 a.m. and he doesn't sleep", "It's 3 a.m. and He Doesn't Sleep"),
    ("ஏன் ஆக்டோபஸ் நிறம் மாறுகிறது", "ஏன் ஆக்டோபஸ் நிறம் மாறுகிறது"),
])
def test_title_case(title, expected):
    assert shape(title, case="title") == expected


def test_sentence_case_leaves_the_words_as_written():
    assert shape("The name I Never said", case="sentence") == "The name I Never said"


def test_a_how_statement_gets_no_question_mark_and_from_has_a_capital():
    result = style_titles(["How a sea otter mother keeps her baby from drifting away"], profile=THERLA)
    assert result["title"] == "How a Sea Otter Mother Keeps Her Baby From Drifting Away 🦦"


# --- question mark, full stop, #shorts ---

@pytest.mark.parametrize("title, expected", [
    ("Does an old name still make your heart race?", "Does an old name still make your heart race?"),
    ("Have you ever deleted a number.", "Have you ever deleted a number?"),
    ("Was it love", "Was it love?"),
    ("How long can a frog stay frozen", "How long can a frog stay frozen?"),
    ("How far is too far", "How far is too far?"),
    ("Who am I without you", "Who am I without you?"),
    ("Why don’t penguins freeze", "Why don’t penguins freeze?"),
    ("When their name pops up and you just finish your tea",
     "When their name pops up and you just finish your tea"),
    ("When a text from the past no longer makes your hands shake",
     "When a text from the past no longer makes your hands shake"),
    ("Why otters hold hands.", "Why otters hold hands"),
    ("What if humans vanished", "What if humans vanished"),
    ("What if humans vanished?", "What if humans vanished?"),
    ("How long a frog stays frozen", "How long a frog stays frozen"),
    ("How", "How"),
    ("How long", "How long"),
    ("Why do otters hold hands??", "Why do otters hold hands?"),
    ("Can a frog freeze 🐸", "Can a frog freeze? 🐸"),
    ("However cold it gets", "However cold it gets"),
    ("Can't sleep tonight", "Can't sleep tonight"),
    ("Do this before midnight", "Do this before midnight"),
    ("Why do otters hold hands? They drift.", "Why do otters hold hands? They drift"),
    ("Why did Dr. Smith freeze a frog", "Why did Dr. Smith freeze a frog?"),
    ("Otters hold hands.", "Otters hold hands"),
])
def test_question_mark(title, expected):
    assert shape(title, question_mark=True) == expected


@pytest.mark.parametrize("title, expected", [
    ("  An  old   name.  ", "An old name"),
    ("An old name #Shorts", "An old name"),
    ("An old name. 💔 #shorts", "An old name 💔"),
    ("An old name #shorts 💔", "An old name 💔"),
    ("And then he called...", "And then he called..."),
    ("He woke at 3 a.m.", "He woke at 3 a.m."),
    ("Why #shorts work", "Why #shorts work"),
])
def test_cleaning_needs_no_rules(title, expected):
    assert style_titles([title], profile={})["title"] == expected


# --- digits ---

@pytest.mark.parametrize("title, expected", [
    ("Asleep for six months", "Asleep for 6 months"),
    ("two hundred eggs", "200 eggs"),
    ("two hundred and fifty eggs", "250 eggs"),
    ("alive at minus forty", "alive at -40"),
    ("alive at minus forty degrees", "alive at -40 degrees"),
    ("twenty-four hours in ice", "24 hours in ice"),
    ("two thousand frogs", "2,000 frogs"),
    ("two million years old", "2 million years old"),
    ("three hearts and nine brains", "3 hearts and 9 brains"),
])
def test_digits_in_safe_cases(title, expected):
    assert shape(title, digits=True) == expected


@pytest.mark.parametrize("title", [
    "four and a half hours", "The one who left", "No one came", "two or three days",
    "one in six people", "the two of us", "two thirds of the sea", "a six-month sleep",
    "nineteen eighty", "no two days are alike", "Life minus forty years", "hundreds of eggs",
    "two hundred-year-old whales", "one, two, three",
])
def test_digits_leaves_unsure_cases_alone(title):
    assert shape(title, digits=True) == title


def test_digits_follow_the_case_rule_and_can_be_off():
    assert shape("asleep for six months", digits=True, case="title") == "Asleep for 6 Months"
    assert shape("asleep for six months") == "asleep for six months"


# --- emoji ---

def test_emoji_choice_title_first_then_screen_text_then_script_then_default():
    emoji = {"default": "💔", "by_word": BY_WORD}

    def pick(title, **texts):
        return style_titles([title], profile={"title": {"emoji": emoji}}, **texts)["title"]

    assert pick("The penguin dad", script="An otter and tea") == "The penguin dad 🐧"
    assert pick("The cold night", on_screen_text="FROG", script="otter") == "The cold night 🐸"
    assert pick("The cold night", script="Near Midnight, he left.") == "The cold night 🎆"
    assert pick("Otters hold hands") == "Otters hold hands 🦦"
    assert pick("Steam on the team bus") == "Steam on the team bus 💔"


@pytest.mark.parametrize("title", ["Penguin dad 🐧", "Penguin ❤️ dad", "Penguin dad 👨‍👩‍👧", "Penguin dad 🇮🇳"])
def test_no_second_emoji(title):
    assert shape(title, emoji={"default": "💔", "by_word": BY_WORD}) == title


@pytest.mark.parametrize("emoji", [None, {}, {"default": ""}, {"by_word": BY_WORD}])
def test_no_emoji_when_none_is_given(emoji):
    assert shape("The cold night", emoji=emoji) == "The cold night"


# --- ranking and length ---

def test_length_counts_the_emoji_and_the_limit_itself_fits():
    rules = {"max_chars": 12, "emoji": {"default": "💔"}}
    result = style_titles(["abcde fghijklm", "abcde fghi"], profile={"title": rules})
    assert result["titles"] == ["abcde fghi 💔", "abcde fghijklm 💔"]
    assert result["moved_down"] == [
        {"title": "abcde fghijklm 💔", "reason": "longer than 12 characters"}]
    assert result["notes"] == ["1 title is longer than this channel's 12 characters and was moved down."]


def test_long_titles_go_below_every_fitting_title_and_above_spoilers():
    profile = {"title": {**LOST["title"], "emoji": {"default": "❤️‍🩹"}}}
    long_one = "The quiet moment you finally stop running from an old message"
    long_two = "Would you still answer if that old name lit up your phone tonight?"
    result = style_titles([QUOTE, long_one, "A quiet room", long_two, "An empty chair"],
                          profile=profile, exact_quote=QUOTE)
    assert result["titles"] == [f"{t} ❤️‍🩹" for t in (
        "A quiet room", "An empty chair", long_one, long_two, QUOTE.rstrip("."))]
    assert [(row["title"], row["reason"]) for row in result["moved_down"]] == [
        (result["titles"][2], "longer than 50 characters"),
        (result["titles"][3], "longer than 50 characters"),
        (result["titles"][4], "gives the closing line away")]
    assert result["notes"] == ["2 titles are longer than this channel's 50 characters and were moved down."]


def test_length_beats_style_and_input_order_breaks_ties():
    titles = ["Do you still wait for a call that will never come again tonight?",
              "A quiet room", "He waits for you", "Is it over?", "An empty chair"]
    result = style_titles(titles, profile={"title": {"max_chars": 50, "style": "tease"}})
    assert result["titles"] == [
        "He waits for you", "Is it over?", "A quiet room", "An empty chair", titles[0]]


def test_only_real_questions_and_question_marks_lead_the_ranking():
    titles = ["How otters sleep", "When the ice melts", "What if ice sank? 🧊", "Why do otters float"]
    for style in ("question", "tease"):
        result = style_titles(titles, profile={"title": {"style": style}})
        assert result["titles"] == [titles[2], titles[3], titles[0], titles[1]]
    speaks = style_titles(["How otters sleep", "When you let go"], profile={"title": {"style": "tease"}})
    assert speaks["title"] == "When you let go"


def test_note_when_no_title_fits():
    result = style_titles(["A long statement", "Is this long?"],
                          profile={"title": {"max_chars": 5, "style": "question"}})
    assert result["titles"] == ["Is this long?", "A long statement"]
    assert result["title"] == "Is this long?" and result["moved_down"] == []
    assert result["notes"] == ["No title fits this channel's 5 characters; shorten the first one by hand."]


# --- input edges ---

def test_duplicates_keep_the_first():
    result = style_titles(["An old name", "AN OLD NAME! 💔", "An old, name #shorts", "Six months", "6 months"],
                          profile={"title": {"digits": True}})
    assert result["titles"] == ["An old name", "6 months"]


@pytest.mark.parametrize("profile", [{}, {"title": {}}, {"title": None}, None])
def test_missing_profile_keys_keep_order_and_words(profile):
    titles = ["He waited six months", "Why he left", "Is it over?"]
    assert style_titles(titles, profile=profile, exact_quote=QUOTE)["titles"] == titles


@pytest.mark.parametrize("titles", [[], None, ["", "   ", ".", "#shorts"]])
def test_empty_input(titles):
    result = style_titles(titles, profile=THERLA)
    assert result["notes"] and {**result, "notes": []} == {
        "title": "", "titles": [], "origins": [], "moved_down": [], "notes": []}


# --- the creator's ideas and the film's own words ---

def test_the_films_first_line_leads_with_the_emoji_of_the_script():
    result = style_titles(
        ["Does an old name still hurt?"], profile=OWN, on_screen_text="THAT NAME. AGAIN.",
        script="Your name came up on my phone today. A year ago... I had no peace.")
    assert result["titles"] == [
        f"Your name came up on my phone today {HEAL}", f"Does an old name still hurt? {HEAL}",
        f"That name. Again. {HEAL}"]
    assert result["origins"] == ["the film's first line", "the tool", "the words on screen"]


def test_a_short_first_sentence_is_joined_and_the_emoji_is_dropped_when_it_does_not_fit():
    script = "We didn't fight. We just stopped talking one day. One of us moved."
    words = "We didn't fight. We just stopped talking one day"      # 48 characters
    assert style_titles([], profile=OWN, script=script)["title"] == words + " 💔"   # exactly 50
    healed = style_titles([], profile=OWN, script=script, context="peace")
    assert (healed["title"], healed["moved_down"], healed["notes"]) == (words, [], [])
    under = {"title": {**OWN["title"], "max_chars": 49}}
    assert style_titles([], profile=under, script=script)["title"] == words


@pytest.mark.parametrize("script, expected", [
    ("Who did you think of at midnight? Be honest.", "Who did you think of at midnight?"),
    ("Stop! You already know who it is.", "Stop! You already know who it is"),
    ("[soft piano] Nobody\ntold me it would end. Then it did.", "Nobody told me it would end"),
    ("He left\n\nI stayed by the door.", "He left. I stayed by the door"),
    ("No. I never called him back.", "No. I never called him back"),
    ("He left.", "He left"),
])
def test_first_line_sentences(script, expected):
    result = style_titles([], profile={"title": {"own_words": True}}, script=script)
    assert (result["title"], result["origins"]) == (expected, ["the film's first line"])


@pytest.mark.parametrize("shown, expected", [
    ("THAT NAME. AGAIN.", "That name. Again."),
    ("I'M STILL\nWAITING, RAVI", "I'm still waiting, Ravi"),
    ("That Name Again", "That name again"),
    ("Ravi never called", "Ravi never called"),
    ("NO. NOT AGAIN", "No. Not again"),
])
def test_on_screen_words_become_a_sentence(shown, expected):
    result = style_titles([], profile={"title": {"own_words": True}}, on_screen_text=shown,
                          script="It was only a message from Ravi that came too late.")
    assert result["titles"][-1] == expected and result["origins"][-1] == "the words on screen"


def test_own_words_are_off_by_default_and_repeats_are_left_out():
    texts = {"script": "He never came back home again. I did.", "on_screen_text": "HE WAITED!"}
    assert style_titles(["He waited"], profile=LOST, **texts)["origins"] == ["the tool"]
    result = style_titles(["He waited", "He never came back home again 💔"], profile=OWN, **texts)
    assert result["titles"] == ["He never came back home again 💔", "He waited 💔"]
    assert result["origins"] == ["the film's first line", "the tool"]


def test_own_ideas_come_first_in_their_order_and_keep_their_wording():
    profile = {"title": {**THERLA["title"], "own_words": True}}
    ideas = ["why do otters hold six hands", "Two Of Us, Again. 🌊", "why do otters hold six hands!"]
    result = style_titles(["Do otters sleep?", "WHY DO OTTERS HOLD SIX HANDS"], profile=profile,
                          own_ideas=ideas, script="Otters sleep while they float.")
    assert result["titles"] == ["why do otters hold six hands 🦦", "Two Of Us, Again. 🌊",
                                "Otters Sleep While They Float 🦦", "Do Otters Sleep? 🦦"]
    assert result["origins"][:3] == ["your idea", "your idea", "the film's first line"]


def test_own_ideas_still_pass_the_length_and_spoiler_checks():
    long_idea = "I kept every message you ever sent me and never read them again"
    result = style_titles(["A quiet room"], profile=LOST, exact_quote=QUOTE, own_ideas=[QUOTE, long_idea])
    assert result["titles"] == ["A quiet room 💔", long_idea + " 💔", QUOTE + " 💔"]
    assert result["origins"] == ["the tool", "your idea", "your idea"]
    assert [row["reason"] for row in result["moved_down"]] == [
        "longer than 50 characters", "gives the closing line away"]


def test_context_chooses_the_emoji_only_after_the_script():
    def pick(**texts):
        return style_titles(["A quiet room"], profile=LOST | {"title": {**OWN["title"], "own_words": False}},
                            **texts)["title"]

    assert pick(context="peace") == f"A quiet room {HEAL}"
    assert pick(script="At midnight he left.", context="peace") == "A quiet room 🎆"


def test_inputs_are_not_changed_and_result_is_repeatable():
    titles, profile = [QUOTE, "Is it over?"], copy.deepcopy(LOST)
    first = style_titles(titles, profile=profile, exact_quote=QUOTE)
    assert first == style_titles(titles, profile=profile, exact_quote=QUOTE)
    assert titles == [QUOTE, "Is it over?"] and profile == LOST


# --- time: the script's first line can be 12,000 characters of anything, and it is shaped like a title ---

TITLE_HEAVY = {
    **HEAVY,
    "a word, then a short one": "a" * (LONGEST_SCRIPT - 5) + " b. c",
    "marks, then a letter": "How does it work" + "!?" * 5000 + "a",
    "marks around number words": "two " + ("!" * 2900 + "a! two ") * 4,
    "emoji, then a letter": "😀" * 6000 + "a",
    "emoji and shorts": "Dad" + " 🐧 #shorts" * 1000,
    "open brackets": "[" * LONGEST_SCRIPT,
    "brackets": "[]" * 6000,
    "questions": "Is it? " * 1700,
    "question marks and quotes": "?'" * 6000,
    "number words": "twenty one people " * 660,
    "dotted letters": "a." * 6000 + "!",
}


@pytest.mark.parametrize("text", TITLE_HEAVY.values(), ids=TITLE_HEAVY.keys())
@pytest.mark.parametrize("profile", [OWN, THERLA], ids=["story", "science"])
def test_a_long_text_of_anything_is_shaped_in_time(text, profile):
    as_script = timed(style_titles, ["An old name"], profile=profile, script=text)
    everywhere = timed(
        style_titles, [text, text[:100], text[-100:]], profile=profile, exact_quote=text, on_screen_text=text,
        script=text, own_ideas=[text[:600], text[-600:]], context=text,
    )
    for result in (as_script, everywhere):
        assert result["title"] == (result["titles"] or [""])[0]  # no title at all when the text has no words
        assert len(result["origins"]) == len(result["titles"])


@pytest.mark.parametrize("name", [
    "_ends_sentence", "_split_token", "_split_tail", "_is_real_question", "_add_question_mark", "_first_line",
    "_sentences", "_strip_full_stop", "_use_digits", "_title_case", "_words",
])
@pytest.mark.parametrize("text", TITLE_HEAVY.values(), ids=TITLE_HEAVY.keys())
def test_each_reader_of_a_long_title_is_fast(name, text):
    if name in ("_ends_sentence", "_split_token"):
        text = "".join(text.split())  # these read one word
    elif name not in ("_first_line", "_sentences", "_words"):
        text = " ".join(text.split()) or "a"  # a title arrives with single spaces
    timed(getattr(channel_titles, name), text, limit=1.0)


# --- the faster readers answer as the patterns they replaced did ---

@pytest.mark.parametrize("token, expected", [
    ("calling.", True), ("calling", False), ("Dr.", False), ("a.", False), ('running."', True), ("why?", True),
    ("Wait...", False), ("what?!", True), ("it's.'", True), ("note:", True), ("5.", False), ("U.S.", False),
    ("(yes.)", True), ("’tis.”", True), ("…", False), ("prof.", False), ("proof.", True),
    ("a" * LONGEST_SCRIPT + ".", True), ("a" * LONGEST_SCRIPT, False),
])
def test_a_word_ends_a_sentence_as_before(token, expected):
    assert channel_titles._ends_sentence(token) is expected


@pytest.mark.parametrize("token, expected", [
    ('"Hello,"', ('"', "Hello", ',"')), ("(two)", ("(", "two", ")")), ("o'clock.", ("", "o'clock", ".")),
    ("'tis", ("'", "tis", "")), ("-40°?", ("", "-40", "°?")), ("!!!", ("", "", "!!!")), ("", ("", "", "")),
    ("“ten”…", ("“", "ten", "”…")), ("[a]", ("[", "a", "]")), ("don't", ("", "don't", "")),
])
def test_a_word_is_split_from_its_marks_as_before(token, expected):
    assert channel_titles._split_token(token) == expected


@pytest.mark.parametrize("title, expected", [
    ("Penguin dad 🐧", ("Penguin dad", "🐧")), ("Penguin dad 🐧 #shorts", ("Penguin dad", "🐧")),
    ("Penguin ❤️ dad", ("Penguin ❤️ dad", "")), ("Tea first ☕ 🎆  ", ("Tea first", "☕ 🎆")), ("Top 1️⃣", ("Top", "1️⃣")),
    ("Plain title", ("Plain title", "")), ("#shorts", ("", "")), ("Dad 👨‍👩‍👧 #Shorts 🇮🇳", ("Dad", "👨‍👩‍👧 🇮🇳")),
    ("🐧", ("", "🐧")), ("Call 2 ☎️ now", ("Call 2 ☎️ now", "")),
])
def test_the_closing_emoji_is_split_off_as_before(title, expected):
    assert channel_titles._split_tail(title) == expected


@pytest.mark.parametrize("text, expected", [
    ("How does it work", True), ("How a mother keeps warm", False), ("Does it work", True),
    ("Do this before midnight", False), ("Why don't they call", True), ("How long is a day?", True),
    ("“Why” is hard", True), ("What if it rains", False), ("...is it?", True), ("Is", True),
])
def test_a_real_question_is_told_as_before(text, expected):
    assert channel_titles._is_real_question(text) is expected


@pytest.mark.parametrize("text, expected", [
    ("How does it work", "How does it work?"), ("How does it work.", "How does it work?"),
    ("How does it work?!", "How does it work?"), ('She asked "does it work?"', 'She asked "does it work?"'),
    ("Does it work in the U.S.", "Does it work in the U.S.?"), ("A statement. Does it work...", "A statement. Does it work?"),
    ("It works", "It works"),
])
def test_the_question_mark_is_added_as_before(text, expected):
    assert channel_titles._add_question_mark(text) == expected


@pytest.mark.parametrize("script, expected", [
    ("[music] Your phone lights up. Then it stops.", "Your phone lights up"),
    ("Wait. Your phone lights up with an old name.", "Wait. Your phone lights up with an old name"),
    ("[a [b] c] Hello there, old friend of mine.", "c] Hello there, old friend of mine"),
    ("No brackets ] here [ at all, friend.", "No brackets ] here [ at all, friend"),
    ("One\n\nTwo lines here for you", "One. Two lines here for you"), ("[only", "[only"), ("", ""),
])
def test_stage_directions_leave_the_first_line_as_before(script, expected):
    assert channel_titles._first_line(script) == expected


def _ends_sentence_as_before(token):
    match = re.search(r"([\w']*)([.?!:]+)[\"'\u201d\u2019)]*$", token)
    if not match:
        return False
    word, marks = match.group(1).lower(), match.group(2)
    if marks == ".":
        return len(word) > 1 and word not in channel_titles._ABBREVIATIONS
    return not marks.startswith("..")


def _split_token_as_before(token):
    return re.match(r"^([\"'\u201c\u2018(\[]*)(.*?)([^\w]*)$", token).groups()


_EMOJI_TAIL_AS_BEFORE = re.compile(rf"(?:\s*{channel_titles._EMOJI_ONE})+\s*$")


def _split_tail_as_before(title):
    tail = ""
    while True:
        shorter = re.sub(r"(?:^|\s+)#shorts\s*$", "", title, flags=re.IGNORECASE)
        match = _EMOJI_TAIL_AS_BEFORE.search(shorter)
        if match:
            tail = f"{match.group().strip()} {tail}".strip()
            shorter = shorter[:match.start()]
        shorter = shorter.rstrip()
        if shorter == title:
            return title, tail
        title = shorter


def test_every_short_text_is_read_as_the_old_patterns_read_it():
    word_signs = ["a", "D", "r", ".", "?", "'", '"', ")", "(", "1", "…"]
    for length in range(6):
        for signs in itertools.product(word_signs, repeat=length):
            token = "".join(signs)
            assert channel_titles._ends_sentence(token) == _ends_sentence_as_before(token), repr(token)
            assert channel_titles._split_token(token) == _split_token_as_before(token), repr(token)
            assert token[:len(token) - channel_titles._ending(token, channel_titles._NOT_WORD_OR_APOSTROPHE)] == \
                re.sub(r"[^\w']+$", "", token), repr(token)
            assert token[:len(token) - channel_titles._ending(token, channel_titles._STOPS_AND_SPACES)] == \
                re.sub(r"[\s.?!\u2026]+$", "", token), repr(token)
    tail_signs = ["a", " ", "1", "#", "🐧", "\u2764", "\ufe0f", "\u20e3", "\u200d", "#shorts", " #Shorts"]
    for length in range(6):
        for signs in itertools.product(tail_signs, repeat=length):
            title = "".join(signs)
            assert channel_titles._split_tail(title) == _split_tail_as_before(title), repr(title)
    bracket_signs = ["[", "]", "a", " ", "."]
    for length in range(7):
        for signs in itertools.product(bracket_signs, repeat=length):
            script = "".join(signs)
            directions = script.rfind("]") + 1
            assert re.sub(r"\[[^\]]*\]", " ", script[:directions]) + script[directions:] == \
                re.sub(r"\[[^\]]*\]", " ", script), repr(script)


# --- the emoji is read from the title alone when the channel says so (31 December 2026) ---

FILM = ("I stopped texting first. For a week nobody wrote. At midnight I made tea and looked at the phone. "
        "Then my mother called, and so did an old friend.")


def test_with_read_title_a_word_of_the_script_never_chooses_the_emoji():
    emoji = {"default": "💔", "read": "title", "by_word": BY_WORD}

    def pick(title, **texts):
        return style_titles([title], profile={"title": {"emoji": emoji}}, **texts)["title"]

    assert pick("I stopped texting first", script=FILM) == "I stopped texting first 💔"
    assert pick("I stopped texting first", on_screen_text="tea at midnight", context="midnight") == "I stopped texting first 💔"
    assert pick("The tea went cold", script=FILM) == "The tea went cold ☕"
    # Without "read", every text is still read, the title first.
    emoji_everywhere = {"default": "💔", "by_word": BY_WORD}
    assert style_titles(["I stopped texting first"], profile={"title": {"emoji": emoji_everywhere}},
                        script=FILM)["title"] == "I stopped texting first ☕"  # the script's "tea"


def test_kind_of_lost_titles_get_no_fireworks_from_a_midnight_in_the_script():
    from win_engine.analysis.channel_profiles import KIND_OF_LOST, THERLA_BRO

    result = style_titles(["Who texts first when you stop?", "The week nobody wrote", "Midnight, and still no message"],
                          profile=KIND_OF_LOST, script=FILM, context="a film about silence, set around midnight")
    assert result["titles"] and all("🎆" not in title and "☕" not in title for title in result["titles"])
    assert all(title.endswith("💔") for title in result["titles"])
    # A title that names the New Year itself still gets them.
    assert style_titles(["A new year without your name"], profile={"title": KIND_OF_LOST["title"] | {"own_words": False}},
                        script=FILM)["title"].endswith("🎆")
    # The fact channel still reads the script: its emoji is the animal the video is about.
    assert style_titles(["How does a dad keep his egg warm?"], profile=THERLA_BRO,
                        script="The emperor penguin stands for two months.")["title"].endswith("🐧")


# --- what the creator asked to keep back ---

def test_a_title_that_names_what_was_kept_back_is_moved_down_with_its_own_reason():
    titles = ["Meera took twenty-two days to notice", "Who writes to you first?", "The month my phone stayed dark"]
    result = style_titles(titles, profile=LOST, keep_back=["Meera", "mother"])
    assert result["titles"][-1].startswith("Meera took twenty-two days")
    assert result["title"].startswith("Who writes to you first")
    assert result["moved_down"] == [{"title": result["titles"][-1], "reason": channel_titles.KEPT_BACK_REASON}]
    assert style_titles(titles, profile=LOST)["moved_down"] == []


def test_the_creators_own_idea_is_moved_down_too_and_keeps_its_words():
    result = style_titles(["Who writes to you first?"], profile=LOST, own_ideas=["My mother wrote every morning"],
                          keep_back=["his mother"])
    assert result["titles"] == ["Who writes to you first? 💔", "My mother wrote every morning 💔"]
    assert result["origins"] == ["the tool", "your idea"]
    assert result["moved_down"][0]["reason"] == "names what you asked to keep back"


def test_the_closing_line_keeps_its_own_reason_beside_a_kept_back_name():
    result = style_titles([QUOTE, "Kabir sent a photo", "A quiet room"], profile=LOST, exact_quote=QUOTE, keep_back=["Kabir"])
    reasons = {row["title"].split()[0]: row["reason"] for row in result["moved_down"]}
    assert reasons == {"Peace": channel_titles.SPOILER_REASON, "Kabir": channel_titles.KEPT_BACK_REASON}
    assert result["title"].startswith("A quiet room")


def test_when_every_title_names_it_the_note_says_so():
    result = style_titles(["Kabir sent a photo", "What Kabir knew"], profile=LOST, keep_back=["Kabir"])
    assert result["notes"] == [
        "Every title gives the ending away or names what you asked to keep back. Write one that does neither."]
    only_long = style_titles(["Kabir sent a photo", "A title that is much too long for this channel, by any count at all"],
                             profile=LOST, keep_back=["Kabir"])
    assert only_long["notes"] == [
        "The only titles within 50 characters give the ending away or name what you asked to keep back, "
        "so a longer one is first."]
