from __future__ import annotations

import argparse
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
import chess
import chess.engine
from chess_videos.v2.pipeline.script_schema import ScriptDoc

FORBIDDEN_UNICODE_DASH_RE = re.compile(r"[\u00AD\u2010\u2011\u2012\u2013\u2014\u2015\u2212\uFE58\uFE63\uFF0D]")
NON_WORD_HYPHEN_RE = re.compile(r"(?<![A-Za-z])-|-(?![A-Za-z])")
DOUBLE_PUNCT_RE = re.compile(r"\.\.|,,|!!|\?\?|\?!|!\?")
SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+[.,?!]")
MISSING_SPACE_AFTER_PUNCT_RE = re.compile(r"[.,?!][A-Za-z]|[,?!][0-9]")
SQUARE_START_RE = re.compile(r"^[a-h][1-8](?:\b|[.,?!])")
ALGEBRAIC_SQ_RE = re.compile(r"\b[a-h][1-8]\b")

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
}


@dataclass
class VerifyReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    final_fen: str = ""
    is_checkmate: bool = False
    material_balance_cp: int = 0
    stockfish_cp: int | None = None


def find_stockfish() -> Path | None:
    local = Path(__file__).resolve().parents[1] / "bin" / "stockfish.exe"
    if local.exists():
        return local
    found = shutil.which("stockfish")
    return Path(found) if found else None


def _material_cp(board: chess.Board, perspective: str) -> int:
    total = 0
    for pt, val in PIECE_VALUES.items():
        total += len(board.pieces(pt, chess.WHITE)) * val
        total -= len(board.pieces(pt, chess.BLACK)) * val
    return total if perspective == "white" else -total


def validate_text_hygiene(field_name: str, text: str) -> list[str]:
    """Validate forbidden dashes/hyphens and strict punctuation rules on spoken script text."""
    errs: list[str] = []
    s = text.strip()
    if not s:
        return errs

    if FORBIDDEN_UNICODE_DASH_RE.search(s):
        errs.append(f"{field_name}: contains forbidden Unicode dash (em-dash/en-dash/minus)")
    if "--" in s:
        errs.append(f"{field_name}: contains forbidden '--' dash sequence")
    if NON_WORD_HYPHEN_RE.search(s):
        errs.append(
            f"{field_name}: contains forbidden '-' not strictly inside a compound word (e.g. 'trade-off')"
        )

    for bad_ch in (":", ";", "+", "#"):
        if bad_ch in s:
            errs.append(f"{field_name}: contains forbidden spoken character '{bad_ch}' (use clean periods/commas)")

    if DOUBLE_PUNCT_RE.search(s):
        errs.append(f"{field_name}: contains double/repeated punctuation")
    if SPACE_BEFORE_PUNCT_RE.search(s):
        errs.append(f"{field_name}: contains space before punctuation")
    if MISSING_SPACE_AFTER_PUNCT_RE.search(s):
        errs.append(f"{field_name}: missing space after punctuation")
    if "  " in s:
        errs.append(f"{field_name}: contains repeated spaces")

    stripped_end = s.rstrip("\"'”’)")
    if not stripped_end or stripped_end[-1] not in ".?!":
        errs.append(f"{field_name}: must end with terminal punctuation ('.', '?', or '!')")

    sentences = re.split(r'(?<=[.?!]["\'”’)])\s+|(?<=[.?!])\s+', s)
    for sent in sentences:
        clean_sent = sent.lstrip("\"'“‘(")
        if not clean_sent:
            continue
        if clean_sent[0].isalpha() and not clean_sent[0].isupper() and not SQUARE_START_RE.match(clean_sent):
            errs.append(f"{field_name}: sentence must start with a capital letter ('{clean_sent[:24]}')")

    return errs


def validate_script_text(script: ScriptDoc) -> list[str]:
    """Validate all spoken narration fields of a ScriptDoc."""
    errors: list[str] = []
    errors.extend(validate_text_hygiene("hook", script.hook))
    for i, beat in enumerate(script.beats):
        errors.extend(validate_text_hygiene(f"beat_{i}.say", beat.say))
    if script.caveat.strip():
        errors.extend(validate_text_hygiene("caveat", script.caveat))
    if script.cta.strip():
        errors.extend(validate_text_hygiene("cta", script.cta))
    return errors


def verify_script_moves(script: ScriptDoc, use_stockfish: bool = True) -> VerifyReport:
    board = chess.Board()
    errors: list[str] = validate_script_text(script)

    for hm_idx, san in enumerate(script.hook_moves):
        try:
            mv = board.parse_san(san)
        except ValueError as exc:
            errors.append(f"Hook move {hm_idx}: illegal SAN '{san}' at FEN {board.fen()} ({exc})")
            return VerifyReport(ok=False, errors=errors, final_fen=board.fen())
        board.push(mv)

    for b_idx, beat in enumerate(script.beats):
        if board.is_checkmate() and beat.rewind_to_ply is None and beat.rewind_plies == 0:
            errors.append(
                f"Beat {b_idx}: board is already in checkmate from a prior beat; "
                "must set rewind_plies or rewind_to_ply before narrating another beat so animation is not stacked on checkmate"
            )
        if beat.rewind_to_ply is not None and beat.rewind_plies > 0:
            errors.append(f"Beat {b_idx}: cannot set both rewind_to_ply and rewind_plies")
        elif beat.rewind_to_ply is not None:
            if beat.rewind_to_ply >= len(board.move_stack):
                errors.append(
                    f"Beat {b_idx}: rewind_to_ply ({beat.rewind_to_ply}) must be < current ply ({len(board.move_stack)})"
                )
            else:
                while len(board.move_stack) > beat.rewind_to_ply:
                    board.pop()
        elif beat.rewind_plies:
            for _ in range(beat.rewind_plies):
                if not board.move_stack:
                    errors.append(f"Beat {b_idx}: rewind_plies exceeds move stack")
                    break
                board.pop()

        if not beat.moves:
            mentioned_sqs = {m.lower() for m in ALGEBRAIC_SQ_RE.findall(beat.say)}
            if len(mentioned_sqs) >= 3 or len(beat.arrows) >= 3:
                errors.append(
                    f"Beat {b_idx}: explains >2 moves/arrows ({len(mentioned_sqs)} squares, {len(beat.arrows)} arrows) "
                    "with moves=[]; rearrange the board using rewind_to_ply/rewind_plies and play the moves live"
                )

        played_sqs: set[str] = set()
        for m_idx, san in enumerate(beat.moves):
            try:
                mv = board.parse_san(san)
            except ValueError as exc:
                errors.append(f"Beat {b_idx}: illegal SAN '{san}' at FEN {board.fen()} ({exc})")
                return VerifyReport(ok=False, errors=errors, final_fen=board.fen())
            played_sqs.add(chess.square_name(mv.from_square).lower())
            played_sqs.add(chess.square_name(mv.to_square).lower())
            board.push(mv)
            if beat.hover_mate and m_idx == len(beat.moves) - 1 and not board.is_checkmate():
                errors.append(f"Beat {b_idx}: hover_mate=True but '{san}' is not checkmate")

        if beat.moves:
            mentioned_sqs = {m.lower() for m in ALGEBRAIC_SQ_RE.findall(beat.say)}
            unplayed_sqs = mentioned_sqs - played_sqs
            if len(unplayed_sqs) >= 3:
                errors.append(
                    f"Beat {b_idx}: describes {len(unplayed_sqs)} unplayed squares ({sorted(unplayed_sqs)}) "
                    "without showing them on the board; rearrange the board using rewind_to_ply/rewind_plies and play the sideline live"
                )

    if script.caveat.strip():
        if board.is_checkmate():
            errors.append(
                "caveat: cannot narrate a post-checkmate caveat while the screen is frozen on the fallen king and "
                "CHECKMATE banner; convert the alternative line into a live rewind beat (rewind_plies/rewind_to_ply + "
                "moves) BEFORE the checkmate climax (then rewind back to end on CHECKMATE) and set caveat=''"
            )
        caveat_sqs = {m.lower() for m in ALGEBRAIC_SQ_RE.findall(script.caveat)}
        if len(caveat_sqs) >= 3:
            errors.append(
                f"caveat: describes {len(caveat_sqs)} moves/squares (>2) without showing them on the board; "
                "convert this sideline into a beat using rewind_to_ply and live moves"
            )

    sf_cp: int | None = None
    if use_stockfish and not errors:
        sf_path = find_stockfish()
        if sf_path is not None and not board.is_checkmate():
            try:
                with chess.engine.SimpleEngine.popen_uci(str(sf_path)) as engine:
                    info = engine.analyse(board, chess.engine.Limit(depth=12))
                    pov = chess.WHITE if script.perspective == "white" else chess.BLACK
                    sf_cp = info["score"].pov(pov).score(mate_score=10000)
            except Exception as exc:
                errors.append(f"Stockfish error: {exc}")

    return VerifyReport(
        ok=len(errors) == 0,
        errors=errors,
        final_fen=board.fen(),
        is_checkmate=board.is_checkmate(),
        material_balance_cp=_material_cp(board, script.perspective),
        stockfish_cp=sf_cp,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", required=True, type=Path)
    parser.add_argument("--no-stockfish", action="store_true")
    args = parser.parse_args()
    doc = ScriptDoc(**json.loads(args.script.read_text(encoding="utf-8")))
    rep = verify_script_moves(doc, use_stockfish=not args.no_stockfish)
    print(json.dumps(rep.__dict__, indent=2))
    raise SystemExit(0 if rep.ok else 1)


if __name__ == "__main__":
    main()
