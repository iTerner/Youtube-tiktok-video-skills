import re

_SWEAR = re.compile(r"\b(fuck\w*|shit\w*|bitch\w*|asshole)\b", re.I)
_EMOJI = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002700-\U000027BF"
    "]+",
    flags=re.UNICODE,
)


def public_text_has_swear(text: str) -> bool:
    return bool(_SWEAR.search(text or ""))


def youtube_title_length(title: str) -> int:
    length = 0
    for char in title:
        length += 2 if _EMOJI.match(char) else 1
    return length


def youtube_title_ok(title: str) -> bool:
    return youtube_title_length(title) <= 100 and not public_text_has_swear(title)


def clip_txt_ok(text: str) -> bool:
    return all(f"{label}:" in text for label, _ in CLIP_TXT_FIELDS)


# Label in clip_XX.txt -> key in COPY.json. Uploaders parse the first five labels.
CLIP_TXT_FIELDS = (
    ("TikTok caption", "tiktok_caption"),
    ("YouTube title", "youtube_title"),
    ("YouTube description", "youtube_description"),
    ("Hashtags", "hashtags"),
    ("Why this clip", "why"),
    ("Alternate YouTube title", "youtube_title_alt"),
    ("Pinned comment", "pinned_comment"),
)

TIKTOK_MAX_TAGS = 5
TITLE_TARGET = 45
CAPTION_TARGET_WORDS = 30
_HASHTAG_RE = re.compile(r"#\w+")
_SPAM_TAGS = frozenset({
    "#viral", "#trending", "#fyp", "#foryou", "#foryoupage", "#explorepage", "#blowthisup", "#viralvideo",
})
# Words that promise a reaction and do not say what happens.
_HYPE = re.compile(
    r"\b(insane|crazy|unbelievable|epic|hilarious|mind[- ]?blowing|you won'?t believe|must[- ]watch"
    r"|gone wrong|wait for it|watch (?:till|until) the end)\b",
    re.I,
)
# Questions that fit every clip. They get no answers.
_LAZY_QUESTION = re.compile(
    r"\b(thoughts|what do you (?:guys )?think|agree or disagree|do you agree|who can relate|am i (?:right|wrong))\s*\?",
    re.I,
)
# TikTok and YouTube both act against posts that ask for engagement as such.
_BEGGING = re.compile(
    r"\b(like (?:and|if|this)|smash|tag (?:a|your|someone)|comment (?:below|yes|\"?\w+\"? if)|share this|follow for more"
    r"|sub(?:scribe)? for more)\b",
    re.I,
)


def hashtags_in(text: str) -> list[str]:
    return [tag.lower() for tag in _HASHTAG_RE.findall(str(text or ""))]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", _HASHTAG_RE.sub("", str(text or "")).lower())


def copy_errors(fields: dict, cover_words: str = "", title: str = "", hook_title: str = "") -> list[str]:
    """Faults that a platform rejects or that break the shared style. They stop the export."""
    fields = fields if isinstance(fields, dict) else {}
    errors = [f"Missing copy field: {key}" for _, key in CLIP_TXT_FIELDS if not str(fields.get(key) or "").strip()]
    for key in ("youtube_title", "youtube_title_alt"):
        if youtube_title_length(str(fields.get(key) or "")) > 100:
            errors.append(f"{key} is over 100 characters.")
    count = len(hashtags_in(fields.get("tiktok_caption")))
    if count > TIKTOK_MAX_TAGS:
        errors.append(f"tiktok_caption has {count} hashtags. TikTok accepts {TIKTOK_MAX_TAGS}.")
    public = [str(fields.get(key) or "") for _, key in CLIP_TXT_FIELDS if key != "why"]
    if any(public_text_has_swear(text) for text in (*public, cover_words, title, hook_title)):
        errors.append("Public copy must stay free of swears.")
    return errors


def validate_viral_copy(fields: dict, hook_title: str = "") -> list[str]:
    """Advice that a writer must answer before the post. See references/viral_packaging.md."""
    warnings: list[str] = []
    caption = str(fields.get("tiktok_caption") or "")
    title = str(fields.get("youtube_title") or "")
    description = str(fields.get("youtube_description") or "")
    comment = str(fields.get("pinned_comment") or "")
    hook = str(hook_title or "").strip()

    if youtube_title_length(title) > TITLE_TARGET:
        warnings.append(f"YouTube title is over {TITLE_TARGET} characters: the feed cuts it.")
    if hashtags_in(title):
        warnings.append("YouTube title has a hashtag. Put hashtags in the description.")
    if len(_words(caption)) > CAPTION_TARGET_WORDS:
        warnings.append(f"TikTok caption is over {CAPTION_TARGET_WORDS} words without hashtags.")
    for name, tags in (("TikTok caption", hashtags_in(caption)), ("YouTube description", hashtags_in(description))):
        if not 3 <= len(tags) <= 5:
            warnings.append(f"{name} has {len(tags)} hashtags. Use 3 to 5.")
        if spam := sorted(set(tags) & _SPAM_TAGS):
            warnings.append(f"{name} has spam hashtags ({', '.join(spam)}). Name the topic.")
    if len(hook) > 60:
        warnings.append("Hook title is over 60 characters: a viewer cannot read it before the swipe.")
    if hook and _words(hook) == _words(title):
        warnings.append("Hook title and YouTube title are the same text. Use each for a different fact.")
    if "?" not in comment:
        warnings.append("Pinned comment asks no question.")
    for name, text in (
        ("TikTok caption", caption), ("YouTube title", title), ("YouTube description", description),
        ("Pinned comment", comment), ("Hook title", hook),
    ):
        if hit := _HYPE.search(text):
            warnings.append(f'{name} says "{hit.group(0)}". Say what happens.')
        if hit := _LAZY_QUESTION.search(text):
            warnings.append(f'{name} asks "{hit.group(0)}". Ask about this clip.')
        if hit := _BEGGING.search(text):
            warnings.append(f'{name} asks for engagement ("{hit.group(0)}").')
    return warnings
