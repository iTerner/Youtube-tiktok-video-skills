---
name: chess-trap-shorts
description: Generate 1 or N viral 3D chess opening trap Shorts (1080x1920 60fps MP4 + companion TikTok & YouTube Shorts post.txt) using the local chess_videos v2 Python + Three.js pipeline. Trigger whenever the user says "generate N videos using chess-trap-shorts", "generate 1 video using chess-trap-shorts", "create X chess trap videos", or asks to make chess trap shorts.
---

# chess-trap-shorts (v2 Production Studio Engine)

Autonomously produces `N >= 1` viral `@dailychesscoach`-grade 3D chess-trap Shorts (`1080x1920`, `60 fps` H.264, `-14 LUFS` crisp voice + procedural wood/impact SFX, zero paid APIs) along with ready-to-paste `post.txt` / `post.json` metadata and a 3x2 visual QA contact sheet (`qa_sheet.jpg`).

- **Workspace root:** `c:\tiktok_videos_generator_v2`
- **Python executable:** `.\.venv\Scripts\python.exe`
- **Shell:** Windows PowerShell 5.1 (use `;` instead of `&&`)
- **Output root:** `c:\tiktok_videos_generator_v2\chess_videos\v2\output\<YYYY-MM-DD_HHMM>_<trap_id>\`

---

## Target Outcome & 11-Point Production Bar

Every finished video MUST satisfy all 11 criteria before delivery:

1. **Monetization-Safe Length:** Final MP4 strictly `>= 61.0 s` (**`61–66 s` sweet spot** — never bloated to 70+ s), with TTS narration `>= 56.5 s` and zero dead air at `t = 0.0 s`.
2. **Single Consistent Voice:** Locked `en-US-AndrewMultilingualNeural` (`+8%`) across every segment and sub-clause (never switches voices mid-video).
3. **Frame-Accurate Sound–Animation–Text Sync (CRITICAL, Code-Enforced):**
   - Every chess move animation, rewind slide, wood-clack / capture / check / rewind SFX, badge, red highlight, tactical banner, and caption pill MUST be tightly locked to the exact spoken word in the voiceover — **zero late animations, zero beat overflow, zero caption lag, and ZERO narrating moves over a frozen board or over a `CHECKMATE` screen**.
   - Every move in `hook_moves` and `beat.moves` MUST be narrated in exact played order with its destination square (e.g., `d4`, `c4`, `b2`, `f7`) or an explicit capture verb (`take`, `takes`, `captures`, `grabs`, `snatches`, `recaptures`) spoken right when the piece should move.
   - `timeline.py` enforces monotone two-pass square-anchor alignment (so an unanchored move can NEVER steal a later move's word or cascade-delay the rest of a beat), starts each `0.24 s` move glide `80 ms` ahead of the spoken word so the piece lands and fires its wood-clack/capture SFX right on the vocal peak, and leads caption pills by `40 ms` with an instant-readable `55 ms` pop-in.
   - `run.py` automatically runs `audit_timeline_sync` after compiling `timeline.json` and **aborts before rendering** if any move overflows its spoken beat, drifts from its spoken square, or if a `CHECKMATE` banner overlaps a subsequent rewind.
4. **Two-Tier Interactive Question Pauses (Never Awkward!):**
   - **Mid-video engagement questions** (`hover_mate: false`, e.g., `"Do you know what this defense is called? Comment it below."`, `"Do you know the name of this gambit? Comment it below."`): crisp **`0.70 s`** automatic pause (snappy, half of the final puzzle pause, zero weird dead air).
   - **Final checkmate / tactical puzzle questions** (`hover_mate: true`, e.g., `"Mate in one. Can you see it?"`): full **`1.50 s`** automatic thinking pause so the viewer can genuinely solve the board.
   - **Hook rhetorical questions** (`script.hook`): **`0.0 s`** extra pause so the opening 3 seconds stay electric.
5. **Anti-Spoiler Checkmate Camera & Centered Hero Framing:**
   - During `"Mate in one. Can you see it?"` + the thinking pause, the camera stays **WIDE (`establish`, `1.0x`)**, the mating piece stays still, and zero cue arrows/highlights appear — NEVER spoiling the mating piece or square before the answer move is spoken.
   - The `hover_mate` push-in and piece lift begin **ONLY** when the answer move (e.g., `"Queen to f7"`) starts being spoken, and the slam + `CHECKMATE` banner lock to the spoken `"checkmate"` / `"mate"` word (so any 1-line post-mate explanation plays over the fallen red King).
   - On impact, `mate_low` centers on the **midpoint between the mating square and the mated King** (`dist=8.6`, `fov=42`) so both the mating piece and the entire fallen red King (including its cross finial) are framed dead-center with zero edge clipping.
6. **Event-Locked Overlays (Zero Early Spoilers):**
   - Red blunder square highlights (`highlight_red`) fire ONLY when the blunder piece lands (`t_end`), never on an empty square at beat start.
   - Tactical banners (`DOUBLE CHECK`, `THE BLUNDER ??`, `A FORK`, `ROOK FOR FREE`) fire ONLY on the triggering move's landing (`t_end`), never before the move is played.
   - Mystery engagement banners (`THE [?][?][?] DEFENSE ?`) fire at beat start (`t0 + 0.08`) on a clean `wide` shot.
7. **Zero Forbidden Dashes & Flawless Punctuation:** Code-enforced by `verify.py`. Spoken text contains ZERO `-`, `--`, `—`, `–`, `:`, `;`, `+`, `#`, or malformed punctuation (only internal letter-to-letter compound hyphens like `trade-off` are allowed).
8. **100% Chess Legality, True Check Geometry & Live Rewind Sidelines (ZERO Post-Checkmate Caveats!):** Verified by `python-chess` (+ Stockfish if installed). Checked kings turn red and draw accurate direct, discovered, and double-check arrows ONLY while legally in check.
   - **NEVER narrate a `caveat` after checkmate (Code-Enforced by `verify.py`):** When the final beat ends in checkmate, the screen is locked on the fallen crimson King + `mate_low` camera + `CHECKMATE` banner, so `script.caveat` MUST be `""`. NEVER put `"If White stops the mate with d4 instead, push g4..."` in `caveat`!
   - **Correct Rewind Structure for Sidelines:** Whenever explaining what happens if the opponent stops the mate, declines, or plays an alternative line (ANY alternative line on a checkmate trap, OR any `>2`-move sideline on a material trap), you MUST play those moves **live on the board** synced to the voice and use `"rewind_plies"` / `"rewind_to_ply"`. On checkmate traps, ALWAYS use the **Pre-Climax Rewind Structure**: show the alternative line FIRST from the branching position (e.g., `"WHAT IF D4 ?"` playing `["d4", "g4"]`), then `"Rewind one move."` (`rewind_plies: 2`) back to the branching square, and deliver the blunder + `CHECKMATE` hero finale!
9. **Live-Action Hook + Dynamic Tactical Camera:** `hook_moves` play live during `t = 0–3 s`. Mid-game tactical clusters (including `a`- and `h`-file kingside/queenside king hunts) smoothly zoom in `1.34x–1.44x` with viewport-edge clamping (zero dark void) and hysteresis merging (zero fidgeting).
10. **Punchy `@dailychesscoach` Storytelling Craft + 1-in-6 Half-Humor Cadence:** Short 5–10 word staccato sentences, natural spoken contractions (`"it's mate"`, `"can't take"`, `"Don't retreat"`), psychological mind-reading lines, and a 1-line "why it's mate" payoff after checkmate. Roughly **once every 5–6 videos** (code-enforced every 6th video by `pick.py --style auto`), break the serious pattern with a **Half-Humor, Half-Real** video (`style: "humor"`) that adds deadpan comedy while STILL teaching a real tactical idea and concluding in checkmate or a decisive advantage.
11. **Visual & Audio-Sync QA Passed:** Every rendered video passes `audit_timeline_sync` with zero errors AND its `qa_sheet.jpg` is visually inspected with `read_file` before reporting completion.

---

## Autonomous N-Video Batch Procedure

When the user asks for `N` videos (default `N = 1`):

### Step 1: Pick `N` Unused Traps with Rotating Board Themes & Automatic 1-in-6 Humor Cadence

Run from `c:\tiktok_videos_generator_v2`:

```powershell
.\.venv\Scripts\python.exe -m chess_videos.v2.pipeline.pick --count N
```

This prints a JSON array of `N` distinct traps not in `chess_videos/v2/traps/used.json`, each paired with a rotating board theme (`steel_blue`, `olive_classic`, `lavender_purple`, `forest_wood`, `walnut_terracotta`) and `"style": "serious" | "humor"`.

- **Automatic 1-in-6 Humor Cadence (`--style auto`, default):** Every 6th video (`(len(used) + i + 1) % 6 == 0`) is automatically picked from `chess_videos/v2/traps/humor_library.json` (`"style": "humor"`), while the other 5 of 6 come from `chess_videos/v2/traps/library.json` (`"style": "serious"`).
- **Manual Overrides:** Pass `--style humor` ONLY when the user explicitly requests a humorous video, or `--style serious` to force serious traps only. Set `script.style` to match the picked `"style"`.

### Step 2: Author `script.json` for Each Picked Trap

Write a staging script file (e.g., `c:\tiktok_videos_generator_v2\chess_videos\v2\output\_staging\<trap_id>_script.json`) following every rule below:

#### A. Script Hygiene, Dash Prohibition & Punctuation Rules (Strictly Code-Enforced)

`verify.py` will FAIL any script that violates these rules in `hook`, `beats[].say`, `caveat`, or `cta`:

1. **NO Dashes or Hyphens:**
   - NEVER use `-`, `--`, `---`, em-dash `—`, en-dash `–`, or minus `−` anywhere in spoken narration.
   - **Sole allowed exception:** a single hyphen strictly between two letters as part of a real compound word, e.g., `trade-off`, `counter-attack`, `well-known`.
   - NEVER write `7-move`, `g-pawn`, or `move-3` in spoken text (write `seven move`, `g pawn`, or `move three`).
2. **Flawless Punctuation (Critical for Natural TTS Prosody & Captions):**
   - Use ONLY clean periods `.`, commas `,`, question marks `?`, and single exclamation marks `!` in spoken narration.
   - NEVER use colons `:`, semicolons `;`, plus `+`, or hash `#` in spoken narration (say `"Check."` or `"with check"` and `"checkmate"` / `"mate"`).
   - NEVER use double punctuation (`..`, `,,`, `!!`, `??`, `?!`) in spoken narration (`!!` and `??` belong ONLY in `move_badges` and `banner.text`).
   - NEVER put a space before punctuation (` ,`, ` .`, ` ?`), and ALWAYS put a single space after internal punctuation.
   - Every non-empty spoken segment (`hook`, `beat.say`, `caveat`, `cta`) MUST end with terminal punctuation (`.`, `?`, or `!`).
   - Every sentence MUST start with a capital letter (only algebraic square tokens like `e4` may start lowercase if unavoidable, though starting with `"White opens e4"` or `"Play e4"` is preferred).
   - Keep `post.tiktok_description` and `post.youtube_description` free of em-dashes (`—`) and cleanly punctuated.

#### B. Two-Tier Question Pauses (Automatic — Do NOT Override Mid-Video Questions to 1.5 s!)

- **Omit `question_pause_s`** on normal beats so the engine's two-tier defaults apply automatically:
  - **Mid-video engagement questions** (`hover_mate: false`, e.g., `"Do you know what this defense is called? Comment it below."`): engine automatically inserts **`0.70 s`** after `?` and holds the question caption pill across the pause.
  - **Final puzzle questions** (`hover_mate: true`, e.g., `"Mate in one. Can you see it? Queen to f7, and it's checkmate."`): engine automatically inserts **`1.50 s`** after `?` (or set `"question_pause_s": 1.5` explicitly), keeps the camera **WIDE** during the pause so the move is NOT spoiled, and lifts/zooms ONLY when the answer begins.
  - **Hook questions** (`script.hook`, e.g., `"Always open with e4?"`): automatically `0.0 s` extra pause.
- Only set an explicit `question_pause_s` if a non-`hover_mate` beat is a genuine tactical puzzle where the viewer must calculate a winning move (e.g., `"Can you find the fork?"` → `1.3`).

#### B2. Sound–Animation–Text Synchronization Rules (CRITICAL — Code-Enforced)

Viewers immediately notice even a `200 ms` delay between what the narrator says, what the captions show, and when the chess piece lands. Write every beat for **millisecond-tight audio-visual lock**:

1. **Exact Chronological Narration:** Describe every move in `beat.moves` (and `hook_moves`) in the **exact order** it is played — never describe move 2 before move 1.
2. **Explicit Spoken Anchor for Every Move:** For every move in `beat.moves`, include EITHER its exact destination square (e.g., `d4`, `c3`, `c4`, `b2`, `f7`) OR a clear capture verb (`take`, `takes`, `captures`, `grabs`, `snatches`, `recaptures`) right at the point in `beat.say` where that piece should move.
3. **Keep Beats Tight (1–2 Moves Preferred, Max 3):** Splitting long sequences across 1–2 move beats gives every piece glide, wood-clack SFX, badge, and caption pill clean breathing room and eliminates move crowding. Only use 3+ moves in a beat when every single move has its own distinct spoken square or capture verb spaced naturally apart.
4. **ZERO Frozen-Board or Post-Checkmate Narration (CRITICAL):** NEVER narrate alternative moves (`"If White stops the mate with d4 instead, push g4..."`) in `caveat` or an empty-moves beat after checkmate. Every spoken move MUST have a live, voice-synced piece animation on the board. On checkmate traps, `caveat` MUST be `""` (code-enforced by `verify.py`).
5. **How the Engine Locks Sound, Motion & Text:**
   - `timeline.py` runs **two-pass monotone square-anchor alignment** (`_align_beat_moves_to_words`) so explicit squares lock first and unanchored captures/piece moves search strictly inside the window between surrounding anchors (never stealing a later move's word or spilling into the next beat).
   - Standard moves start `80 ms` ahead of the spoken word (`0.24 s` glide) so the piece lands and fires its wood-clack/capture SFX right on the vocal peak (`+0.16 s`).
   - Captions lead speech onset by `40 ms` with an immediate-contrast `55 ms` pop-in so text feels locked to every syllable.
   - Rewinds automatically clear all prior banners (including `CHECKMATE`), badges, highlights, and arrows before motion starts, pull the camera back to `wide`, stand up any fallen king smoothly, insert a `0.65 s` settle pause after `"Rewind one move."`, and start post-rewind moves strictly after the pieces settle.
   - `run.py` automatically runs `audit_timeline_sync` before rendering and **fails fast** if any move overflows its spoken beat, drifts from its spoken square, or if a `CHECKMATE` banner overlaps a subsequent rewind.

#### C. Viral Storytelling Craft & 6-Beat Narrative Architecture

Reverse-engineered from `@dailychesscoach`'s 5.9M–87.5K view hits:

- **Word count:** Target **180–200 spoken words** total across `hook` + all `beats[].say` + `caveat` + `cta` (at Andrew `+8%`'s ~3.0–3.15 wps including pauses, this lands cleanly above the `56.5 s` TTS gate and right inside the **61–66 s** monetization sweet spot without dragging past 68 s).
- **Pre-render gates:** `tts duration >= 56.5 s` and `timeline.duration >= 61.0 s`.
- **Voice & Rhythm Rules:**
  - **Short, punchy staccato sentences** (5–10 words average): `"Queen to h5. Check."`, `"Bishop to c4. Check again."`, `"He has one square left."`, `"Take it on g5."`, `"Don't retreat."`, `"Ignore it."`
  - **Natural spoken contractions:** Use `"it's mate"`, `"that's the mistake"`, `"can't take"`, `"Don't retreat"` — sounds human and urgent, never stiff or textbook-like.
  - **Second person, zero intro:** Start at `t = 0.0 s` with `"you"` and `"they"` / `"he"`. Mention each move's destination square (e.g., `g5`, `d3`, `e4`, `f7`) in `beat.say` so `timeline.py` locks the move animation and wood-clack SFX to the exact millisecond the square is spoken.
  - **Psychological mind-reading & ELO anchoring:** Narrate what the opponent *thinks*, not just raw coordinates:
    - `"He thinks he has you."`
    - `"Most players under a thousand panic and run straight to g6."`
    - `"About one in three players under a thousand grabs the bait."`
    - `"Under a thousand, it's the most popular move. Ignore it."`
    - `"It's a bluff, and they walk right into it."`
    - `"Good, that's the exact move you were hoping for."`
- **Rotate Across the 6 Proven Viral Hook Formulas (Beat 1, 0–3 s, ALWAYS paired with live `hook_moves`):**
  1. *Habit-Challenge:* `"Always open with e4? Play d4 this time."`
  2. *Irresistible Bait:* `"Next game, give away a free pawn on move three."`
  3. *Speed-Run Promise:* `"Checkmate in six moves, if they take the bait."`
  4. *Friend-Challenge:* `"Want to beat your friends? Learn this quick trap."`
  5. *Direct Opening Action:* `"White opens e4, Black plays e5, and your knight jumps to f3."`
  6. *Sacrifice Tease:* `"Next game, sacrifice your knight on move five."`
- **6-Beat Narrative Structure:**
  1. **Beat 1 (0–3 s) — Hook + Live `hook_moves`:** Deliver one of the 6 hook formulas while playing 1–3 opening moves live via `"hook_moves"`.
  2. **Beat 2 (3–14 s) — Rapid Setup + Bait + Badges:** Walk briskly into the bait. Add Chess.com-style floating badges via `"move_badges": {"f6": "??", "Nxe5": "!!"}` (`!!`, `!`, `??`, `?`, `!?`) on the blunder and sacrifice. Keep the top safe zone 100% pure for captions — **NEVER** use `slot: "top"` clutter banners; use only sparse, high-impact `slot: "board"` lower-third banners.
  3. **Beat 3 (12–19 s) — Mystery Engagement Question (0.70 s crisp pause):** Pair a `wide` shot and a `color: "mystery"`, `slot: "board"` banner (`{"text": "THE DEFENSE ?", "color": "mystery", "slot": "board", "blanks": 7}`) with `"Do you know what this defense is called? Comment it below."` (or `"Do you know the name of this gambit? Comment it below."`). Omit `question_pause_s` so it uses the snappy `0.70 s` pause.
  4. **Beat 4 (19–48 s) — Relentless Tactical Cascade + Live Sideline Rewinds (`>2` Moves):** Deliver checks, forks, sacrifices, and bluffs. **NEVER** duplicate a beat's own played move in `beat.arrows`.
     - **1–2 move hypothetical:** You may use sequential arrows with a 4th `trigger_word` element (`["g7", "g6", "red", "g6"]`) on a beat that plays the forcing move.
     - **>2-move "what if they ignore / decline" sideline (MANDATORY, code-enforced by `verify.py`):** Whenever explaining what happens if the opponent declines/ignores a capture or plays an alternative line for **more than two moves**, **DO NOT** cram it into text-only `caveat` or an empty-moves beat! Instead, use `"rewind_plies": 1 | 2` (preferred tight tactical rewind) or `"rewind_to_ply": <ply_index>` (for deeper resets) and play the sideline moves live in `"moves": [...]`. The engine physically slides ONLY the moved pieces backwards, elastic-pops captured pieces back onto their squares (zero ghost-board fade!), clears all prior banners/badges/highlights before motion starts, restores red check geometry if the rewound board is in check, and plays a crisp reverse-air whoosh SFX.
     - **Reference-Grade Rewind Playbook (`@dailychesscoach` Standard):**
       - **Archetype 1 — Hook Habit-Challenge Rewind (`0–5 s`):** Play the common beginner habit in `hook_moves` (e.g., `["e4", "e5", "Nf3"]` or `["e4"]`), ask `"Is that how you start every game?"` / `"Always open with e4?"`, then in Beat 0 set `"rewind_plies": 1` to physically slide/hop the habit move back (`Nf3 -> g1` or `e4 -> e2`) and launch the trap (`"Next game, try the Danish Gambit..."` / `"Play d4 this time."`).
       - **Archetype 2 — Tactical "What If?" Rewind (`1–2` plies preferred):** Start the beat with a **3-word verbal trigger FIRST** (`"Rewind one move."` — remember in chess speech, `"one move"` = 2 plies, e.g., undoing `Kxf7` + `Qxd8` via `"rewind_plies": 2`). The engine automatically inserts a **`0.65 s` visual settle pause** after `"Rewind one move."` while holding the caption, slides both pieces back in tight parallel, and pops captured pieces back up.
       - **Sideline Banner Style & Timing:** Use a **YELLOW** move-specific question banner (`{"text": "WHAT IF KING E7 ?", "color": "yellow", "slot": "board"}`) — NEVER generic blue `"IF BLACK DECLINES"`. The engine automatically delays the banner until AFTER the rewind settles and caps its duration so it clears cleanly for the sideline's payoff banner.
       - **Narrative Payoff & Rewind Ordering Rule (CRITICAL — NEVER Stack on Checkmate or End on a Quiet Fizzle!):**
         - In **checkmate traps** (`claim_type == "mate"`):
           - **NEVER** put an alternative line or `"If White stops the mate with d4..."` in `script.caveat` after checkmate (`verify.py` rejects ANY non-empty `caveat` when the board ends in checkmate!).
           - ALWAYS use the **Pre-Climax Rewind Structure**: reach the branching position (e.g., after `4. Nf3 g5!!`), play the opponent's defensive try FIRST as a live animated beat (`"WHAT IF D4 ?"` with `moves: ["d4", "g4"]` synced to the voice), THEN start the next beat with `"Rewind one move."` (`rewind_plies: 2`) to physically slide both pieces back on a `wide` shot and play the blunder (`5. h3??`), and finally close the video on the dramatic `CHECKMATE` hero shot (`5...Bg3#`, `hover_mate: true`, `caveat: ""`)!
         - In **material-win traps** (e.g., Danish Gambit): deliver the first tactical blow (`QUEEN FOR FREE`), then `"Rewind one move."` (`rewind_plies: 2`) to show the opponent's best defensive try (`WHAT IF KING E7 ?`), and **STILL CRUSH THEM** (`QUEEN LOST AGAIN`)!
         - Only on **non-checkmate** traps where an early move-2 decline leads to a quiet equal game with no tactical punchline may you use a crisp 1-sentence `<= 2`-move `caveat` (e.g., `"If they decline with d3, just castle safely."`).
  5. **Beat 5 (48–58 s) — Interactive Climax + 1-Line "Why It's Mate" Payoff:**
     - For `claim_type == "mate"` traps: ask `"Mate in one. Can you see it? Queen to f7, and it's checkmate. Your bishop guards the queen, so his king can't take."` with `"hover_mate": true`, `"camera": "mate_low"`, and `{"text": "CHECKMATE", "color": "red", "slot": "board"}`. That 1-line post-mate explanation makes beginners feel smart and dramatically lifts saves & shares.
     - For material-winning opening traps: deliver the decisive blow with `"move_badges"`, a green `"slot": "board"` payoff banner (e.g., `QUEEN FOR FREE` / `ROOK FOR FREE`), and a 1-sentence honest `caveat` showing what happens if the opponent declines.
  6. **Beat 6 (58–63 s) — Clean 1-Line CTA (`cta`):** `"Save this trap for your next game, and follow for a new one every day."`

#### D. Semantic Caption Keywords (`keywords`)

- `yellow`: squares (`e5`, `f7`, `f3`), pieces (`Queen`, `knight`, `bishop`, `pawn`), hooks (`Free`, `Comment`, `trap`).
- `red`: danger/climax words (`check`, `mistake`, `blunder`, `mate`, `checkmate`, `fork`, `trapped`, `Double`, `panic`).
- `green`: winning material / payoff (`Free`, `win`, `rook`, `queen`, `Brilliant`, `guards`, `nothing`).

#### E. Chess-Accuracy & Camera Grammar Rules

- **NEVER put a King's square in `beat.highlight_red`** — the engine automatically highlights the king in crimson ONLY while legally in check (`[checking_move.t_end, next_move.t_start]`).
- **NEVER manually add red check arrows for played moves** — `python-chess` `board.checkers()` automatically draws accurate red check arrows for direct checks, discovered checks, and double checks.
- **6 Laws of Camera Grammar** (enforced automatically by `camera_director.py` + `web/scene.js`):
  1. Wide-by-default (`establish`, `1.0x`) on opening moves (`ply < 2`), mystery banners, rewinds, AND during the `"Mate in one. Can you see it?"` puzzle thinking window (anti-spoiler).
  2. Viewport-edge clamping (`|target_x| <= (8.4 - 8.2/Z)/2`) so empty dark void is never exposed, while still unlocking `1.34x` kingside/queenside `a`- and `h`-file tactical zooms.
  3. 5 deliberate shot types: `establish`, `sacrifice_focus` (`!!`/`??`, `1.44x`), `king_hunt` (checks/tactics, `1.34x`), `hover_mate` (triggered ONLY on answer reveal), `checkmate_hero` (`mate_low`, midpoint-centered on mating piece + fallen king, `pitch=24°`, `yaw=12°`, `dist=8.6`, `fov=42`).
  4. Shot-hold hysteresis merging (`|dx| < 0.7`, `|dz| < 0.7`, `|dZ| < 0.12`) for rock-steady framing.
  5. Active-piece safe-frame invariant keeping 100% of active move, arrow, and highlight squares inside the viewport.
  6. `1.10 s` quintic ease-in-out cinema dolly transitions with subtle `±1.5%` sinusoidal breathing during non-mate holds.

#### F. Half-Humor, Half-Real Mode (~1 in Every 6 Videos — `style: "humor"`)

Use this mode **ONLY** when `pick.py` assigns `"style": "humor"` (automatic every 6th video) or when the user explicitly requests a humorous video. **Never** run humor videos back-to-back — the power of humor is breaking the serious pattern once every 5–6 uploads.

**Core Philosophy (Inspired by `@HintChess`'s 8.1M-view deadpan hits, upgraded to ALWAYS teach):**
1. **Same Pro Template, Deadpan Coach Delivery:** Keep the EXACT same 11-point studio quality, single voice (`en-US-AndrewMultilingualNeural`), `61–66 s` runtime, move badges (`!!`/`??`), semantic captions, and live `rewind_to_ply` sidelines. The laugh comes from delivering an absurd opening or troll trap with **100% straight-faced grandmaster seriousness**.
2. **MUST Still Teach & Conclude With a Real Win:** Even if the opening shape or premise is hilarious, every humor video MUST teach a real chess principle (e.g., Greek Gift `Bxh7+`, central counterstrike `Nd4`, long-diagonal rook trap `Bxb7`, punishing early king walks) and end in a **verified checkmate (`hover_mate: true`) or decisive material advantage** (`win_queen`, `win_rook`, `win_piece`).
3. **Platform-Safe, Monetization-Safe Comedy:** Keep jokes cheeky, clever, and deadpan — zero explicit profanity that triggers TikTok/YouTube Shorts age-gating or demonetization. Use sly understatement instead:
   - *"Normally your knight goes to c3. Not today. Today it goes to d2, because we are building something."*
   - *"He pushes a pawn on the edge because he has no idea what he's looking at."*
   - *"Stockfish hates this move. Your opponent hates it even more."*
   - *"They think you're trolling. You are, and it's also mate in two."*
   - *"Your queen steps aside because she doesn't need to see this."*
4. **Curated Pool (`chess_videos/v2/traps/humor_library.json`) + Scouted Expansion Ideas:**
   - **In library today (8 verified traps):** `forbidden_rocket_opening` (symmetrical center shape -> Greek Gift `Bh6#`), `alien_gambit_caro_kann` (`6. Nxf7!!` -> `Qf7#`), `wayward_queen_troll_punish` (`5. g4? Nd4!` -> `Qf2#`), `bongcloud_punishment_mate` (`2. Ke2?` -> `Qxf2#`), `grob_attack_rook_trap` (`1. g4` -> `Bxb7` rook snatch), `monkeys_bum_mate` (`1. e4 g6 2. Bc4 Bg7 3. Qf3` -> `Qxh8`), `uno_reverse_queen_trap` (Scholar's Mate UNO reverse `Qb3? Nd4!`), `reverse_fools_mate_trap` (`2. f3 3. g4 Nxe4!!`).
   - **Additional scouted archetypes to build when expanding `humor_library.json`:** *The Cow Opening Counter-Trap* (`Ne2`/`Nd2` meme knights), *The "Don't Copy Me" Symmetrical Disaster*, *The Sodium Attack (`1. Na3`) Knight Fork*, *The Botez Gambit Bluff (Queen Sac Mate)*, *The Crab (`1. a4`/`h4`) Trap*, *The "Mouse Slip" Knight Sacrifice*.

**Reusable Humor Opening / Checkmate Generation Template:**
1. **Beat 1 (Hook, 0–3 s + `hook_moves`):** Deadpan absurd claim — *"This is the most unserious opening in chess, and it ends in checkmate."* or *"Stockfish calls move one the worst move in chess. Play it anyway."*
2. **Beat 2 (Setup + Deadpan Joke, 3–18 s):** Build the funny shape or provoke the troll move. Drop 1–2 dry lines narrating the opponent's confusion (*"He has no idea what he's looking at."*). Use `!?` or `??` badges.
3. **Beat 3 (Mystery / Comment Bait, 18–24 s):** Crisp `0.70 s` pause — *"Do you know what this ridiculous opening is called? Comment it below."* with `mystery` banner.
4. **Beat 4 (Live Rewind Sideline if >2 moves, 24–38 s):** Show what happens if the opponent refuses to fall for the meme — start with `"Rewind one move."` (or `"Reset to move four."`) + yellow move-specific banner (`WHAT IF KNIGHT F6 ?`) + live moves with a real tactical or positional punchline, then rewind back to the main trap if ending on checkmate. Never end the video on a quiet equal decline.
5. **Beat 5 (The Real Tactical Punchline, 38–58 s):** Deliver the brutal sacrifice / checkmate (`hover_mate: true`, `mate_low`, `CHECKMATE` banner) + 1-line real chess explanation (*"Funny opening, very real checkmate. Your bishop guards f2, so his king is trapped."*).
6. **Beat 6 (Clean CTA, 58–63 s):** `"Save this for your next blitz game, and follow for a new trap every day."`

---

### Step 3: Write Viral Post Metadata (`script.json["post"]`)

Every `script.json` MUST include a `post` object obeying these strict rules:

- **`tiktok_title`** (`5–90` chars, strictly `<= 90`): punchy curiosity hook without spoiling the final move.
- **`tiktok_description`**: hook + 1-line payoff + comment-bait question + `"Save it for your next game."` + 4–6 targeted hashtags. Clean punctuation, no em-dashes.
- **`youtube_title`** (**`5–100` chars, strictly counted and verified `<= 100`**): high-CTR curiosity gap + beginner keyword + trap/opening name + `#shorts`.
- **`youtube_description`**: opening name, key tactical idea, honest caveat if declined, comment question, and searchable tags.
- **`hashtags`**: 4–6 focused tags (e.g., `["#chess", "#chesstips", "#chessforbeginners", "#chesstraps", "#shorts"]`).

### Step 4: Verify Move Legality, Tactics, Punctuation & Dash Hygiene

Run before rendering:

```powershell
.\.venv\Scripts\python.exe -m chess_videos.v2.pipeline.verify --script <path\to\script.json>
```

- Exit code `0` means every SAN move, `rewind_plies` sideline, `hover_mate` checkmate claim, hyphen rule, and punctuation rule passed 100%.
- If it fails, inspect the JSON error list, fix `script.json`, and re-run `verify` until exit code `0`.

### Step 5: Render, Mix, Package & Mark Used

Run the full pipeline for each verified script:

```powershell
.\.venv\Scripts\python.exe -m chess_videos.v2.pipeline.run --script <path\to\script.json>
```

This automatically:
1. Re-verifies moves, tactics, punctuation, and dash hygiene.
2. Synthesizes locked single-voice Edge TTS `en-US-AndrewMultilingualNeural` (`+8%`) narration with automatic two-tier question pauses (`0.70 s` engagement / `1.50 s` puzzle) and word-level timestamps.
3. Compiles `timeline.json` (monotone sound-synced move alignment with `80 ms` anticipation lead, `40 ms` caption lead, anti-spoiler camera choreography, midpoint-centered `mate_low`, event-locked highlights & banners, held question captions, overflow-safe caption pills, badges, SFX cues) and runs `audit_timeline_sync` to fail fast on any audio-animation desync.
4. Generates procedural SFX and mixes `-14 LUFS` stereo AAC audio (`mixed.m4a`).
5. Renders deterministic `1080x1920 @ 60 fps` Three.js PBR video (`final.mp4`).
6. Writes `post.txt` and `post.json`, extracts the 3x2 `qa_sheet.jpg`, and records `trap_id` in `chess_videos/v2/traps/used.json`.

### Step 6: Visual QA Inspection (Mandatory)

For **every** rendered video, inspect `<output_dir>\qa_sheet.jpg` using `read_file`:
- Confirm the board fills the portrait frame cleanly with zero dark-void clipping and crisp white-piece contrast.
- Confirm semantic caption pills sit cleanly in the top safe zone (`y ≈ 11–14%`) with zero horizontal overflow and zero overlap with pieces.
- Confirm red highlights and tactical banners appear ONLY after their triggering move lands (never on empty squares or before the move).
- Confirm mystery banners (`THE [?][?][?] DEFENSE ?`), move badges (`!!`/`??`), red check geometry, and the midpoint-centered low-angle `CHECKMATE` shot (showing BOTH the mating piece AND the entire fallen red King) are razor-sharp.
- Confirm every rewind beat cleanly clears prior banners/highlights, pulls camera back to `wide`, animates every spoken move live in sync with the voice, and NEVER stacks captions or rewind animations on top of a `CHECKMATE` banner or fallen red King.
- Confirm `ffprobe` reports `1080x1920`, `60 fps`, and duration `>= 61.0 s` (`61–66 s` target).
- If anything looks off, refine `script.json` and re-run with `--no-mark-used`.

### Step 7: Report Deliverables

Present a concise summary with clickable `file:///` links to every `final.mp4`, `post.txt`, and `qa_sheet.jpg`, plus exact video durations and YouTube title character counts (`N/100`).

---

## Complete Valid `script.json` Example

Validated against `chess_videos/v2/pipeline/script_schema.py` and `chess_videos/v2/pipeline/verify.py`:

```json
{
  "trap_id": "damiano_defense",
  "theme": "steel_blue",
  "perspective": "white",
  "hook": "White opens e4, Black plays e5, and your knight jumps to f3.",
  "hook_moves": ["e4", "e5", "Nf3"],
  "beats": [
    {
      "say": "If he guards with f6, give him your knight right on e5. Free knight, he takes it, and that's the mistake.",
      "moves": ["f6", "Nxe5", "fxe5"],
      "arrows": [],
      "highlight_red": ["f6"],
      "move_badges": {"f6": "??", "Nxe5": "!!"},
      "banner": null,
      "camera": "zoom_center",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Do you know what this defense is called? Comment it below.",
      "moves": [],
      "arrows": [],
      "highlight_red": [],
      "banner": {
        "text": "THE DEFENSE ?",
        "color": "mystery",
        "slot": "board",
        "blanks": 7
      },
      "camera": "wide",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Queen to h5. Check. If he blocks with g6, you take e5 with check and win his rook in the corner.",
      "moves": ["Qh5+"],
      "arrows": [
        ["g7", "g6", "red", "g6"],
        ["h5", "e5", "yellow", "e5"],
        ["e5", "h8", "yellow", "rook"]
      ],
      "highlight_red": [],
      "banner": null,
      "camera": "zoom_kingside",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "So his king steps to e7. Take e5 with check, and he runs back to f7.",
      "moves": ["Ke7", "Qxe5+", "Kf7"],
      "arrows": [],
      "highlight_red": [],
      "banner": null,
      "camera": "zoom_kingside",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Bishop to c4. Check again. Most players under a thousand panic and run straight to g6.",
      "moves": ["Bc4+", "Kg6"],
      "arrows": [],
      "highlight_red": [],
      "banner": null,
      "camera": "wide",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Queen to f5. Check. He has only one square left on h6.",
      "moves": ["Qf5+", "Kh6"],
      "arrows": [],
      "highlight_red": [],
      "banner": null,
      "camera": "zoom_kingside",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Push d4, and your bishop gives discovered check. He blocks with g5.",
      "moves": ["d4+", "g5"],
      "arrows": [],
      "highlight_red": [],
      "banner": null,
      "camera": "wide",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Attack it with h4, and he guards it with his bishop on e7.",
      "moves": ["h4", "Be7"],
      "arrows": [],
      "highlight_red": [],
      "banner": null,
      "camera": "zoom_kingside",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Take on g5. Double check from your pawn and rook. His only move is g7.",
      "moves": ["hxg5+", "Kg7"],
      "arrows": [],
      "highlight_red": [],
      "banner": {
        "text": "DOUBLE CHECK",
        "color": "red",
        "slot": "board",
        "blanks": 0
      },
      "camera": "zoom_kingside",
      "rewind_plies": 0,
      "hover_mate": false
    },
    {
      "say": "Mate in one. Can you see it? Queen to f7, and it's checkmate. Your bishop guards the queen, so his king can't take.",
      "moves": ["Qf7#"],
      "arrows": [],
      "highlight_red": [],
      "banner": {
        "text": "CHECKMATE",
        "color": "red",
        "slot": "board",
        "blanks": 0
      },
      "camera": "mate_low",
      "rewind_plies": 0,
      "hover_mate": true,
      "question_pause_s": 1.5
    }
  ],
  "caveat": "",
  "cta": "Save this trap for your next game, and follow for a new one every day.",
  "keywords": {
    "yellow": ["e4", "e5", "f3", "f6", "h5", "g6", "e7", "f7", "c4", "f5", "h6", "d4", "g5", "h4", "g7", "Queen", "knight", "bishop", "pawn", "Comment"],
    "red": ["mistake", "check", "checkmate", "mate", "Double", "panic"],
    "green": ["Free", "win", "rook", "guards"]
  },
  "post": {
    "tiktok_title": "If He Guards His Pawn With f6, Give Him Your Knight",
    "tiktok_description": "If he guards his pawn with f6, sacrifice your knight on e5 and hunt his king across the whole board. Do you know what this defense is called? Comment it below! Save it for your next game. #chess #chesstips #chessforbeginners #chesstraps #learnchess",
    "youtube_title": "If They Play f6, Give Them Your Knight (Damiano's Defense Trap) #shorts",
    "youtube_description": "Learn the brutal Damiano's Defense knight sacrifice trap in 60 seconds.\n\nAfter 1.e4 e5 2.Nf3 f6??, sacrifice the knight with 3.Nxe5!! fxe5 4.Qh5+ and launch an unstoppable king hunt ending in checkmate on f7.\n\nDo you know what this defense is called? Comment below!\n\n#chess #chesstraps #chessforbeginners #chesstips #learnchess #shorts",
    "hashtags": [
      "#chess",
      "#chesstips",
      "#chessforbeginners",
      "#chesstraps",
      "#learnchess",
      "#shorts"
    ]
  }
}
```
