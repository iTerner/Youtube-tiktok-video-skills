"""Unit tests for studio_v3.script schema and viral/3b1b linter."""

from __future__ import annotations

from pathlib import Path
import pytest

from studio_v3.config import load_config
from studio_v3.script import Beat, LintIssue, Script, Unit, VALID_ROLES, lint_script, load_script


def _words(n: int, seed: str = "word") -> str:
    return " ".join(f"{seed}{i}" for i in range(n))


def test_valid_short_script_loads_and_passes_cleanly(tmp_path: Path):
    p = tmp_path / "valid_short.yaml"
    p.write_text(
        "title: Prime Spiral Paradox\n"
        "format: short\n"
        "hero_mechanic: Ulam spiral prime diagonals\n"
        "color_map:\n"
        "  prime: cyan\n"
        "  diagonal: gold\n"
        "  custom: '#123456'\n"
        "units:\n"
        "  - id: u1\n"
        "    title: Hook and Setup\n"
        "    beats:\n"
        "      - id: b1\n"
        "        role: hook\n"
        "        hook_title: Primes Form Straight Lines\n"
        f"        say: Primes look random until you bend the number line into a square spiral. {_words(50, 'setup')}\n"
        "      - id: b2\n"
        "        role: wall\n"
        "        pause_after_s: 0.4\n"
        f"        say: Random noise should scatter evenly, yet dense streaks slice straight across the grid. {_words(50, 'wall')}\n"
        "  - id: u2\n"
        "    title: Climax and Payoff\n"
        "    beats:\n"
        "      - id: b3\n"
        "        role: climax\n"
        "        climax: true\n"
        "        pause_after_s: 0.7\n"
        f"        say: Every diagonal ray traces a quadratic polynomial whose values dodge small prime factors. {_words(50, 'climax')}\n"
        "      - id: b4\n"
        "        role: payoff\n"
        f"        say: Coincidence or hidden algebraic law? {_words(20, 'payoff')}\n",
        encoding="utf-8",
    )
    script = load_script(p)
    issues = lint_script(script, load_config())

    assert issues == []
    assert script.title == "Prime Spiral Paradox"
    assert script.format == "short"
    assert script.hero_mechanic == "Ulam spiral prime diagonals"
    assert script.color_map == {"prime": "cyan", "diagonal": "gold", "custom": "#123456"}
    assert len(script.units) == 2
    assert len(script.beats) == 4
    assert script.beats[0].hook_title == "Primes Form Straight Lines"
    assert script.beats[1].pause_after_s == 0.4
    assert script.beats[2].pause_after_s == 0.7
    assert script.beats[2].climax is True
    assert 165 <= script.word_count <= 265


def test_valid_long_script_passes_word_count(tmp_path: Path):
    p = tmp_path / "valid_long.yaml"
    p.write_text(
        "title: Superposition Deep Dive\n"
        "format: long\n"
        "hero_mechanic: Coupled polytope and Gram matrix\n"
        "color_map:\n"
        "  feature: cyan\n"
        "  interference: coral\n"
        "units:\n"
        "  - id: u1\n"
        "    title: Act 1\n"
        "    beats:\n"
        "      - id: b1\n"
        "        role: hook\n"
        f"        say: One neuron fires for bridges, primes, and French history at once. {_words(350, 'act')}\n"
        "      - id: b2\n"
        "        role: climax\n"
        "        climax: true\n"
        "        pause_after_s: 0.9\n"
        f"        say: High dimensions pack exponentially many almost orthogonal directions. {_words(360, 'deep')}\n",
        encoding="utf-8",
    )
    script = load_script(p)
    issues = lint_script(script, load_config())
    assert issues == []
    assert script.word_count >= 700
    assert script.beats[1].pause_after_s == 0.9


@pytest.mark.parametrize(
    "opener",
    [
        "Today we are going to learn about prime spirals.",
        "Today we explore neural superposition.",
        "Let's start with a simple example.",
        "In this video you will see how polytopes work.",
        "Welcome back to another math deep dive.",
    ],
)
def test_linter_catches_filler_openers_on_beat_zero(tmp_path: Path, opener: str):
    p = tmp_path / "filler.yaml"
    p.write_text(
        "title: Filler Test\n"
        "format: short\n"
        "hero_mechanic: Polytope repulsion\n"
        "color_map:\n"
        "  prime: cyan\n"
        "units:\n"
        "  - id: u1\n"
        "    title: Hook\n"
        "    beats:\n"
        "      - id: b1\n"
        "        role: hook\n"
        f"        say: {opener} {_words(170)}\n"
        "      - id: b2\n"
        "        role: climax\n"
        "        climax: true\n"
        "        pause_after_s: 0.7\n"
        "        say: Quadratic polynomials align along straight diagonal rays.\n",
        encoding="utf-8",
    )
    script = load_script(p)
    issues = lint_script(script, load_config())
    filler_issues = [i for i in issues if i.code == "filler_opener"]
    assert len(filler_issues) == 1
    assert filler_issues[0].severity == "error"
    assert filler_issues[0].location == "b1"


def test_linter_catches_bad_color_token_and_missing_color_map():
    cfg = load_config()
    beat = Beat(id="b1", unit_id="u1", unit_title="U1", role="climax", say=_words(180), climax=True)
    unit = Unit(id="u1", title="U1", beats=(beat,))

    bad_color_script = Script(
        title="Bad Color",
        format="short",
        hero_mechanic="Spiral",
        color_map={"prime": "neon_magenta", "valid": "cyan", "hex_ok": "#FF00AA"},
        units=(unit,),
    )
    issues = lint_script(bad_color_script, cfg)
    bad_tok = [i for i in issues if i.code == "bad_color_token"]
    assert len(bad_tok) == 1
    assert bad_tok[0].severity == "error"
    assert bad_tok[0].location == "color_map.prime"

    no_color_script = Script(
        title="No Color",
        format="short",
        hero_mechanic="Spiral",
        color_map={},
        units=(unit,),
    )
    issues2 = lint_script(no_color_script, cfg)
    assert any(i.code == "missing_color_map" and i.severity == "warning" for i in issues2)


@pytest.mark.parametrize(
    "bad_say",
    [
        r"Compute \frac{1}{2} to see the decay.",
        r"The zeta function \zeta(s) has critical zeros.",
        "Every vector satisfies $x^2 + y^2 = 1$ on the unit circle.",
    ],
)
def test_linter_catches_latex_in_speech(bad_say: str):
    cfg = load_config()
    beat = Beat(id="b1", unit_id="u1", unit_title="U1", role="climax", say=f"{bad_say} {_words(170)}", climax=True)
    script = Script(
        title="LaTeX Test",
        format="short",
        hero_mechanic="Unit circle",
        color_map={"circle": "cyan"},
        units=(Unit(id="u1", title="U1", beats=(beat,)),),
    )
    issues = lint_script(script, cfg)
    latex_issues = [i for i in issues if i.code == "latex_in_speech"]
    assert len(latex_issues) == 1
    assert latex_issues[0].severity == "error"
    assert latex_issues[0].location == "b1"


def test_linter_catches_structural_and_style_issues():
    cfg = load_config()
    b1 = Beat(id="dup", unit_id="u1", unit_title="U1", role="invalid_role", say="Watch this — it breaks.")
    b2 = Beat(id="dup", unit_id="u1", unit_title="U1", role="dig", say="")
    b3 = Beat(id="b3", unit_id="u1", unit_title="U1", role="payoff", say="Wait -- double dash here.")
    script = Script(
        title="Broken",
        format="square",
        hero_mechanic="",
        color_map={"a": "cyan"},
        units=(Unit(id="u1", title="U1", beats=(b1, b2, b3)),),
    )
    issues = lint_script(script, cfg)
    by_code = {i.code: i for i in issues}

    assert by_code["bad_format"].severity == "error"
    assert by_code["missing_hero_mechanic"].severity == "error"
    assert by_code["duplicate_beat_id"].severity == "error"
    assert by_code["bad_role"].severity == "error"
    assert by_code["empty_say"].severity == "error"
    assert by_code["missing_climax"].severity == "warning"

    dash_issues = [i for i in issues if i.code == "ai_dash"]
    assert len(dash_issues) == 2
    assert all(i.severity == "warning" for i in dash_issues)


def test_linter_word_count_warnings_and_empty_script():
    cfg = load_config()

    empty_script = Script(
        title="Empty",
        format="short",
        hero_mechanic="None",
        color_map={"a": "cyan"},
        units=(),
    )
    empty_issues = lint_script(empty_script, cfg)
    assert any(i.code == "empty_script" and i.severity == "error" for i in empty_issues)

    short_too_short = Script(
        title="Too Short",
        format="short",
        hero_mechanic="Spiral",
        color_map={"a": "cyan"},
        units=(Unit(id="u1", title="U1", beats=(Beat("b1", "u1", "U1", "climax", _words(40), climax=True),)),),
    )
    assert any(i.code == "short_word_count" and i.severity == "warning" for i in lint_script(short_too_short, cfg))

    long_too_short = Script(
        title="Long Too Short",
        format="long",
        hero_mechanic="Spiral",
        color_map={"a": "cyan"},
        units=(Unit(id="u1", title="U1", beats=(Beat("b1", "u1", "U1", "climax", _words(200), climax=True),)),),
    )
    assert any(i.code == "long_word_count" and i.severity == "warning" for i in lint_script(long_too_short, cfg))


def test_valid_roles_constant():
    assert VALID_ROLES == frozenset({"hook", "setup", "question", "dig", "wall", "revelation", "climax", "payoff"})


def test_six_minute_long_script_passes_without_word_count_warning(tmp_path: Path):
    p = tmp_path / "six_min_long.yaml"
    p.write_text(
        "title: Tight Six Minute Proof\n"
        "format: long\n"
        "hero_mechanic: Animated geometric projection\n"
        "color_map:\n"
        "  feature: cyan\n"
        "units:\n"
        "  - id: u1\n"
        "    title: Mystery\n"
        "    beats:\n"
        f"      - id: b1\n        role: hook\n        say: Why does this happen? {_words(166, 'hook')}\n"
        f"      - id: b2\n        role: wall\n        say: {_words(170, 'wall')}\n"
        f"      - id: b3\n        role: climax\n        climax: true\n        say: {_words(170, 'climax')}\n"
        f"      - id: b4\n        role: payoff\n        say: {_words(170, 'payoff')}\n",
        encoding="utf-8",
    )
    script = load_script(p)
    assert script.word_count == 680
    issues = lint_script(script, load_config())
    assert not issues, f"Expected 0 warnings on a tight 5-6 min long script, got {issues}"


def test_short_and_cold_open_jargon_detection():
    cfg = load_config()
    jargon_short = Script(
        title="Jargon Short",
        format="short",
        hero_mechanic="Packing arrows",
        color_map={"a": "cyan"},
        units=(
            Unit(
                id="u1",
                title="U1",
                beats=(
                    Beat("b1", "u1", "U1", "hook", f"Zero dot product means no leak. {_words(90)}"),
                    Beat("b2", "u1", "U1", "climax", f"ReLU wipes noise in W transpose W polytopes. {_words(90)}", climax=True),
                ),
            ),
        ),
    )
    short_issues = [i for i in lint_script(jargon_short, cfg) if i.code == "short_jargon"]
    assert len(short_issues) == 2
    assert "dot product" in short_issues[0].detail.lower()
    assert "relu" in short_issues[1].detail.lower()

    # Long video: jargon in beat 0 warns (cold_open_jargon), jargon in later beat is allowed once earned!
    long_script = Script(
        title="Long Ladder",
        format="long",
        hero_mechanic="Packing arrows",
        color_map={"a": "cyan"},
        units=(
            Unit(
                id="u1",
                title="U1",
                beats=(
                    Beat("b1", "u1", "U1", "hook", f"Eigenvalues control orthogonal manifolds. {_words(320)}"),
                    Beat("b2", "u1", "U1", "climax", f"Now we name this overlap score the dot product and ReLU. {_words(320)}", climax=True),
                ),
            ),
        ),
    )
    long_issues = lint_script(long_script, cfg)
    cold_jargon = [i for i in long_issues if i.code == "cold_open_jargon"]
    assert len(cold_jargon) == 1 and cold_jargon[0].location == "b1"
    assert not any(i.code == "short_jargon" for i in long_issues)


def test_stealth_short_jargon_and_long_theorem_shortcuts():
    cfg = load_config()
    stealth_short = Script(
        title="Stealth Jargon Short",
        format="short",
        hero_mechanic="Expanding rings",
        color_map={"a": "cyan"},
        units=(
            Unit(
                id="u1",
                title="U1",
                beats=(
                    Beat("b1", "u1", "U1", "hook", f"Scale the axes so every chord steps in radians. {_words(90)}"),
                    Beat("b2", "u1", "U1", "climax", f"Trilateration uses vectors cleanly. {_words(90)}", climax=True),
                ),
            ),
        ),
    )
    short_issues = [i for i in lint_script(stealth_short, cfg) if i.code == "short_jargon"]
    assert len(short_issues) == 2
    assert "chord" in short_issues[0].detail.lower()
    assert "trilateration" in short_issues[1].detail.lower()

    shortcut_long = Script(
        title="Shortcut Long",
        format="long",
        hero_mechanic="Expanding rings",
        color_map={"a": "cyan"},
        units=(
            Unit(
                id="u1",
                title="How GPS Measures Time",
                beats=(
                    Beat("b1", "u1", "How GPS Measures Time", "hook", f"Every phone asks satellites for time. {_words(320)}"),
                    Beat("b2", "u1", "How GPS Measures Time", "climax", f"By the inscribed angle theorem and inverse tangent we finish. {_words(320)}", climax=True),
                ),
            ),
        ),
    )
    shortcut_issues = [i for i in lint_script(shortcut_long, cfg) if i.code == "unexplained_shortcut"]
    assert len(shortcut_issues) == 1
    assert "inscribed angle theorem" in shortcut_issues[0].detail.lower()
    assert "inverse tangent" in shortcut_issues[0].detail.lower()
