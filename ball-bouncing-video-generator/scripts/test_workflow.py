"""Fast, offline workflow regression checks. No external upload or full render."""
import contextlib
from dataclasses import replace
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import batch
from check_race import plan, check_race
from select_races import select
from new_idea_video_type import encode
from new_idea_video_type.preflight import check_design, save_analysis
from new_idea_video_type.race.rules import RaceError


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paths = sorted((Path(__file__).parent / "engine/new_idea_video_type/presets").glob("*.toml"))
        self.plans = [plan(p) for p in self.paths]

    def test_starting_counts_and_fixed_color_order(self):
        race = self.plans[0][0]
        for n in (1, 4, 10, 50, 100, 500, 10000):
            check_design(replace(race, lanes=(replace(race.lanes[0], count=n), race.lanes[1])))
        for n in (17, 156, 206, 544, 1347):
            with self.assertRaisesRegex(RaceError, "significant"):
                check_design(replace(race, lanes=(replace(race.lanes[0], count=n), race.lanes[1])))
        four = tuple(replace(race.lanes[0], color=c) for c in ("blue","orange","green","pink"))
        check_design(replace(race, lanes=four))
        for i in range(4):
            with self.assertRaisesRegex(RaceError, "Order"):
                check_design(replace(race, lanes=four[:i]+(four[(i+1)%4],)+four[i+1:]))

    def test_power_growth_and_labels(self):
        from new_idea_video_type.race.rules import parse_count_rule, format_count_rule, DamageRule
        from new_idea_video_type.show.hud import formula_badge
        for text, expected, label in [
            ("squared/12s", [4,16,256,65536], "SQUARED EVERY 12 SEC"),
            ("^3/18s", [8,512,134217728], "CUBED EVERY 18 SEC"),
            ("^4/floor", [16,65536], "COUNT^4 EACH FLOOR"),
        ]:
            rule = parse_count_rule(text)
            self.assertEqual(parse_count_rule(format_count_rule(rule)), rule)
            self.assertEqual(formula_badge(rule, DamageRule()), label)
            value = 2
            for n in expected:
                value = rule.apply(value)
                self.assertEqual(value, n)
        self.assertEqual(parse_count_rule("^2/floor"), parse_count_rule("squared/floor"))
        with self.assertRaises(RaceError):
            parse_count_rule("^3/floor").apply(10**101)

    def test_round_floor_hp_and_live_fibonacci(self):
        from new_idea_video_type.race.rules import parse_damage_rule, CountRule
        from new_idea_video_type.show.hud import formula_badge
        race = self.plans[0][0]
        for hp in (500, 1000, 10**12):
            check_design(replace(race, floors=replace(race.floors, last=hp)))
        for floors in (replace(race.floors, last=481),
                       replace(race.floors, listed=(), start=10, factor=5, last=0)):
            with self.assertRaisesRegex(RaceError, "Floor"):
                check_design(replace(race, floors=floors))
        power = parse_damage_rule("dmg fib/hit scale 50 from 2")
        self.assertEqual([power.at(i) for i in range(5)], [50, 100, 150, 250, 400])
        self.assertEqual(formula_badge(CountRule(), power), "FIBONACCI / HIT")

    def test_report_precedes_audio_and_preview_and_detects_stale_metrics(self):
        race, _, data = self.plans[0]
        target = self.root / (race.name + ".preflight.json")
        for action, boundary in ((encode.render_race, "synth"), (encode.preview_race, "render_show_frame")):
            target.unlink(missing_ok=True)
            with patch.object(encode, boundary, side_effect=RuntimeError("stop before media")):
                with self.assertRaisesRegex(RuntimeError, "stop before media"):
                    action(race, self.root)
            self.assertEqual(json.loads(target.read_text(encoding="utf8")), data)
        self.assertGreater(data["comeback"]["winner_trailing_pct"], 50)
        self.assertEqual(data["comeback"]["final_overtake"]["leader"], data["winner"])
        self.assertLessEqual(data["finish_spread_s"], 0.30)
        self.assertAlmostEqual(data["frames"]/60, data["playback_s"], places=3)
        target.write_text("{}")
        with self.assertRaisesRegex(ValueError, "does not match"):
            check_race(self.paths[0], 2, verify_dir=self.root)

    def test_write_failure_stops_render(self):
        race = self.plans[0][0]
        (self.root / (race.name + ".preflight.json")).mkdir()
        with patch.object(encode, "synth") as audio:
            with self.assertRaises(OSError):
                encode.render_race(race, self.root)
            audio.assert_not_called()
        self.assertFalse(list(self.root.glob("*.mp4")))

    def test_selection_uses_history_and_rejects_repeats(self):
        a,b = (p[2] for p in self.plans)
        slate = select([a,b], 1, [])
        self.assertEqual([r["lanes"] for r in slate], [2,3])
        with self.assertRaises(ValueError):
            select([a,b], 1, slate)
        with self.assertRaises(ValueError):
            select([dict(a,comeback=dict(a["comeback"],final_overtake=None)),b], 1, [])
        other = dict(a, winner="orange", race="other",
                     settings=[dict(x,count_increment="+100/floor") for x in a["settings"]])
        self.assertEqual(select([other,a,b],1,[])[0]["winner"], "blue")
        self.assertEqual(select([a,other,b],1,[dict(winner="blue",matchup=[])])[0]["winner"], "orange")

    def test_stage_only_approved_current_reports(self):
        rows = []
        for path, (race, _, data) in zip(self.paths, self.plans):
            p = self.root / race.name
            shutil.copyfile(path, p.with_suffix(".toml"))
            save_analysis(self.root, data)
            p.with_suffix(".txt").write_text("Pick a side")
            p.with_suffix(".publish.json").write_text(json.dumps(dict(
                youtube_title="Race",youtube_description="Description",
                tiktok_cover_title="Race",tiktok_caption="Pick a side")))
            p.with_suffix(".mp4").write_bytes(b"fixture")
            p.with_suffix(".json").write_text("{}")
            rows.append(dict(slug=race.name))
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps(dict(races=rows)))
        stage = self.root / "delivery"
        with contextlib.redirect_stdout(io.StringIO()), patch.object(batch, "check_video"):
            batch.run(self.root, 1)
            with self.assertRaisesRegex(ValueError,"approval"):
                batch.run(self.root,1,stage)
            state = json.loads(manifest.read_text(encoding="utf8"))
            for row in state["races"]:
                row["review"] = "approved"
            manifest.write_text(json.dumps(state))
            batch.run(self.root,1,stage)
            self.assertEqual(len(list(stage.iterdir())),13)
            p.with_suffix(".preflight.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"approval"):
                batch.run(self.root,1,self.root/"retry")


if __name__ == "__main__":
    unittest.main()
