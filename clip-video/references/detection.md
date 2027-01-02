# Detection

Signals nominate. They do not keep. A loud minute, a chat flood, or a Most Replayed peak is only a reason to watch. The keep decision is the checklist below.

YouTube counts a Short as stayed-to-watch only when the viewer remains past the opening seconds. TikTok and Shorts both punish a slow start and a dead middle. Judge every candidate as a stranger who has never seen the stream.

## Scan

Scan the full runtime with viewer clips, markers, Most Replayed, chat if present, voice-band audio peaks, English transcript cues, and at least 1 frame per second plus extra frames around peaks.

Chat peaks are late. Shift the event 20–30 seconds earlier. Drop raids, giveaways, sub trains, ads, bots, and lag floods.

Nominate a candidate if its cluster reaches at least `2.0` points in the scoring table below, then skim remaining gaps for quiet beats that signals miss.

Treat these as weak on their own:

- Loudness. Music, game audio, ads, and mic bumps are often the loudest stretch.
- A Most Replayed peak. Viewers also rewatch a part that was confusing.
- Chat size. Once chat reacts, a small spike and a huge spike can both be worth watching. The story decides the keep.
- Transcript cues such as "wait" or "oh my god". They mark a reaction. They do not prove a clip.

## Scoring and watch order

Each signal adds points once per cluster (events within 8 seconds of each other). Scores rank what to watch first; they never decide a keep.

| Signal | Weight | Notes |
| --- | --- | --- |
| `viewer_clip` | `+3.0` | Strongest audience signal; viewers already cut this moment. |
| `chat` | `+2.5` | Real-time crowd reaction (shift 20–30s earlier). |
| `most_replayed` | `+2.0` | Audience rewatch peak; still check for confusion vs. payoff. |
| `audio` | `+1.5` | Voice-band spike (`+0.5` bonus if strong: ≥4× baseline and loud). |
| `transcript` | `+1.5` | Reaction or story cue in English speech. |
| `marker` | `+1.0` | Streamer or editor chapter/marker. |
| `frames` | `+0.5` | Visual change or cut density. |
| `gap_skim` | `+0.5` | Unflagged gap inserted after clustering so quiet gems get checked. |

Synergy bonuses (stack when both apply):

- `audio` + `transcript`: `+1.0` (voiced reaction paired with a spoken cue).
- Any audience signal (`viewer_clip`, `chat`, `most_replayed`) + any reaction signal (`audio`, `transcript`): `+1.0`.

Nomination rule:

- A signal cluster must score at least `2.0` to nominate. Plain `audio` (`1.5`), `transcript` (`1.5`), `marker` (`1.0`), or `frames` (`0.5`) are weak alone and need corroboration.
- Exception: a **strong voice spike** (`audio` `1.5` + strong bonus `0.5` = `2.0`) nominates solo so genuine yells or sudden shocks are not missed when chat or transcript cues are absent.
- `gap_skim` (`0.5`) windows are added after clustering for long uncovered stretches.

Watch-order tiers (`WORK/review.json` is sorted highest score first):

- **Tier 1 (`≥ 4.0`)**: Watch first. Multi-signal or audience + reaction peaks.
- **Tier 2 (`2.0–3.5`)**: Watch second. Audience-only, strong voice spikes, or paired cues.
- **Tier 3 (`gap_skim`, `0.5`)**: Skim last. Covers quiet stretches where signals stayed flat.

A high score does not guarantee a keep: a `6.0` moment still drops if it fails any checklist item, relies on stream history, or sits on an alert. A lower-score or `gap_skim` window can still keep if watching the picture and audio confirms a clean, standalone arc.

## Finding the honest beat

The scanner window (`[peak - 30, peak + 45]`) is an anchor only, never the automatic cut. Watch roughly 60–90 seconds around the peak, find the turn, walk back to the true stake, walk forward through the reaction and payoff, and stop before the next unrelated bit.

### AutoClip-baseline viral detection (Hook-First + Closure)

Borrowing from AutoClip's editorial discovery engine as a baseline:

- **Hook-First opening (first 2–3 seconds):** `WORK/prefill.json` includes `opening_hook` (`hook_delta`, `hook_flags`, `opening_text`). Prefer starts that drop directly into a sharp question, reaction, conflict, or concrete stake rather than throat-clearing filler (`um`, `okay so`, `hey guys`, `so anyway`).
- **Content completeness & closure:** Every clip must form a self-contained narrative arc (stake → escalation/turn → payoff/reaction). Do not cut mid-thought, do not leave an unanswered question hanging, and do not leak into the next unrelated topic at the end.

### Full-video narrative scanning (`WORK/transcript_map.txt`)

Mechanical signals (`audio`, `frames`, `transcript`) are calibrated globally (requiring audio peaks above both local baseline and global speech percentiles, with NMS deduplication and `editorial_score` re-ranking that penalizes long dead gaps), but they still miss quiet, deadpan, or story-driven viral beats.

- Always inspect `WORK/transcript_map.txt` (compact 60-second narrative beats with word counts, max silence gaps, and signal badges) alongside `WORK/review.json` and `WORK/prefill.json`.
- For videos up to ~90 minutes, scan the entire `transcript_map.txt` so you evaluate the true narrative peaks of the whole video rather than relying solely on mechanical Stage-1 ranks.

### Uncapped clip count (0 to N)

There is **no** maximum clip cap per video (never artificially stop at 4, and never pad up to 4 with weaker clips). Keep **every** genuinely viral standalone moment that passes all 10 checklist items-whether that is `0`, `1`, `2`, `6`, or `12+` on a long VOD. Every dropped Tier-1/Tier-2 candidate must get a specific reason naming what failed (never bulk-drop dozens of candidates with a single copy-pasted line).

### The Viral Gold Standard (What Actually Makes a Clip Pop)

Use this benchmark (exemplified by a continuous high-energy rant/escalation like `mass zerg until it melts -> remove all limitations -> instant panic`) when separating true keepers from "okay" moments:

1. **Instant in-media-res absurdity or stakes at `t = 0.0s`:** The very first spoken line or visual frame drops the stranger straight into a wild claim, panic, or impossible goal-zero preamble.
2. **Relentless rising escalation (`speech_density_wps` + `escalation_score`):** Pace and vocal energy build like a crescendo rather than meandering through flat setup chatter.
3. **Unmistakable vocal/emotional peak:** Yelling, panic, disbelief, or deadpan shock that reads immediately on the streamer's face and voice (automatically triggering screen-hit scream captions on yells).
4. **Sharp twist or punchline payoff at the end:** The clip lands on an immediate reversal, fail, or punchline and cuts cleanly right after the reaction-zero trailing explanation.

### Excising dead air, stalls, tangents & Exact Mixing-Cut Rules (`--segments`)

Jump-cutting with `--segments` is **not** limited to TTS donations. Check `WORK/prefill.json` for `cut_guidance` (`clean_single_beat` | `micro_cut_recommended` | `macro_jump_warning`), `interruptions` (`tts_donation_spam` and `dead_gap` >= 2.5s), `suggested_segments`, and `tight_segments`, and follow these exact cutting rules:

- **Micro-cuts (`2.5s–8.0s` dead silence, stalled waiting, loading, TTS spam inside ONE continuous beat):** Cut aggressively and cleanly! Place the cut `~0.15s` after the last spoken word ends and resume `~0.15s` before the next spoken word begins, with **zero** artificial stop or pause between segments so the splice feels invisible and keeps relentless TikTok momentum.
- **Macro-jumps (`>12s` skipped between two moments):** Do **NOT** macro-jump `>12s` whenever a single continuous sub-segment already satisfies the `>= 28–30s` standalone arc requirement (prefer the standalone continuous beat; `validate_segment_coherence()` warns loudly on `>12s` gaps with a `>= 28s` sub-segment or any gap `>25s`). Do **NOT** blindly franken-stitch two loosely related rants separated by 25–45 seconds of skipped content. A macro-jump is ONLY allowed when neither half stands alone AND the two halves form a strict **Setup → Payoff** pair (e.g., a clear claim/bet/command in segment 1 cutting straight to the immediate visual/verbal outcome in segment 2). Otherwise, trim to the **single strongest continuous arc** (or drop if neither half stands alone).
- **Do NOT cut out** active gameplay silence where tension is visibly rising, and **do NOT stitch two unrelated moments** just to pad length.
- The stitched clip must still feel like one coherent arc and honestly fill 30–75 seconds. Captions are automatically remapped to the stitched clip-local timeline with the excised gaps dropped.

Never judge from transcript alone:

- In-game NPC voices and scripted dialogue look like streamer speech in raw text.
- Visual-action stakes (dodges, physics fails, UI counters, sightlines) vanish from a transcript.
- Vocal delivery-yelling, voice cracking, deadpan timing, laughter-exists only in the audio.

Overlapping windows stay only if each clip stands alone as its own beat. If two windows are the same moment, keep the stronger one and drop the duplicate.

## Keep checklist

Keep a window only if every item passes.

1. Stranger test. A person with no stream history can retell the moment in one sentence.
2. Readable stakes. The screen, or one spoken line, shows what is at risk: danger, a count, a bet, a promise, a fail, or a reveal. If the stakes need a paragraph, drop it.
3. Opening. The first 1–3 seconds already show the stake, the problem, the face, or the result starting. Do not open on walking, loading, a greeting, or "so anyway". A silent opening passes only if visible motion, danger, or an immediate on-screen problem hooks the viewer in those first 1–3 seconds.
4. Reaction or turn. A face or voice changes, or the situation turns. A clean play with a flat reaction is weak unless the screen itself makes the stakes obvious. If the moment is muted and the gameplay is covered, a stranger should still be able to tell that something happened.
5. One arc. Tension, turn, and payoff all sit inside the window. Two unrelated peaks are two moments, or neither.
6. Payoff inside. The payoff can be named in a few words, and it lands inside the window. End on the payoff or the reaction. Do not keep rolling after the story is over.
7. Honest length. The complete beat fills 30–75 seconds (use 61–75 seconds only if TikTok Creator Rewards eligibility is explicitly required), and every stretch still earns attention. If the honest beat is shorter, drop it. Do not pad. If it is longer than 75 seconds, trim only dead air the story can spare; if the core beat still exceeds 75 seconds, drop it or split it into two standalone arcs. Do not flash the ending first to fake a hook. That spoils the beat.
8. Crop. The 9:16 frame still shows the thing that matters: the face, the play, the stranger, or the line. If the payoff is a wide result screen or scoreboard, confirm the key number or outcome stays readable inside the vertical crop; otherwise end before it vanishes off the sides or drop the clip.
9. Standalone speech. No "like I said", no unexplained name, no joke that only works if you watched the last hour.
10. Would you watch it on someone else's channel? If the only reason to keep it is that this streamer did it, drop it.

**Active silence vs. dead middle:** Silence during active play-dodging, aiming, sneaking, climbing, or a visible buildup where tension keeps rising-is *active silence*, not dead middle. Treat transcript-reported speech gaps (`speech_gap_s`) as advisory only. Actual dead middle (`dead_middle_s`) is walking, loading, menus, AFK time, or stalled waiting where nothing escalates.

## Genre notes

- Gaming: readable play, then the reaction. The play has to be legible after the vertical crop.
- IRL: a stranger event, fail, confrontation, or reveal. Walking and ordering food stay out.
- Just Chatting / Coding / Dev: a clear claim, bug, constraint, or demo setup, followed by a turn and a landing line or visible result. The first line cannot depend on the previous topic.
- Edited videos: a closed beat with a stake, a turn, and a result. Loudness and cut density fire almost everywhere, so they rank poorly.

## Reject

Drop a window that:

- Needs earlier stream history or an inside joke
- Opens dead, or spends the first seconds on setup talk
- Has more than about 8–10 seconds of dead middle
- Contains two unrelated peaks
- Sits in muted audio
- Is only a swear joke, or contains slurs
- Is likely to be removed, age-restricted, or claimed
- Is a donation, raid, or alert with no story after it
- Is impressive only because it was hard, and neither the screen nor the reaction shows that
- Would be a YouTube Short whose window is mostly music and whose speech does not carry the clip

Zero clips is a successful scan.
