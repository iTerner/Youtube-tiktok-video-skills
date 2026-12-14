# Render and publish a race

## Run on a new machine

Extract the entire ball-bouncing-video-generator folder into the host's skills directory, or point the agent at its SKILL.md. From the skill folder run `python -m pip install -r scripts/requirements.txt` in a virtual environment. For continuity across machines, bring previous batch manifests separately and consult them during scouting. Web access is needed for fresh scouting and Drive authorization is specific to the host.

Copy the entire skill directory. Use Python 3.11 or later and put `ffprobe` on PATH. Install the engine's four Python dependencies from `scripts/requirements.txt`. The render uses the FFmpeg binary from `imageio-ffmpeg`; set its standard `IMAGEIO_FFMPEG_EXE` environment variable if the machine needs a system binary with libx264 and AAC support. The bundle needs no files from the originating repository.

Windows uses Impact, Arial and, if installed, Bahnschrift. Other machines use bundled DejaVu Sans and its included license. This preserves the neon graphics with slightly different typography. To use your own licensed Windows fonts on another machine, set `BALL_RACE_FONT_DIR` to the directory containing those font files.

The engine puts its reusable crowd cache under `scripts/engine/new_idea_video_type/output/.cache`. Use a writable copy of the skill on machines where the skills directory is read-only. Allow several hundred megabytes of scratch space per active render. Do not include the cache in transfer bundles or approved deliverables.

From the skill folder, install dependencies and run the plan check. Replace the sample paths with paths into the writable batch folder.

```text
python -m pip install -r scripts/requirements.txt
python scripts/check_race.py /path/to/my-race.toml --lanes 2
```

## Candidate selection

Put candidate TOMLs in a writable scratch folder with unique slug filenames and a single floor count. Use the same slug for the file and the race. Try several rule combinations per lane count. Keep the starting counts simple and change the shared HP curve or period to close the gaps. Retain a variety of outcomes.

```text
python scripts/select_races.py /path/to/candidates --pairs 1 --history /path/to/prior/manifest.json
```

Repeat --history oldest first or omit it on a fresh machine. This reads up to 12 recent races, including older batches with solver JSON. It skips repeated matchups, considers only races with lead changes, and favors the color that brings the running mix closer to two blue wins in three. This is a preference. If the pool is too small, solve new alternatives. Review the suggestions against scouting notes and recent videos. Copy selected TOMLs into the new batch folder and write the corresponding manifest entries. For a requested revision keep the original matchup and use check_race.py directly.

Every valid candidate gets a .preflight.json beside its TOML. Render and preview independently regenerate the report in the output directory before audio synthesis or frame drawing. A failed write stops the job. Use separate folders for partial tests, revisions and finals. Reports describe the whole planned race even during short test exports.

Times in lead_history include zero-based frames, playback seconds with slow motion, and race seconds. The first entry identifies the initial leader. Ties keep the previous leader. Progress is floors broken plus the fraction of current HP removed. The comeback section measures time trailing, maximum deficit and the last pass. A late comeback means the winner trailed for at least half the frames before finishing, fell at least half a floor behind and took the lead within five playback seconds of winning. These are editorial signals. Avoid claims about audience probabilities.

## Export

Then run the renderer from `scripts/engine`, using absolute source and destination paths so the invocation works from any checkout.

```text
python -m new_idea_video_type preview --file /path/to/my-race.toml --out /path/to/previews
python -m new_idea_video_type render --file /path/to/my-race.toml --out /path/to/deliverables
```

Return to the skill folder and verify the final deliverable plus the publishing copy.

```text
python scripts/check_race.py /path/to/my-race.toml --lanes 2 --video /path/to/deliverables/my-race.mp4 --publishing /path/to/deliverables/my-race.publish.json
```

For three or four lanes, pass `--lanes 3` or `--lanes 4`. Check final frames separately to catch clipping, unreadable labels and sudden motion that a file probe cannot detect. Keep the 60 fps master. When investigating reported lag, compare the same ten seconds at a lighter bitrate to isolate playback load from the animation.

## Author a fresh race

The included presets are known-good examples of schema and timing. Use them as references for the template and avoid repeating them in new batches. Work in a new sidecar TOML outside the skill. Use `natural_finish = true`, a positive `period_ms`, shared `[floors]` with `count` and `hp`, and one `[[lane]]` per racer. Omit `winner`, lane delays and lane-specific last-floor HP. `length` is the solver's end time in race seconds, while `slowmo` adds playback time.

```toml
title = ["1 BALL VS", "10,000 BALLS"]
chance = "SAME FLOOR HP IN BOTH LANES"
caption = "1 ball vs. 10,000. Which side gets through first?"
natural_finish = true
period_ms = 1895
length = 59.745
slowmo = 3.3

[floors]
count = 10
hp = [2, 4, 50, 500, 4000, 60000, 400000, 1000000, 20000000, 90000000]

[[lane]]
label = "BALL"
count = 1
color = "blue"
damage = "dmg 1 x2/hit"

[[lane]]
label = "BALLS"
count = 10000
color = "orange"
rule = "x2/floor"
```

Use integer starting HP values with one nonzero digit in every entry, including any final override. For 10¹² enter 1000000000000. Recheck each expanded value of a geometric schedule. Keep live damage exact. For example, `damage = "dmg fib/hit scale 50 from 2"` gives 50, 100, 150, 250, 400. For a rare factorial theme use explicit per-floor power tiers such as `dmg tiers 1,2,6,24,120,720,5040,40320,362880,3628800/floor` for ten floors. Label the theme clearly in the title as the badge only indicates changing power.

Regular power matchups can use `rule = "squared/12s"` (2 → 4 → 16 → 256 → 65,536) or `rule = "^3/18s"` (2 → 8 → 512 → 134,217,728). These raise the current count to a power at each tick. Use `/floor` for floor triggers. Start above one. Distinguish cubing from tripling in the title and caption. For floor-number powers, use explicit hit-power tiers such as `damage = "dmg tiers 1,8,27,64,125,216,343,512,729,1000/floor"` and name the sequence in the title. Check late frames and lengthen the interval or reduce the exponent if numbers overwhelm the race.

For new candidates, try different multipliers, growth triggers, starting numbers and shared HP progressions. The parser in `scripts/engine/new_idea_video_type/race/rules.py` is the authority for valid rules. Call `solve(race, period_ms)` in a Python probe from the engine directory and compare finish order, progress and gaps before spending time rendering. Use the solver’s `timeline.end_ms / 1000` as `length` (reported as `base_duration_s`). Slow motion can expand a 0.30-second race gap past the visual target. Require separate crossing frames, an on-screen spread of at most 0.30 seconds and evidence of meaningful changes in the middle. Rotate how the surprise happens across episodes.

## Batch review

Keep one manifest.json per batch with a batch name, a references array of dated source evidence and a races array. For each item supply a unique lowercase hyphenated slug and a rules array describing each lane. Keep all six files per slug beside the manifest. Preserve this manifest between revisions.

From the skill directory run `python scripts/batch.py /path/to/batch --pairs 3` for three pairs, replacing 3 with the requested count. This runs the export and copy checks on first review, records file hashes and marks changed items pending. It skips video decoding for publishing-only changes. For those edits update the TXT and publishing JSON together and keep the revised caption when rendering again. For a single requested clip outside a pair, use check_race.py and track review manually.

Show playable MP4s and all four publishing fields for each current revision. Only set an item's review field to `approved` when the user explicitly approves that revision and copy. Approval of a motion test alone never approves the full batch. Preserve old files outside the delivery set. Rerun the batch check after edits and present only revised items again.

## Publishing copy

Use the same slug for every file. Keep the race TOML, full MP4, pre-render `<slug>.preflight.json`, generated solver JSON, generated TikTok TXT caption, and `<slug>.publish.json` in the final set. The publishing JSON should contain these four keys. Use the same caption in its `tiktok_caption` and the generated TXT file, or update the TXT alongside metadata edits.

```json
{
  "youtube_title": "1 Ball Doubles Its Hit Power Every Bounce vs. 10,000 Balls. Who Wins?",
  "youtube_description": "One ball races a swarm of 10,000 through 10 shared floors.\nBlue doubles its hit power after every bounce.\nOrange doubles its count after every floor break.\nFirst through all 10 floors wins. Who are you backing?\n\n#BallRace #OddlySatisfying",
  "tiktok_cover_title": "1 BALL VS. 10,000",
  "tiktok_caption": "1 ball vs. 10,000. Blue doubles hit power every bounce. Orange doubles ball count every floor. Which side are you taking? #BallRace #PhysicsSimulation"
}
```

Start with the matchup or the strangest accurate rule. Distinguish count from hit power and say exactly when each changes. YouTube titles should be written separately, fit within 100 characters, and may end in “Who Wins?” if the matchup is already clear. Put relevant hashtags such as `#BallRace`, `#OddlySatisfying`, or `#PhysicsSimulation` in the description by default. A specific title hashtag is optional. Skip generic tags such as `#Viral` and `#FYP`. Write the YouTube description as a short setup, one rule per lane, and the win condition or a prediction question. On TikTok, use a short cover headline and a caption that starts with the premise and gives viewers a quick way to pick a side. Keep winning outcomes and final margins out of all public copy.
