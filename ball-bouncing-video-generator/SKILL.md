---
name: ball-bouncing-video-generator
description: Scout original neon ball-race ideas, render configurable pairs of two-lane and multi-lane TikTok and YouTube Shorts videos, write platform metadata, revise videos from feedback, and deliver approved batches to Google Drive. Use for requests to generate or revise these ball-race video batches.
---

# Ball Bouncing Video Generator

Treat a requested count as a **pair count**. Default to one pair. For each pair, deliver one two-lane race and one three- or four-lane race. Three means six videos. An explicit request for just one clip or one lane count overrides the pairing default. For revisions and short demos, reuse the requested race without rescouting.

## Scout and select

1. Inspect recent or popular examples from [BONG](https://www.tiktok.com/@bongballs) and at least one similar creator. Useful discovery leads include Ball Battle Arena, Bouncicle and 27Balls. Record the direct post URL, premise, and public views when visible, with the date observed. If TikTok is inaccessible, use other public posts or indexed descriptions and say what you could verify. Public reach is an inspiration signal. It cannot establish that a particular formula explains performance.
2. Make each lane's advantage easy to explain and unusually strong in a different way. Recombine ideas with our own race rules, floor schedule, titles, visual identity, and finish. Preserve the bundled neon arena, starfield, impact effects and lower winner reveal. Compare combinations against prior batch manifests and known examples. Vary the actual rule combinations and progression, not just title, starting count, color, or winner. Avoid reusing a reference video's exact matchup.
3. Solve candidates before rendering. Use 5–12 shared floors with no lane-specific HP or start delay. Aim for a plausible surprise with an observable shift in the race. Each lane must finish within **0.30 seconds of the winner in the exported playback**, accounting for slow motion. Leave the race solver to determine the outcome. Read [rendering and metadata](references/rendering.md) for the engine, checks, and final copy.

Prefer high-view examples relative to the creator's recent posts. Record which idea each inspired and how the new version differs. If no batch history is available, avoid repeating the previous solo power-per-floor versus timed doubling race and the solo power-per-hit versus shrinking and growing crowds race. Use the same floor count across the batch, normally 10–12.

## Choose the batch before rendering

Use one significant digit for starting counts (1, 10, 50, 100, 500, 1,000, 70,000,000). Give every floor one significant digit of initial HP as well (500, 1,000, 10¹²). Use the same values for all lanes. Re-solve with round HP and the common period to balance timing. Keep live HP and computed counts accurate as play progresses. Lane order from the left is always blue, orange, green, pink. Use the first two, three or four.

Rotate multiplication, squaring, higher powers and Fibonacci as regular growth rules. Include power-based candidates during normal scouting and vary the trigger. Explain what changes and show the first few values for nonlinear rules. Choose readable progressions that leave room for a comeback. Use additive rules sparingly as a clear contrast. Reserve factorial-style progressions for special concepts after checking readability and pacing.

Prepare multiple solved alternatives for each slot. Run [candidate selection](references/rendering.md#candidate-selection) with recent batch manifests. Aim for blue to win about two thirds of races across batches. Choose among natural results. Never force a winner or change an individual lane's floor HP. Prefer a meaningful comeback or several lead changes and rotate the story. Check the preflight reports before spending time on exports. Keep winner and overtaking details private unless the user asks.

## Render and review

Use the bundled engine for **1080 × 1920, constant 60 fps, with audio**, typically **61–63 seconds**. Prioritize visual quality over file size. Verify every full export and inspect representative opening, late-race and result frames. Continue monitoring the renders until complete. Run at most two full renders concurrently by default when memory allows. Keep the engine cache for repeat renders. Reuse unchanged exports for copy edits.

Use the bundled engine with rail-to-rail movement. Check a solo ball's turns on both sides at normal speed, including after growth. Its visible edge should reach the inner neon rail without clipping. Preserve the floor impacts and close finish.

Create a writable batch folder outside the skill. Follow the [batch review procedure](references/rendering.md#batch-review) before presenting a batch and after edits. Keep each .preflight.json alongside its MP4. Keep temporary assets outside the folder containing approved deliverables.

Show the finished MP4s and their publishing copy to the user before any upload. Wait for explicit approval of the batch or its individual items. For feedback, revise only the named videos. Rerender only videos whose visuals or audio changed, verify affected files, and send those revisions back for review. A copy-only change needs updated publishing text. Keep approval for unaffected items and require fresh approval of each revised item. Repeat until all final items are approved.

## Deliver

After approval, use the user-provided Google Drive folder name, path or link. Ask for the destination only when it becomes necessary. Follow [Drive delivery](references/drive.md) to resolve the destination and verify the exact approved files. Report the Drive link or exact folder path and the verified count. Keep the local deliverables available if Drive access is unavailable.
