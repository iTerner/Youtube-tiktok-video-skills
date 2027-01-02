from __future__ import annotations

import argparse
import json
import random
from typing import Literal
from pathlib import Path
from chess_videos.v2.pipeline.script_schema import ThemeName, TrapEntry, VideoStyle

THEMES: list[ThemeName] = [
    "steel_blue",
    "olive_classic",
    "lavender_purple",
    "forest_wood",
    "walnut_terracotta",
]

HUMOR_CADENCE = 6
DEFAULT_LIBRARY = Path(__file__).resolve().parents[1] / "traps" / "library.json"
DEFAULT_HUMOR_LIBRARY = Path(__file__).resolve().parents[1] / "traps" / "humor_library.json"
DEFAULT_USED = Path(__file__).resolve().parents[1] / "traps" / "used.json"


def load_library(path: Path = DEFAULT_LIBRARY) -> list[TrapEntry]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [TrapEntry(**item) for item in raw]


def load_humor_library(path: Path = DEFAULT_HUMOR_LIBRARY) -> list[TrapEntry]:
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [TrapEntry(**item) for item in raw]


def load_used(path: Path = DEFAULT_USED) -> list[str]:
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8-sig")))


def pick_traps(
    count: int = 1,
    library_path: Path = DEFAULT_LIBRARY,
    used_path: Path = DEFAULT_USED,
    seed: int | None = None,
    style: Literal["auto", "serious", "humor"] = "auto",
    humor_library_path: Path = DEFAULT_HUMOR_LIBRARY,
    humor_cadence: int = HUMOR_CADENCE,
) -> list[dict]:
    rng = random.Random(seed)
    used = set(load_used(used_path))
    serious_pool = [t for t in load_library(library_path) if t.id not in used]
    humor_pool = [t for t in load_humor_library(humor_library_path) if t.id not in used]

    base_count = len(used)
    if style == "humor":
        if len(humor_pool) < count:
            raise ValueError(f"Only {len(humor_pool)} unused humor traps left, requested {count}")
    elif style == "serious":
        if len(serious_pool) < count:
            raise ValueError(f"Only {len(serious_pool)} unused traps left, requested {count}")
    else:
        planned_humor = sum(
            1
            for i in range(count)
            if humor_cadence > 0 and (base_count + i + 1) % humor_cadence == 0
        )
        usable_humor = min(planned_humor, len(humor_pool))
        needed_serious = count - usable_humor
        if len(serious_pool) < needed_serious:
            raise ValueError(f"Only {len(serious_pool)} unused traps left, requested {needed_serious}")

    chosen: list[tuple[TrapEntry, VideoStyle]] = []
    rem_serious = list(serious_pool)
    rem_humor = list(humor_pool)

    for i in range(count):
        want_humor = (
            style == "humor"
            or (
                style == "auto"
                and humor_cadence > 0
                and (base_count + i + 1) % humor_cadence == 0
                and len(rem_humor) > 0
            )
        )
        if want_humor:
            pool_to_use = rem_humor
            picked_style: VideoStyle = "humor"
        else:
            pool_to_use = rem_serious
            picked_style = "serious"

        weights = [t.popularity for t in pool_to_use]
        pick = rng.choices(pool_to_use, weights=weights, k=1)[0]
        chosen.append((pick, picked_style))
        pool_to_use.remove(pick)

    start_idx = base_count % len(THEMES)
    results = []
    for i, (trap, picked_style) in enumerate(chosen):
        theme = THEMES[(start_idx + i) % len(THEMES)]
        results.append({"trap": trap, "theme": theme, "style": picked_style})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Pick N unused chess traps")
    parser.add_argument("--count", "-n", type=int, default=1)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--style", choices=("auto", "serious", "humor"), default="auto")
    args = parser.parse_args()
    picks = pick_traps(count=args.count, seed=args.seed, style=args.style)
    out = [{"trap": p["trap"].model_dump(), "theme": p["theme"], "style": p["style"]} for p in picks]
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
