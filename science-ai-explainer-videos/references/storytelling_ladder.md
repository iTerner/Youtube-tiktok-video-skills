# Zero-Jargon Short & 4-Rung Analogy Ladder Playbook (A+ Standard)

Grounded in how **Veritasium** (Derek Muller's *Concept-Before-Name* & *Curse of Knowledge* research), **3Blue1Brown** (Grant Sanderson's *Inventing Math*), **Kurzgesagt**, and **Vsauce** make frontier AI, math, and physics **100% understandable to a smart 14-year-old with zero background** while keeping experts impressed.

---

## 1. The Core Split: Keep High-CPM Topics, Strip All Prerequisite Friction

Never dumb down the *topic* (keep frontier AI, physics, cryptography, and math). Split how the **Short** and **Long** climb the **4-Rung Analogy Ladder**:

```text
Rung 4 (The Peak): Formal Equations & Real Math Names    <-- LONG Acts 3-5 ONLY (visually earned!)
▲
Rung 3 (Structural Mirror): Exact Visual Geometry        <-- SHORT Climax + LONG Act 2-3
▲
Rung 2 (Physical Toy): Clocks, Mirrors, Circles, Arrows  <-- SHORT Setup + LONG Act 1-2
▲
Rung 1 (The Ground): Smart 14-Year-Old Everyday Reality  <-- SHORT Hook + LONG Cold Open
```

### A. Short (`61–75 s`) = **ONE Visual Proof, Rungs 1 → 2 → 3 ONLY**
1. **The 14-Year-Old Test:** Every spoken sentence and on-screen Short label must be immediately clear to someone with **zero** math, physics, or ML background.
2. **One Visual Proof Per Short — NOT One Static Dashboard (CRITICAL):** NEVER cram two different proofs or two different mathematical spaces (e.g., speed space AND position space) into a 65-second Short. At the same time, **never keep one static dashboard/layout on screen for the whole Short** just updating numbers in boxes or sliding a bar! Use **at least 4 distinct visual compositions, camera zoom-ins, close-ups, and full-canvas transformations** per Short (Wide Hook → Dramatic Zoom Straight Onto 1 Focal Object → Tactile Toy Close-Up → Full-Canvas Visual Transformation → Climax Zoom-Out Payoff), borrowing beat-by-beat visual variety from Long videos while staying on one conceptual thread.
3. **Zero Stealth High-School Jargon:** `studio_v3/script.py` flags BOTH advanced terms (`dot product`, `ReLU`, `eigenvalue`, `polytope`, `autoencoder`, `Lorentz factor`) AND stealth high-school/trig/calculus terms (`chord`, `scale the axes`, `ellipse`, `radian`, `inverse tangent`, `sine`, `cosine`, `derivative`, `integral`, `logarithm`, `vector`, `matrix`, `theorem`, `trilateration`) via `short_jargon`. Translate EVERY one into everyday physical words (*"straight bounce line"*, *"stretched oval"*, *"overlap"*, *"noise filter"*, *"measuring distance with expanding circles"*).
4. **URGENT — Natural, Energetic, Smooth Human Voice & Spoken Rhythm Mandate (Both Short & Long):**
   - **Write for the ear, not the eye:** Use crisp, energetic **10–18 word conversational sentences** with everyday contractions (*"it's"*, *"doesn't"*, *"that's"*) and forward-moving cadence — never sleepy, overly relaxed, or stiff textbook phrasing.
   - **No unnecessary commas after short 1–3 word openers (CRITICAL):** Never write *"In Seoul, planners..."* or *"Now, the city..."* — Neural TTS inserts jarring `300–500 ms` pauses after short opener commas. Write *"Seoul planners tore down..."* or *"Now the city opens..."* so sentences flow seamlessly.
   - **Zero TTS-breaking punctuation:** Use only minimal natural commas and periods. Avoid colons (`:`), semicolons (`;`), parentheticals (`(...)`), em-dashes, and hyphenated numbers/compounds (`thirty-eight` → `thirty eight`, `super-accurate` → `super accurate`) in `say:` lines.
   - **Spell out numbers, units & symbols as spoken words:** Write *"one thousand times"* (not *"1000x"*), *"fifteen million degrees"* (not *"15M °C"*), and *"ten billion"* (not *"10B"*).
   - **Audio Realism & Pause-Tightening Stack:** Engine enforces **`base_speed: 1.08`** (alert, energetic cadence), `pitch_hz = 0`, ultra-subtle `±1–1.5%` pacing, warm de-harshed/de-essed broadcast EQ (`145 Hz` warmth, `-2.8 kHz` / `-6.8 kHz` de-ess, `13.5 kHz` air roll-off, `alimiter=limit=0.95`), **automatic internal-silence tightening** (`≤ 45 ms` mid-phrase stalls, `≤ 175 ms` comma pauses, `≤ 250 ms` sentence breaks with `8 ms` raised-cosine crossfades), `25 ms` guard + `22 ms` raised-cosine fades, and continuous `-60 dBFS` studio room tone. Audit `words.json` after synthesis for any mid-phrase gap `≥ 180 ms`.
5. **Auto-Sized Boxes & Zero Unintentional Overlaps (Both Short & Long):** Build every boxed text label with `studio_v3.visuals.make_badge(...)` so the box always wraps the text with clean padding (`text_overflows_box` hard-fails QA), and verify zero unintentional overlaps (`>= 5%` overlap hard-fails QA) including Frame 0.

### B. Long (`4–15+ min`) = **Full 4-Rung Feynman Ladder (Zero Unexplained Shortcuts)**
1. **Cold Open + Act 1 (Rungs 1–2):** Zero cold-open jargon (`cold_open_jargon` check on beat 0). Start on everyday reality, voice the common-sense misconception, and watch it break.
2. **Act 2 (Rung 2 → 3):** Build a tactile physical toy (bouncing light beam, sliding blocks, expanding signal rings) so the viewer *feels* the rule before seeing a single symbol.
3. **Acts 3–4 (Rung 3 → 4, No Unexplained Theorem Shortcuts):**
   - **Never** drop `"by the inscribed angle theorem"`, `"inverse tangent"`, `"radians"`, `"small-angle approximation"`, or `"Lorentz factor"` as a black-box shortcut (`script.py` flags `unexplained_shortcut`).
   - Either explain the visual trick in **one plain sentence first** (e.g., *"Every time the light beam bounces diagonally, it has to travel farther than straight up and down — and since light's speed never changes, each tick takes longer"*), OR use the direct visual symmetry instead of a textbook name!
   - **Single-Space Continuity:** If switching coordinate spaces, dedicate an explicit visual bridge beat showing *what* changed and *why*.
4. **Act 5 (The Ripple):** Zoom back out to real-world stakes so the viewer can explain the idea to a friend over dinner.

---

## 2. Searchable YouTube Chapters Rule (SEO + Rewind Retention)
In `long/script.yaml`, every `unit.title` becomes an interactive **YouTube Chapter** in the `.docx` description (`00:00 ...`).
- Write **literal, keyword-front-loaded, search-friendly chapter titles** — NOT vague poetic titles!
  - *Weak (poetic):* `00:00 The Accidental Machine` · `06:30 Geometry Hiding Inside Physics`
  - *A+ (searchable Key Moments):* `00:00 Why GPS Drifts 7 Miles a Day Without Einstein` · `01:05 How Satellites Pinpoint Your Phone With Radio Clocks` · `02:20 Why Moving Clocks Tick Slower (Light Clock)` · `03:45 Why Gravity Makes Satellite Clocks Tick Faster`

---

## 3. Mandatory Step 1.5 — Blank-Slate Beginner Self-Critic Gate (Before Voicing!)
Before calling `synthesize_script`, read BOTH `short/script.yaml` and `long/script.yaml` as a **14-year-old with zero math/physics background** and verify all 4 checks:
1. **Repeat-Back Test:** Could a beginner repeat the Short's core "aha!" to a friend in one plain sentence?
2. **Single-Proof Test (Short):** Does the Short stick to **ONE** continuous visual proof with zero abrupt space jumps?
3. **Zero-Shortcut Test (Long):** Is every formula, unit, or theorem visually earned *before* it is named, with **0 `short_jargon`**, **0 `cold_open_jargon`**, and **0 `unexplained_shortcut`** linter warnings?
4. **Clean Ending & SEO Chapters Test:** Zero *"leave your thoughts"* / *"subscribe for more"* verbal outros, and searchable keyword-front-loaded `unit.title` chapters.
