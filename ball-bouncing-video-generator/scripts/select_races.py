"""Choose a varied slate of solved races before spending time on frames."""
import argparse
import json
from pathlib import Path
import re

from check_race import plan, save_analysis


def matchup(data):
    return sorted([lane["count_increment"], lane["hit_power"]] for lane in data["settings"])


def history(paths):
    rows = []
    for path in paths:
        for row in json.loads(path.read_text(encoding="utf-8"))["races"]:
            if "winner" in row and "matchup" in row:
                rows.append(row)
                continue
            # Import earlier manifests when their solver reports are available.
            old = path.parent / (row["slug"] + ".json")
            if old.is_file():
                report = json.loads(old.read_text(encoding="utf-8"))
                lanes = report["lane"]
                winner = report["order"][0] - 1
                rows.append(dict(winner=lanes[winner].get("color") or
                                 ("blue", "orange", "green", "pink")[winner],
                                 matchup=sorted([x.get("rule", "unchanged"), x.get("damage", "dmg 1")]
                                                for x in lanes)))
    return rows[-12:]


def select(candidates, pairs, recent):
    if pairs < 1:
        raise ValueError("Pair count must be positive.")
    slate = []
    for _ in range(pairs):
        for two in (True, False):
            choices = [d for d in candidates if (d["lanes"] == 2) == two
                       and all(matchup(d) != row["matchup"] for row in recent + slate)
                       and d["comeback"]["final_overtake"] is not None]
            if not choices:
                raise ValueError(f"Need a fresh {'two-lane' if two else 'multi-lane'} "
                                 "candidate with a lead change. Check the rejected plans.")
            prior = (recent + slate)[-11:]
            blue = sum(row["winner"] == "blue" for row in prior)
            prefer_blue = blue < round((len(prior) + 1) * 2 / 3)

            def rank(d):
                change = d["comeback"]
                pattern = change["pattern"]
                varied = not prior or prior[-1].get("pattern") != pattern
                return ((d["winner"] == "blue") == prefer_blue, varied,
                        pattern in ("late comeback", "multiple lead changes"),
                        min(3, change["max_deficit_floors"]),
                        change["winner_trailing_pct"], -change["seconds_before_finish"])

            best = max(choices, key=rank)
            slate.append(dict(slug=best["race"], lanes=best["lanes"], winner=best["winner"],
                              pattern=best["comeback"]["pattern"], matchup=matchup(best),
                              playback_s=best["playback_s"], comeback=best["comeback"]))
    return slate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", type=Path, help="Dedicated directory of source TOMLs")
    parser.add_argument("--history", type=Path, action="append", default=[], help="Past manifest, oldest first")
    parser.add_argument("--pairs", type=int, default=1)
    args = parser.parse_args()
    plans = []
    try:
        for path in sorted(args.candidates.glob("*.toml")):
            try:
                if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", path.stem) or path.stem == "manifest":
                    raise ValueError("Use a lowercase hyphenated slug.")
                _, _, data = plan(path)
                save_analysis(path.parent, data)
                plans.append(data)
                print(path.stem, data["winner"], data["comeback"]["pattern"])
            except ValueError as exc:
                print(f"Rejected {path.name}: {exc}")
        if len({d["floors"] for d in plans}) > 1:
            raise ValueError("Use a common floor count for this pool.")
        slate = select(plans, args.pairs, history(args.history))
        print(json.dumps(slate, indent=2))
    except (OSError, KeyError, ValueError) as exc:
        parser.exit(1, f"Selection failed: {exc}\n")


if __name__ == "__main__":
    main()
