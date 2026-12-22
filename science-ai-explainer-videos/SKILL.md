---
name: science-ai-explainer-videos
description: >-
  Generate 1 or N paired, 3Blue1Brown-grade machine learning, AI, and math explainer videos
  (N >= 1 topics = 2N videos total: N 9:16 1080x1920 60fps Shorts slightly > 60s + N 16:9
  1920x1080 60fps Long deep dives naturally > 4 min) using the self-contained, VM-portable
  studio_v3 engine bundled inside this skill. Covers trendy high-CPM ML, AI, and math topic
  selection inspired by 3Blue1Brown, Veritasium, Welch Labs, @numeris421, @infinitesum0, and
  Ufolium (never copied), coupled manimgx simulations, smooth natural human-paced TTS + felt-piano
  score + 7 synced SFX (-16 LUFS), strict layout/WCAG contrast QA, 3-layer atmospheric A/B
  thumbnails + 3:4-safe covers, multi-line YouTube chapters .docx, a mandatory user review and
  selective re-render loop, and Google Drive upload ONLY after explicit user approval.
---

# Science & AI Explainer Videos (`science-ai-explainer-videos`)

A 100% standalone, VM-portable production studio for creating **1 or `N` paired machine learning, AI, and math explainer videos** (default `N = 1`; e.g., `N = 3` produces **6 videos total**: 3 Shorts + 3 Long deep dives) in one dated upload bundle (`<STAMP>_single video` for `N = 1`, `<STAMP>_<N>_videos` for `N > 1`).

All engine code, templates, and portable scripts live inside `<this-skill-dir>`:
- Engine: `<this-skill-dir>/studio_v3/` (set `PYTHONPATH="<this-skill-dir>"`)
- Config: `<this-skill-dir>/studio_config.yaml` (`tts_python: auto` for cross-OS portability)
- Packaging & Upload CLIs: `<this-skill-dir>/scripts/build_captions_docx.py`, `<this-skill-dir>/scripts/upload_gdrive.py`
- Setup & Dependencies: `<this-skill-dir>/SETUP.md`, `<this-skill-dir>/requirements.txt`

---

## Configurable Batch Count (`N >= 1`)

- Parse the requested topic count `N` from the user prompt (default `N = 1`).
- Each topic `i` in `01..0N` yields **one Short + one Long** (`2N` videos total).
- Capture one shared batch timestamp and label upfront:
  - `STAMP` = `YYYY-MM-DD_HH-MM`
  - `BUNDLE_LABEL` = `"single video"` if `N == 1` else `"${N}_videos"`
  - Output bundle directory: `<output_base_dir>/<STAMP>_<BUNDLE_LABEL>/`
  - Working project directory per topic: `<work_dir>/<slug>/{short,long,publishing}/`

---

## Step 1: Hot, Trendy & Famous Topic Selection (Machine Learning, AI & Math)

Select `N` fresh, rich, high-CPM topics in **machine learning, frontier AI, or mathematics**.

- **Inspiration Sources:** Study what makes high-view explainers on **3Blue1Brown, Veritasium, Welch Labs, `@numeris421`, `@infinitesum0`, and `Ufolium`** unforgettable — crisp paradoxes, visual-first geometry, tactile simulations, and counterintuitive reveals.
- **Strict Originality Rule:** **NEVER** copy scripts, narrations, or recreate existing videos verbatim. Always invent a fresh visual angle, original narrative arc, and custom coupled simulation (`hero_mechanic`) with a unified `color_map` shared across the Short, Long, equations, kinetic captions, and thumbnails.
- **4-Point Selection Gate** (every topic must pass all 4 before scripting):
  1. **Hot / Trendy / High-CPM Hook:** Active frontier AI/ML mechanisms or famous math paradoxes audiences click and share — never dry textbook homework.
  2. **3-Second Curiosity Paradox:** Pitchable in one concrete, jaw-dropping sentence that stops a non-expert from scrolling.
  3. **Visual-First `hero_mechanic`:** Driven by a continuously evolving geometric/mathematical object (`ValueTracker` + `always_redraw`), never static bullet slides.
  4. **Zero Duplication:** Never repeat a topic already generated in the user's output workspace.

Write `SOURCE_NOTES.md`, `short/script.yaml`, and `long/script.yaml` for each topic (`01_<slug>` .. `0N_<slug>`). Lint every script with `studio_v3.script.lint_script(...)` until **`0` errors** (zero filler openers, zero LaTeX in spoken `say`, zero AI em-dashes).

---

## Step 2: Paired 1080p @ 60 FPS Production (`studio_v3`)

> **Accessibility & Storytelling Mandate (A+ Standard):** Before writing any script, read [references/storytelling_ladder.md](./references/storytelling_ladder.md). Keep **high-CPM AI/math/physics topics** and **mathematically authentic animations**, while splitting language across the **4-Rung Analogy Ladder** (Veritasium *Concept-Before-Name* + 3Blue1Brown/Kurzgesagt/Vsauce intuition):
> - **Short (`61–75 s`) = ONE Visual Proof, Rungs 1 → 2 → 3 ONLY (Zero-Jargon Intuition):** Every spoken sentence and on-screen Short label must pass the **14-Year-Old Test** (zero math/ML/physics background required). Stick to **ONE** continuous visual metaphor from second 3 to second 60 (never cram two disconnected proofs or switch mathematical spaces mid-Short). Avoid BOTH advanced jargon (`dot product`, `ReLU`, `eigenvalue`, `polytope`, `autoencoder`, `Lorentz factor`) AND stealth high-school jargon (`chord`, `scale the axes`, `ellipse`, `radians`, `inverse tangent`, `sine`/`cosine`, `derivative`, `integral`, `vector`, `matrix`, `trilateration`). Resolve **all `short_jargon` warnings** before voicing.
> - **Long (`4–15+ min`) = Full 4-Rung Feynman Ladder (Zero Unexplained Shortcuts):** Open on Rungs 1–2 (`0` `cold_open_jargon` on beat 0), expose the common-sense misconception, build a physical toy sandbox first, and **never drop textbook theorem/unit shortcuts** (*"by the inscribed angle theorem"*, *"inverse tangent"*, *"radians"*, *"small-angle approximation"*) without visually explaining the trick in plain English first (`0` `unexplained_shortcut` warnings).
> - **Searchable YouTube Chapters:** Write every `unit.title` in `long/script.yaml` as a **literal, keyword-front-loaded search phrase** (e.g., `"Why GPS Drifts 7 Miles a Day Without Einstein"`, `"How Satellites Pinpoint Your Phone With Radio Clocks"`) so auto-generated `.docx` YouTube Chapters maximize Google Key Moments SEO & rewind retention.
> - **Mandatory Blank-Slate Beginner Self-Critic Gate (Before Voicing):** Audit every beat of BOTH scripts as a 14-year-old with zero background: *(1) Can they repeat the "aha!" in one sentence? (2) Does the Short stick to ONE proof? (3) Is every Long formula/unit visually earned?* Rewrite any failing beat BEFORE calling `synthesize_script`.

### Format 1 — Short (`9:16`, `1080x1920 @ 60 FPS`, slightly `> 60 s`)
- **Duration:** **`61–75 s`** (`>= 60.5 s` strictly enforced; `~140–220` spoken words depending on voice pace).
- **Zero-Jargon Storytelling:** Follow Rungs 1 → 2 → 3 from [references/storytelling_ladder.md](./references/storytelling_ladder.md). Keep visuals 100% mathematically real so experts admire them, while narration & on-screen labels speak plain everyday intuition so non-technical viewers stay to 100%+.
- **Dynamic Visual Variety (Ban Static Dashboards!):** *"One Visual Proof"* means ONE conceptual thread — **NEVER** keeping one static dashboard on screen and only updating box numbers or sliding a bar. Choreograph **at least 4 distinct visual compositions / camera zoom-ins / close-ups / full-canvas transformations** per 61–75s Short (e.g., Wide Hook → Dramatic Zoom Straight Onto Focal Object → Tactile Toy Close-Up → Full-Canvas Transformation → Climax Zoom-Out Payoff), taking inspiration from Long video scene variety.
- **Frame-0 Alive & Pacing:** First frame must already display moving hero geometry (never blank black). Every visual state changes at least every **`<= 2.5 s`** (`max_static_hold_s: 2.5`) using coupled `ValueTracker` / `always_redraw` motion.
- **Automatic Kinetic Captions:** Call `attach_shorts_captions(self, self.words, self.color_map)` in `short/scene.py` ONLY. Renders 1-line word-synced captions with `color_map` keyword highlighting at `y = 1390`, strictly clear of the bottom 22% mobile UI (`bottom: 1520`) and right action rail (`right_rail_x: 910`).
- **Sharp Binary Debate Ending:** Close with a crisp, opinion-splitting binary question tied directly to the paradox. **NEVER** use generic filler CTAs like *"leave your thoughts in the comments"*, *"let me know below"*, or *"subscribe for more"*.

### Format 2 — Long (`16:9`, `1920x1080 @ 60 FPS`, `> 4 min`)
- **Duration:** Naturally topic-driven **`4–15+ min`** (`240–1500 s` validated). Match runtime to the genuine depth of the idea (`5–7 min` for crisp visual proofs, `8–15+ min` for deep multi-act derivations). **NEVER pad a shorter topic to force 10 minutes.**
- **5-Act 3Blue1Brown Architecture:** Cold Open flash-forward + stakes -> Honest Contract -> Act 1 Safe Ground & Break -> Act 2 Toy Sandbox -> Act 3 Tension & Phase Transitions -> Act 4 `climax: true` Lock/Derivation -> Act 5 Double Callback + clean `1.5 s` `ClosingMotif`.
- **Zero Captions & Breathing Room:** Never attach burned-in captions to Long videos. Use brief `self.show_chapter_card(...)` transitions (no permanent colliding corner pills) and `pause_after_s: 0.6–1.0` after heavy conceptual leaps.
- **Clean Intellectual Ending:** Land on an enduring insight or callback. **NO** generic verbal subscribe/like/comment CTAs.

### Voice, Sound Design, Visuals & Automated QA Gates
1. **URGENT — Natural, Energetic, Smooth Human Voice & Spoken Rhythm (MANDATORY for Both Short & Long):**
   A robotic, overly relaxed, or choppy narrator ruins retention even when visuals are 10/10. Run `studio_v3.voice.synthesize_script(...)` on both `short/script.yaml` and `long/script.yaml`. The engine enforces **`base_speed: 1.08`** (alert, engaging teacher energy — never sleepy/relaxed), rate-only `pitch_hz = 0` with ultra-subtle `±1–1.5%` beat pacing, warm de-harshed/de-essed broadcast EQ (`145 Hz` warmth, `-2.8 kHz` / `-6.8 kHz` de-ess, `13.5 kHz` air roll-off, `alimiter=limit=0.95`), **automatic internal silence & hesitation tightening** (compressing awkward `95–220 ms` mid-phrase stalls down to `≤ 45 ms`, bloated comma pauses to `≤ 175 ms`, and sentence breaks to `≤ 250 ms` with `8 ms` raised-cosine crossfades), `25 ms` guard + `22 ms` raised-cosine fades, and continuous `-60 dBFS` studio room tone — plus Whisper alignment to produce `audio/narration_voice.wav`, `audio/words.json`, and `audio/beats.json`.
   - **Write for the Ear, Not the Eye:** Prefer crisp, energetic **10–18 word conversational sentences** with everyday contractions (*"it's"*, *"doesn't"*, *"that's"*) and forward momentum — never stiff essay clauses.
   - **Zero Unnecessary Commas After Short Openers (CRITICAL):** NEVER put a comma after a 1–3 word opener like *"In Seoul, planners..."*, *"In New York, closing..."*, or *"Now, the city..."* — Neural TTS turns those commas into jarring `300–500 ms` stalls! Rewrite smoothly as *"Seoul planners tore down..."*, *"New York closed Broadway..."*, *"Now the city opens..."*.
   - **Zero TTS-Breaking Punctuation:** In spoken `say:` lines, use only simple commas (only where a real breath belongs) and periods. **Avoid colons (`:`), semicolons (`;`), parentheticals (`(...)`), em-dashes, and hyphenated numbers/compounds (`thirty-eight` → `thirty eight`, `super-accurate` → `super accurate`)**.
   - **Spell Out Numbers, Units & Symbols as Spoken Words:** Write *"one thousand times"* (not *"1000x"*), *"fifteen million degrees"* (not *"15M °C"*), and *"ten billion"* (not *"10B"*).
   - **Mandatory Post-Synthesis Smoothness Audit:** After `synthesize_script`, inspect `words.json` for any unexpected mid-phrase gap `≥ 180 ms` (between non-punctuated words inside the same beat); rewrite and re-synthesize any awkward beat before rendering!
   - **Exact Audio & Sound Parity (Identical Across Both Skills):** Always use the exact bundled `studio_config.yaml` voice/audio settings (`provider: edge`, `voice_id: en-US-AndrewMultilingualNeural`, `base_speed: 1.08`, `whisper_model: small.en`, `sample_rate: 48000`, `aac_bitrate: "192k"`, `target_lufs: -16.0`, `music_db: -25.0`, `sfx_db: -23.5`) together with the exact bundled `studio_v3/voice.py` and `studio_v3/music.py`. Never substitute a different voice, EQ chain, music bed, or SFX set.
2. **Coupled Visuals (`StudioScene` + `studio_v3.visuals`):**
   Use `with self.beat("b1") as b:`, `b.at("phrase")`, `b.play(..., sfx="tick"|"whoosh"|"riser"|"thud"|"chime"|"clack"|"data_pulse")`, and coupled primitives (`glow`, `make_badge`, `PhasorChain`, `SplitDomainCodomain`, `DomainColorField`, `SpiralLattice`, `ParticleField`, `Surface3DOrbit`, `VectorFieldFlow`, `LiveCounter`, `MatrixHeatmap`, `ProbabilityBars`, `EquationMorph`, `FocusDimmer`, `ClosingMotif`).
   - **Auto-Sized Text Boxes (Both Short & Long):** Always build boxed text via `studio_v3.visuals.make_badge(...)` so the box automatically sizes around its text with clean padding — never hand-size a tight `RoundedRectangle` where text touches or spills past edges (`text_overflows_box` hard-fails QA).
   - **Zero Unintentional Overlaps (Including Frame 0):** Always call `self.clamp_to_frame(..., margin_px=48)` on badges, headers, and labels, and keep every element separated (`>= 5%` overlap hard-fails QA across every beat and Frame 0).
   - Enforce **WCAG contrast floors** against `#09132B`: **`>= 4.5:1`** for text/badges and **`>= 2.8:1`** for foreground shapes/diagrams (use lifted palette tokens or `studio_v3.contrast.ensure_contrast(...)`).
   - Define `render_hero_thumb(out_path: Path)` in both `scene.py` files for uncluttered transparent thumbnail art.
3. **Render, Master & QA:**
   Mixes the felt-piano/plucked dynamic score + 7 animation-synced SFX mastered to **`-16 LUFS`, `48 kHz` stereo `192k` AAC**:
   ```bash
   PYTHONPATH="<this-skill-dir>" python -m studio_v3.render --scene "<work_dir>/<slug>/short/scene.py" --format short --workers 4
   PYTHONPATH="<this-skill-dir>" python -m studio_v3.qa     --project "<work_dir>/<slug>/short"        --format short
   PYTHONPATH="<this-skill-dir>" python -m studio_v3.render --scene "<work_dir>/<slug>/long/scene.py"  --format long  --workers 4
   PYTHONPATH="<this-skill-dir>" python -m studio_v3.qa     --project "<work_dir>/<slug>/long"         --format long
   ```
   - `qa.py` **hard-fails** on `edge_clipped`, `text_overflows_box`, `text_overlap` (`>= 5%`), `low_contrast`, and Short `mobile_danger_zone` (including Frame 0). Fix and re-render until `qa.py` exits with `0` errors, and visually inspect every `out/review/sheet_*.png`.

### High-CTR Packaging & Bundle Assembly
1. Export transparent hero PNGs and compose **3-layer atmospheric A/B thumbnails (`1280x720`)** + **3:4-safe TikTok/Shorts covers (`1080x1920`, headline inside `y = 240..1680`)** via `studio_v3.thumbnails`. Visually inspect every PNG.
2. Author `captions.json` (high-CPM YouTube & TikTok titles `<= 100` chars, zero AI em-dashes) and `long_meta.json` (`tags`, pinned `first_comment`).
3. Package each topic into the shared dated bundle (generates multi-line YouTube interactive chapters `.docx`, validates `1080p @ 60/1 FPS` and durations, and populates `publishing/`):
   ```bash
   PYTHONPATH="<this-skill-dir>" python -m studio_v3.packaging \
     --base-dir "<output_base_dir>" \
     --stamp "<STAMP>" \
     --label "<BUNDLE_LABEL>" \
     --slug "01_<slug>" \
     --project "<work_dir>/<slug>"
   ```

---

## Step 3: Mandatory User Review & Selective Re-Render Loop

**Do NOT upload automatically.** Once all `N` pairs are rendered, QA-passed, and packaged:

1. Present the complete bundle to the user with clickable links to:
   - Every rendered Short and Long `.mp4` (with exact duration, resolution, and QA pass status)
   - Contact sheets (`out/review/sheet_*.png`)
   - Variant A & B thumbnails (`_thumb.png`, `_thumb_B.png`) and covers (`_cover.png`, `_cover_B.png`)
   - Proposed titles, chapters, and `.docx` / `.meta.json` packaging summary
2. Ask the user to review and either **approve** or share specific edits/comments.
3. **Selective Re-Render Rule:** If the user requests changes to specific video(s), apply the edits and **re-render ONLY the specific video(s) that received comments** (and re-run QA + re-package only the updated asset(s)). **NEVER** re-render untouched videos in the batch.
4. Repeat this review loop until the user **explicitly approves all videos**.

---

## Step 4: Google Drive Upload (ONLY After Explicit Approval)

Only after the user explicitly approves the final videos:

1. Ask the user for the target **Google Drive folder name/path** (or use the folder name they already provided).
2. Upload the entire approved dated bundle (`.mp4`, `.docx`, `_thumb.png`, `_cover.png`, `.meta.json`, and `publishing/`) using whichever backend is available:
   - **Option A — Antigravity Google Drive Plugin:** If the `gdrive` plugin is installed and signed in, upload the bundle folder directly to the target Drive folder.
   - **Option B — Bundled Portable CLI (`rclone` or Google Drive API):**
     First verify with `--dry-run`, then upload:
     ```bash
     python "<this-skill-dir>/scripts/upload_gdrive.py" --source "<bundle_dir>" --drive-folder "<target_drive_folder>" --dry-run
     python "<this-skill-dir>/scripts/upload_gdrive.py" --source "<bundle_dir>" --drive-folder "<target_drive_folder>"
     ```
3. Report the uploaded Drive destination, file count, and confirm completion.
