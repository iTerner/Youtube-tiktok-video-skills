"""Script schema and viral/3b1b narrative linter for studio_v3."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import yaml

from studio_v3.config import StudioConfig

VALID_ROLES = frozenset({"hook", "setup", "question", "dig", "wall", "revelation", "climax", "payoff"})
_FILLER_RE = re.compile(
    r"^\s*(?:let'?s\s+(?:start|begin|talk\s+about)|in\s+this\s+video|"
    r"today\s+(?:we|i)\b|welcome\s+back|hello\s+everyone|hey\s+guys)\b",
    re.IGNORECASE,
)
_LATEX_RE = re.compile(r"\\(?:frac|sum|int|sqrt|alpha|beta|pi|zeta|cdot|times)\b|\$[^$]+\$")
_SHORT_JARGON_RE = re.compile(
    r"\b(?:"
    r"dot\s+products?|cross\s+products?|transposes?|relu|softmax|"
    r"eigenvalues?|eigenvectors?|jacobians?|hessians?|laplacians?|"
    r"hamiltonians?|lagrangians?|manifolds?|polytopes?|autoencoders?|"
    r"isomorphisms?|homotop(?:y|ies)|diffeomorphisms?|conformal|"
    r"backpropagation|stochastic|orthogonal(?:ity|ly)?|gram\s+matri(?:x|ces)|"
    r"analytic\s+continuation|tensors?|hilbert\s+spaces?|fourier\s+coefficients?|"
    r"chords?|scale\s+the\s+axes|ellipses?|radians?|inverse\s+tangent|"
    r"sines?|cosines?|tangents?|derivatives?|integrals?|logarithms?|"
    r"matrices|matrix|vectors?|asymptotes?|parabolas?|theorems?|axioms?|"
    r"converges?|diverges?|trilateration|lorentz\s+factor"
    r")\b",
    re.IGNORECASE,
)
_COLD_OPEN_JARGON_RE = re.compile(
    r"\b(?:"
    r"dot\s+products?|cross\s+products?|transposes?|relu|softmax|"
    r"eigenvalues?|eigenvectors?|jacobians?|hessians?|laplacians?|"
    r"hamiltonians?|lagrangians?|manifolds?|polytopes?|autoencoders?|"
    r"isomorphisms?|homotop(?:y|ies)|diffeomorphisms?|conformal|"
    r"backpropagation|stochastic|orthogonal(?:ity|ly)?|gram\s+matri(?:x|ces)|"
    r"analytic\s+continuation|tensors?|hilbert\s+spaces?|fourier\s+coefficients?|"
    r"lorentz\s+factor|inscribed\s+angle\s+theorem"
    r")\b",
    re.IGNORECASE,
)
_LONG_SHORTCUT_RE = re.compile(
    r"\b(?:"
    r"by\s+the\s+[a-z]+\s+(?:[a-z]+\s+)?theorem|"
    r"inverse\s+tangent|"
    r"small[\s-]angle\s+approximation|"
    r"by\s+induction"
    r")\b",
    re.IGNORECASE,
)


def find_jargon_terms(text: str, *, strict_short: bool = True) -> list[str]:
    """Return deduplicated technical jargon terms found in spoken narration."""
    pattern = _SHORT_JARGON_RE if strict_short else _COLD_OPEN_JARGON_RE
    seen: list[str] = []
    lower_seen: set[str] = set()
    for match in pattern.finditer(text or ""):
        term = " ".join(match.group(0).split())
        key = term.lower()
        if key not in lower_seen:
            lower_seen.add(key)
            seen.append(term)
    return seen


def find_theorem_shortcuts(text: str) -> list[str]:
    """Return unexplained textbook theorem/trig shortcuts that break zero-background flow."""
    seen: list[str] = []
    lower_seen: set[str] = set()
    for match in _LONG_SHORTCUT_RE.finditer(text or ""):
        term = " ".join(match.group(0).split())
        key = term.lower()
        if key not in lower_seen:
            lower_seen.add(key)
            seen.append(term)
    return seen


@dataclass(frozen=True)
class Beat:
    id: str
    unit_id: str
    unit_title: str
    role: str
    say: str
    climax: bool = False
    pause_after_s: float = 0.0
    hook_title: str = ""


@dataclass(frozen=True)
class Unit:
    id: str
    title: str
    beats: tuple[Beat, ...]


@dataclass(frozen=True)
class Script:
    title: str
    format: str
    hero_mechanic: str
    color_map: dict[str, str]
    units: tuple[Unit, ...]
    beats: tuple[Beat, ...] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "beats", tuple(b for u in self.units for b in u.beats))

    @property
    def word_count(self) -> int:
        return sum(len(b.say.split()) for b in self.beats)


@dataclass(frozen=True)
class LintIssue:
    code: str
    severity: str  # "error" | "warning"
    location: str
    detail: str


def load_script(path: Path) -> Script:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    units: list[Unit] = []
    for u in raw.get("units") or []:
        uid = str(u["id"])
        utitle = str(u.get("title") or uid)
        beats = tuple(
            Beat(
                id=str(b["id"]),
                unit_id=uid,
                unit_title=utitle,
                role=str(b.get("role", "dig")).lower(),
                say=" ".join(str(b.get("say", "")).split()),
                climax=bool(b.get("climax", False)),
                pause_after_s=float(b.get("pause_after_s", 0.0)),
                hook_title=str(b.get("hook_title", "")),
            )
            for b in (u.get("beats") or [])
        )
        units.append(Unit(id=uid, title=utitle, beats=beats))
    return Script(
        title=str(raw.get("title", "")).strip(),
        format=str(raw.get("format", "short")).strip().lower(),
        hero_mechanic=str(raw.get("hero_mechanic", "")).strip(),
        color_map={str(k): str(v) for k, v in (raw.get("color_map") or {}).items()},
        units=tuple(units),
    )


def lint_script(script: Script, cfg: StudioConfig) -> list[LintIssue]:
    issues: list[LintIssue] = []
    if script.format not in ("short", "long"):
        issues.append(LintIssue("bad_format", "error", "script", f"format must be short|long, got {script.format!r}"))
    if not script.hero_mechanic:
        issues.append(LintIssue("missing_hero_mechanic", "error", "script", "Declare hero_mechanic before scripting"))
    if not script.color_map:
        issues.append(LintIssue("missing_color_map", "warning", "script", "Declare shared color_map for visual tracking"))
    for concept, tok in script.color_map.items():
        if not tok.startswith("#") and tok not in cfg.palette:
            issues.append(LintIssue("bad_color_token", "error", f"color_map.{concept}", f"Unknown palette token {tok!r}"))
    if not script.beats:
        issues.append(LintIssue("empty_script", "error", "script", "Script has zero beats"))
        return issues

    seen_ids: set[str] = set()
    has_climax = False
    for idx, b in enumerate(script.beats):
        if b.id in seen_ids:
            issues.append(LintIssue("duplicate_beat_id", "error", b.id, "Duplicate beat id"))
        seen_ids.add(b.id)
        if b.role not in VALID_ROLES:
            issues.append(LintIssue("bad_role", "error", b.id, f"Invalid role {b.role!r}"))
        if not b.say:
            issues.append(LintIssue("empty_say", "error", b.id, "Beat narration cannot be empty"))
        if _LATEX_RE.search(b.say):
            issues.append(LintIssue("latex_in_speech", "error", b.id, "Spoken text must be plain words, not LaTeX"))
        if "—" in b.say or "--" in b.say:
            issues.append(LintIssue("ai_dash", "warning", b.id, "Avoid em-dashes in spoken script"))
        if b.climax or b.role == "climax":
            has_climax = True
        if idx == 0 and _FILLER_RE.search(b.say):
            issues.append(LintIssue("filler_opener", "error", b.id, "Open directly on paradox/stakes, never filler"))
        if script.format == "short":
            jargon = find_jargon_terms(b.say, strict_short=True)
            if jargon:
                joined = ", ".join(jargon)
                issues.append(
                    LintIssue(
                        "short_jargon",
                        "warning",
                        b.id,
                        f"Short narration uses technical/stealth jargon ({joined}); translate into plain everyday physical language (Rungs 1-3, 14-year-old test)",
                    )
                )
        elif script.format == "long":
            if idx == 0:
                cold_jargon = find_jargon_terms(b.say, strict_short=False)
                if cold_jargon:
                    joined = ", ".join(cold_jargon)
                    issues.append(
                        LintIssue(
                            "cold_open_jargon",
                            "warning",
                            b.id,
                            f"Long cold open uses technical jargon ({joined}); start on Rung 1-2 intuition before naming jargon",
                        )
                    )
            shortcuts = find_theorem_shortcuts(b.say)
            if shortcuts:
                joined = ", ".join(shortcuts)
                issues.append(
                    LintIssue(
                        "unexplained_shortcut",
                        "warning",
                        b.id,
                        f"Long narration invokes textbook shortcut ({joined}); replace with direct visual/physical intuition first",
                    )
                )

    if not has_climax:
        issues.append(LintIssue("missing_climax", "warning", "script", "Mark one climax beat for pre-climax audio breath"))
    if script.format == "short" and not (165 <= script.word_count <= 265):
        issues.append(LintIssue("short_word_count", "warning", "script", f"Short has {script.word_count} words (target 190-235 for 61-75s)"))
    if script.format == "long" and script.word_count < 600:
        issues.append(
            LintIssue(
                "long_word_count",
                "warning",
                "script",
                f"Long has {script.word_count} words; target natural topic-driven 4-15+ min (600-2800 words; never pad to 10 min)",
            )
        )
    return issues
