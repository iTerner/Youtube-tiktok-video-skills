# Style

Use this same clip system for every URL. Do not invent a one-off look for a streamer, game, or platform.

## Layout

Choose layout from the source, not from the channel name:

- IRL, or any clip with no separate on-screen game or display: `irl_fill`. Fill the vertical frame with the source picture.
- Gaming, coding, AI, or react streams with a facecam overlay and a game or other screen (including `"edited"` screen videos with a webcam): `gameplay_stack`. `tools/framing` builds one plan per clip:
  - Top 40% (`1080×768`): only the streamer camera. The camera is the innermost bordered rectangle around the streamer's face, so chat below it and screen next to it stay out. One framing holds for the whole clip.
  - Bottom 60% (`1080×1152`): the shared screen at full picture height, never magnified, never over the camera. It stays at the center of the picture and moves sideways only when the activity is elsewhere. It moves only at a hard cut.
  - Editor punch-in: both panels follow the scaled picture on the exact frame.
  - Source shows only the camera (`fullscreen_face`) or no camera (`fullscreen_screen`): one picture fills the frame, without the seam.
  - No camera in the full clip: the layout becomes `gameplay_crop`, with a warning.
- Gaming with a screen and no facecam: `gameplay_crop`. Fill the vertical frame with the gameplay, centered on the action.
- Just Chatting: `chat_face`. Fill the vertical frame with the speaker.
- Edited videos: `edited_fill`. Fill the vertical frame with the source picture.

Keep source chat only if it stays readable and does not cover the action. For wide result screens or scoreboards, keep center-cropped fill as the single default across every URL-do not switch to mid-clip letterboxing. End on a readable visual payoff inside the crop, or drop the clip if the payoff disappears off the sides. Do not add a chat replay, clip-page logo, clip-page handle, watermark, platform logo, or end card. A small original-creator source credit (`YOUTUBE.COM/@handle`, `TWITCH.TV/channel`, or `KICK.COM/channel`) may sit centered directly under the title underline in `#F4EFE4` at ~78% opacity across all layouts. End on the payoff or reaction.

## Shared look

Every layout uses the same type, color, and caption system.

- Signature color: amber `#F0B429`
- Title: Impact, about 76 px, cream `#F4EFE4`, black outline, short amber underline
- Captions: Impact, about 88 px, ALL CAPS, cream `#F4EFE4`, thick black outline
- Spoken word: black letters on an amber bar that fully covers the word, with padding above and below
- On a stacked clip, draw a thin black seam between the camera and the game. Amber stays on the spoken-word bar and the short title underline

## Title & Viral Hook Banner

Two title modes are supported under the shared look:

1. **Viral Timed Hook Banner (`--hook-title`, recommended default for viral clips):**
   - Pass `--hook-title "xQc told his AI to *MELT* his PC then immediately panicked 😭"` (default `--hook-duration 5.0`, `--hook-style absurd`, optional `--hook-style classic`) with `--title ""`.
   - Renders a TikTok-native **per-line tight white pill** (`#FFFFFF` hugging each line's exact width with rounded corners, no outer box/shadow) with chunky display typography (`~62 px`), **absurd mixed-scale crimson-red emphasis** (`1.24×` scale in `#D91E18` on `*starred*`, ALL-CAPS, or dramatic impact words), subtle playful tilt (`-1.4°`), and **native full-color emojis** (`😭`, `😤`, `💀`, `🤯`, `🔥`), positioned in the viewer's natural eye-line (just above the caption band/seam on `gameplay_stack`, upper-middle on full-frame layouts), then disappears cleanly after the opening seconds.
   - Follow the **Split-Task Rule** and open-loop hook templates in [viral_packaging.md](viral_packaging.md). Keep it honest. Do not spoil the payoff. No swears.
2. **Permanent Top Title (`--title`):**
   - Burn a short ALL CAPS on-screen title-ideally 2–5 short words so it stays at ~76 px without shrinking-that names the moment. Keep it honest. Do not spoil the payoff. On a stacked clip, put the title at the top of the reaction panel, clear of the face. On a full-frame clip, put the title near the top safe area.

The streamer or channel name belongs in the post copy (and naturally fits inside conversational `--hook-title` banners). The permanent ALL CAPS `--title` can omit the name when the hook is clearer without it.

## Source credit

When included, render a small 24 px uppercase original-creator credit (`YOUTUBE.COM/@handle`, `TWITCH.TV/channel`, or `KICK.COM/channel`) in `#F4EFE4` at ~78% opacity with a thin dark outline, centered directly under the amber title underline across all layouts. Do not add platform logos, clip-page handles, or clip-page watermarks.

## Captions

Burn speech captions when speech carries the clip, reflecting the speech that drives the beat. Avoid double-captioning in-game NPC subtitles when that clutters the frame. Show one to three words at a time, timed to the speech, and hide them in silence. The amber bar must follow the word currently being spoken and cover the full letterforms.

On a stacked clip, place captions just above the black seam between the camera and the game (`y=722`), so the divider does not cut through the letters. On a full-frame clip (or on `fullscreen_face` / `fullscreen_screen` segments inside a mixed-mode clip), place them around the lower-middle safe area (`y=1280`). Mask strong caption swears as `F*CK`. Keep spoken swears in the audio.

**Inline Phrase-Level Red Captions (Top 2–3 Viral Sub-Sentences):** Reserve red emphasis captions strictly for the **top 2–3 key rage/viral sub-sentences** (via `--red-phrases "phrase 1|phrase 2|phrase 3"` override or phrase-level voice-band + formant automatic scoring that filters out stopword/filler-only lines like `on`, `the`, `it`). Render red captions **inline side-by-side** on the exact same horizontal caption line as yellow/amber captions (never scattered at random screen coordinates or tilted with `\frz`), using a crimson highlight box (`#E82020`), crisp bold white text (`#FFFFFF`) with thick black outline, and a subtle in-place non-tilted scale pop (`116% → 104%`).

**Two-Pass High-Accuracy STT:** Pass 1 (`scan.py`) runs multilingual Whisper `small` (`vad_filter=True`, `beam_size=2`, dynamic streamer/title `initial_prompt`) so non-English streams are still rejected cleanly. Pass 2 (`finish-keep`) always re-transcribes every kept 30–75s clip with Whisper `medium.en` (`beam_size=5`, `word_timestamps=True`, `initial_prompt`) plus conservative post-normalization for unambiguous ASR slips (e.g., `"low-key though"`, `"Claude Code"`).

## Post copy

Write the copy of every keep per [viral_packaging.md](viral_packaging.md). It holds all rules for the hook title, the titles, the captions, the description, the pinned comment and the hashtags.

Do not add a subscribe or follow bumper. Do not invent drama, quotes, or outcomes that are not in the window. Public copy stays free of swears.

## Cover

Extract the cover from a clean, layout-cropped frame without burned-in title or speech captions (keep the thin black seam on `gameplay_stack`). Use a reaction face or stake object from the clip. Add 1–4 honest ALL CAPS words in Impact (`#080808` black ink on a padded `#F0B429` amber bar, matching the shared look-never a white box) placed in the lower-middle safe area, clear of the face and seam. No swears.

## Export

Export `1080×1920` 60 fps at -14 LUFS. Upscale or convert fps if needed.
