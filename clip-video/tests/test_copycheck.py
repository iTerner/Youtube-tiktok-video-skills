import pytest

from tools.captions import mask_caption_swears
from tools.copycheck import copy_errors, public_text_has_swear, validate_viral_copy, youtube_title_ok

GOOD = {
    "tiktok_caption": "xQc built an office of AI workers and one reported him to HR. Would you stay or quit? #xqc #ai #vibecoding",
    "youtube_title": "xQc gets reported to HR by his own AI 💀",
    "youtube_title_alt": "xQc's AI employee has had enough of him",
    "youtube_description": "xQc walks through the office that his AI agents made.\n#shorts #xqc #ai",
    "pinned_comment": "The AI was right. Whose side are you on?",
    "hashtags": "#xqc #ai #vibecoding #shorts",
    "why": "A stranger gets it without the stream.",
}


def test_caption_masks_strong_swears():
    assert mask_caption_swears("shut the fuck up") == "shut the F*CK up"


def test_youtube_title_limit_counts_emoji_as_two():
    assert youtube_title_ok("Kai Cenat Failed The Train Mission") is True
    assert youtube_title_ok("A" * 101) is False
    assert youtube_title_ok("Kai " + "😭") is True
    assert youtube_title_ok(("A" * 99) + "😭") is False


def test_public_text_rejects_swears():
    assert public_text_has_swear("Kai Cenat fucks up") is True
    assert public_text_has_swear("Kai Cenat Failed The Train") is False


def test_good_copy_has_no_errors_and_no_warnings():
    assert copy_errors(GOOD) == []
    assert validate_viral_copy(GOOD, hook_title="his AI manager just called *HR* 💀") == []


@pytest.mark.parametrize("change, message", [
    ({"pinned_comment": ""}, "pinned_comment"),
    ({"tiktok_caption": "xQc #a #b #c #d #e #f"}, "6 hashtags"),
    ({"youtube_title": "A" * 101}, "over 100"),
    ({"youtube_description": "this is shit #a #b #c"}, "swears"),
])
def test_errors_stop_what_a_platform_rejects(change, message):
    assert message in " ".join(copy_errors(GOOD | change))


@pytest.mark.parametrize("change, message", [
    ({"youtube_title": "xQc walks through the AI office and one worker reports him"}, "45 characters"),
    ({"youtube_title": "xQc meets his AI #shorts"}, "has a hashtag"),
    ({"tiktok_caption": "word " * 31 + "#a #b #c"}, "over 30 words"),
    ({"tiktok_caption": "xQc meets his AI #fyp #xqc #ai"}, "spam hashtags"),
    ({"tiktok_caption": "xQc goes insane #xqc #ai #dev"}, "Say what happens"),
    ({"pinned_comment": "Thoughts?"}, "Ask about this clip"),
    ({"pinned_comment": "Tag a friend, ok?"}, "asks for engagement"),
    ({"pinned_comment": "The AI was right."}, "no question"),
])
def test_warnings_name_the_weak_text(change, message):
    assert message in " ".join(validate_viral_copy(GOOD | change))


def test_hook_is_short_and_not_the_title():
    assert "60 characters" in " ".join(validate_viral_copy(GOOD, hook_title="A" * 61))
    assert "same text" in " ".join(validate_viral_copy(GOOD, hook_title="xQc gets reported to HR by his own AI"))
