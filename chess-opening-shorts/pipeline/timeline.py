from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
import chess
from chess_videos.v2.pipeline.camera_director import plan_camera_shots
from chess_videos.v2.pipeline.script_schema import (
    ScriptDoc,
    TimelineBadge,
    TimelineBanner,
    TimelineCaption,
    TimelineDoc,
    TimelineMove,
    TimelineSfx,
)

SQUARE_RE = re.compile(r"^[a-h][1-8]$", re.IGNORECASE)
RED_DEFAULT = {"check", "checkmate", "mate", "mistake", "blunder", "attack", "trap", "weakest", "danger"}
GREEN_DEFAULT = {"free", "nothing", "discovered", "brilliant", "wins", "rook"}
YELLOW_DEFAULT = {"queen", "knight", "bishop", "king", "pawn", "gambit", "comment", "popular"}
CAPTURE_VERBS = {
    "take", "takes", "took", "taking",
    "capture", "captures", "captured", "capturing",
    "grab", "grabs", "grabbed", "grabbing",
    "snatch", "snatches", "snatched", "snatching",
    "smash", "smashes", "smashed",
    "trade", "trades", "traded",
    "recapture", "recaptures", "recaptured",
    "eat", "eats", "ate",
    "swallow", "swallows", "swallowed",
    "accept", "accepts", "accepted",
    "collect", "collects", "collected",
    "chop", "chops", "chopped",
    "gobble", "gobbles", "gobbled",
    "steal", "steals", "stole",
    "swipe", "swipes", "swiped",
}
PIECE_NAMES = {"n": "knight", "b": "bishop", "q": "queen", "r": "rook", "k": "king", "p": "pawn"}

# Audio-to-animation anticipation constants:
# Starting a 0.24s glide 0.08s ahead of the spoken square/verb makes the piece
# land and fire its wood-clack SFX at +0.16s (right on the vocal peak), while
# leading captions by 0.04s eliminates perceived text-appearance lag.
MOVE_AUDIO_LEAD_S = 0.08
MOVE_DURATION_S = 0.24
CAPTURE_SFX_OFFSET_S = 0.19
MIN_MOVE_GAP_S = 0.08
CAPTION_LEAD_S = 0.04


def _find_move_word_time(
    seg_words: list[dict],
    to_sq: str,
    piece_char: str,
    is_capture: bool,
    min_t: float,
    fallback_t: float,
    max_t: float | None = None,
) -> float:
    candidates = [
        (re.sub(r"[^a-zA-Z0-9]", "", w["w"]).lower(), float(w["s"]))
        for w in seg_words
        if float(w["s"]) >= min_t - 0.15 and (max_t is None or float(w["s"]) <= max_t + 0.15)
    ]
    target_sq = to_sq.lower()
    for clean, s in candidates:
        if clean == target_sq:
            return max(min_t, min(max_t, s) if max_t is not None else s)
    if is_capture:
        for clean, s in candidates:
            if clean in CAPTURE_VERBS:
                return max(min_t, min(max_t, s) if max_t is not None else s)
    piece_name = PIECE_NAMES.get(piece_char.lower())
    if piece_name:
        for clean, s in candidates:
            if clean == piece_name:
                return max(min_t, min(max_t, s) if max_t is not None else s)
    return max(min_t, fallback_t)


NEGATION_CUES = {"not", "dont", "never", "instead", "without", "avoid", "skip"}
RECAPTURE_VERBS = {"recapture", "recaptures", "recaptured", "recapturing"}


def _align_beat_moves_to_words(
    move_specs: list[tuple[str, str, bool]],
    seg_words: list[dict],
    window_start: float,
    window_end: float,
) -> list[float]:
    """Two-pass monotone alignment of beat moves (to_sq, piece_char, is_capture) to spoken words.

    Pass 1 anchors every move whose destination square is explicitly spoken in monotone order,
    skipping counterfactual/negated square mentions and preventing an earlier capture from
    stealing a later same-square recapture's destination square.
    Pass 2 searches unanchored moves strictly inside the time/word window bounded by their
    surrounding anchors so an early move can NEVER steal a later move's capture verb or
    cascade-push subsequent moves out of their beat.
    """
    n = len(move_specs)
    if n == 0:
        return []

    tokens = [
        (idx, re.sub(r"[^a-zA-Z0-9]", "", str(w["w"])).lower(), float(w["s"]))
        for idx, w in enumerate(seg_words)
    ]
    step = MOVE_DURATION_S + MIN_MOVE_GAP_S
    span = max(0.35, window_end - window_start)

    # Pass 1: Hard square anchors in monotone word-index & time order
    anchors: list[tuple[int, float] | None] = [None] * n
    last_w_idx = -1
    last_s = window_start - 0.15
    for i, (to_sq, _piece, is_cap) in enumerate(move_specs):
        target_sq = to_sq.lower()
        min_anchor_s = window_start - 0.15 if last_w_idx < 0 else max(window_start - 0.15, last_s + 0.18)
        matching = [
            (idx, s)
            for idx, clean, s in tokens
            if idx > last_w_idx and s >= min_anchor_s and clean == target_sq
        ]
        if not matching:
            continue

        # Skip counterfactual/negated square mentions (e.g. "instead of c4, ... to c4")
        # when a non-negated occurrence of the same square exists later.
        chosen_occ: tuple[int, float] | None = None
        for occ_pos, (idx, s) in enumerate(matching):
            pre_words = {tokens[k][1] for k in range(max(0, idx - 3), idx)}
            if (pre_words & NEGATION_CUES) and occ_pos < len(matching) - 1:
                continue
            chosen_occ = (idx, s)
            break
        if chosen_occ is None:
            chosen_occ = matching[0]

        idx, s = chosen_occ
        later_same_sq = [j for j in range(i + 1, n) if move_specs[j][0].lower() == target_sq]
        if later_same_sq and len(matching) <= len(later_same_sq):
            # Fewer spoken square occurrences than moves targeting this square:
            # defer the anchor to the later move if assigning it to move i would
            # overflow remaining moves OR an earlier capture verb belongs to move i
            # while the local context before this square matches a later move.
            rem_after = (n - 1) - i
            overflows_budget = s > (window_end - 0.12 - step * rem_after)
            local_ctx = {tokens[k][1] for k in range(max(0, idx - 4), idx)}
            later_pieces = {
                PIECE_NAMES.get(move_specs[j][1].lower(), "")
                for j in later_same_sq
                if PIECE_NAMES.get(move_specs[j][1].lower())
            }
            has_earlier_cap = is_cap and any(
                c_idx > last_w_idx and c_idx < idx - 2 and c_s <= s - 0.35 and c_clean in CAPTURE_VERBS
                for c_idx, c_clean, c_s in tokens
            )
            local_fits_later = bool((local_ctx & RECAPTURE_VERBS) or (local_ctx & later_pieces))
            if overflows_budget or (has_earlier_cap and local_fits_later):
                continue

        anchors[i] = (idx, s)
        last_w_idx = idx
        last_s = s

    # Pass 2: Resolve all moves left-to-right within anchor-bounded windows
    results: list[float] = []
    cur_min_t = window_start
    cur_min_w_idx = -1

    for i, (to_sq, piece_char, is_cap) in enumerate(move_specs):
        if anchors[i] is not None:
            w_idx, s = anchors[i]  # type: ignore[misc]
            chosen = max(cur_min_t, s)
            cur_min_w_idx = max(cur_min_w_idx, w_idx)
        else:
            next_anchor_idx: int | None = None
            for j in range(i + 1, n):
                if anchors[j] is not None:
                    next_anchor_idx = j
                    break

            if next_anchor_idx is not None:
                r_w_idx, r_s = anchors[next_anchor_idx]  # type: ignore[misc]
                unanchored_count = next_anchor_idx - i
                max_t = max(cur_min_t, r_s - step * unanchored_count)
                max_w_idx = r_w_idx - 1
                fallback_t = cur_min_t + (max_t - cur_min_t) / (unanchored_count + 1)
            else:
                rem_after = (n - 1) - i
                max_t = max(cur_min_t, window_end - 0.12 - step * rem_after)
                max_w_idx = len(tokens) - 1
                if not tokens:
                    fallback_t = max(cur_min_t, window_start + (i / max(1, n)) * span)
                else:
                    fallback_t = cur_min_t + max(0.0, (max_t - cur_min_t) / (rem_after + 2))

            window_tokens = [
                (idx, clean, s)
                for idx, clean, s in tokens
                if cur_min_w_idx < idx <= max_w_idx and (cur_min_t - 0.15) <= s <= (max_t + 0.15)
            ]

            matched: tuple[int, float] | None = None
            if is_cap:
                for idx, clean, s in window_tokens:
                    if clean in CAPTURE_VERBS:
                        matched = (idx, s)
                        break
            if matched is None:
                piece_name = PIECE_NAMES.get(piece_char.lower())
                if piece_name:
                    for idx, clean, s in window_tokens:
                        if clean == piece_name:
                            matched = (idx, s)
                            break

            if matched is not None:
                w_idx, s = matched
                chosen = max(cur_min_t, min(max_t + 0.08, s))
                cur_min_w_idx = max(cur_min_w_idx, w_idx)
            else:
                chosen = max(cur_min_t, fallback_t)

        results.append(chosen)
        cur_min_t = max(cur_min_t, chosen - MOVE_AUDIO_LEAD_S) + step

    return results


def _find_arrow_word_time(
    seg_words: list[dict],
    to_sq: str,
    trigger_word: str | None,
    min_t: float,
    fallback_t: float,
) -> float:
    candidates = [
        (
            re.sub(r"[^a-zA-Z0-9]", "", w["w"]).lower(),
            w["w"].strip(".,!?;:\"'()").lower().split("-")[0],
            float(w["s"]),
        )
        for w in seg_words
        if float(w["s"]) >= min_t - 1e-6
    ]
    if trigger_word:
        trig_clean = re.sub(r"[^a-zA-Z0-9]", "", trigger_word).lower()
        trig_raw = trigger_word.strip(".,!?;:\"'()").lower()
        for clean, head, s in candidates:
            if clean == trig_clean or head == trig_raw:
                return max(min_t, s)
        for clean, _head, s in candidates:
            if trig_clean and clean.startswith(trig_clean):
                return max(min_t, s)
    else:
        target_sq = to_sq.lower()
        for clean, _head, s in candidates:
            if clean == target_sq:
                return max(min_t, s)
    return max(min_t, fallback_t)


def _word_color(raw: str, keywords: dict[str, list[str]]) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]", "", raw).lower()
    if not clean:
        return "black"
    if clean in {k.lower() for k in keywords.get("red", [])} or clean in RED_DEFAULT:
        return "red"
    if clean in {k.lower() for k in keywords.get("green", [])} or clean in GREEN_DEFAULT:
        return "green"
    if SQUARE_RE.match(clean) or clean in {k.lower() for k in keywords.get("yellow", [])} or clean in YELLOW_DEFAULT:
        return "yellow"
    return "black"


def _group_captions(words: list[dict], keywords: dict[str, list[str]]) -> list[TimelineCaption]:
    captions: list[TimelineCaption] = []
    i = 0
    n = len(words)
    while i < n:
        group = [words[i]]
        j = i
        char_len = len(words[i]["w"])
        while len(group) < 3:
            curr = words[j]
            if curr["w"].endswith((".", "?", "!")):
                break
            if j + 1 >= n:
                break
            nxt = words[j + 1]
            curr_seg = curr.get("seg_id")
            nxt_seg = nxt.get("seg_id")
            if (curr_seg is not None or nxt_seg is not None) and curr_seg != nxt_seg:
                break
            if float(nxt["s"]) - float(curr["e"]) >= 0.22:
                break
            # Avoid stranding a single-word '?' orphan (e.g. "Can you see" / "it?")
            # during a >=0.55s question thinking pause; split 2+2 ("Can you" / "see it?") instead.
            if (
                len(group) == 2
                and j + 2 < n
                and not nxt["w"].rstrip("\"'”’)").endswith((".", "?", "!"))
                and words[j + 2]["w"].rstrip("\"'”’)").endswith("?")
                and float(words[j + 2]["s"]) - float(nxt["e"]) < 0.22
                and len(nxt["w"]) + 1 + len(words[j + 2]["w"]) <= 20
                and (j + 3 >= n or float(words[j + 3]["s"]) - float(words[j + 2]["e"]) >= 0.55)
            ):
                break
            next_len = char_len + 1 + len(nxt["w"])
            if next_len > 20:
                break
            j += 1
            group.append(nxt)
            char_len = next_len

        raw_start = max(0.0, float(group[0]["s"]) - CAPTION_LEAD_S)
        if captions:
            raw_start = max(raw_start, captions[-1].t_end)
        t_start = round(raw_start, 3)
        last_e = float(group[-1]["e"])
        ends_question = group[-1]["w"].rstrip("\"'”’)").endswith("?")
        ends_sentence = group[-1]["w"].rstrip("\"'”’)").endswith((".", "!"))
        t_end = round(last_e + 0.08, 3)
        next_idx = j + 1
        if next_idx < n:
            next_start = round(max(0.0, float(words[next_idx]["s"]) - CAPTION_LEAD_S), 3)
            gap = float(words[next_idx]["s"]) - last_e
            if ends_question and gap >= 0.55:
                t_end = round(min(last_e + 1.15, next_start - 0.08), 3)
            elif ends_sentence and gap >= 0.50:
                t_end = round(min(last_e + 0.90, next_start - 0.08), 3)
            else:
                t_end = min(t_end, next_start)
            if t_end < t_start:
                t_end = round(max(t_start, last_e), 3)
        elif ends_question:
            t_end = round(last_e + 1.15, 3)

        captions.append(
            TimelineCaption(
                t_start=t_start,
                t_end=t_end,
                words=[{"text": w["w"], "color": _word_color(w["w"], keywords)} for w in group],
            )
        )
        i = next_idx
    return captions


REWIND_TRIGGER_WORDS = {"rewind", "reset", "undo"}


def _find_rewind_cue_time(seg_words: list[dict], t0: float, prev_move_end: float) -> float:
    base = max(t0, prev_move_end + 0.04) if prev_move_end >= 0.0 else t0
    for w in seg_words:
        clean = re.sub(r"[^a-zA-Z0-9]", "", str(w["w"])).lower()
        if clean in REWIND_TRIGGER_WORDS:
            s = float(w["s"])
            if s > base + 0.25:
                return round(max(base, s - 0.05), 3)
            return round(base, 3)
    return round(base, 3)


def _clamp_prior_overlays_before_rewind(
    t_r0: float,
    banners_out: list[TimelineBanner],
    badges_out: list[TimelineBadge],
    red_out: list[dict],
    arrows_out: list[dict],
) -> None:
    cut = round(t_r0 - 0.06, 3)
    for b in banners_out:
        if b.t_end > cut:
            b.t_end = round(max(b.t_start, cut), 3)
    for bd in badges_out:
        if bd.t_end > cut:
            bd.t_end = round(max(bd.t_start, cut), 3)
    for rh in red_out:
        if rh["t_end"] > cut:
            rh["t_end"] = round(max(rh["t_start"], cut), 3)
    for ar in arrows_out:
        if ar["t_end"] > cut:
            ar["t_end"] = round(max(ar["t_start"], cut), 3)


def _extract_rewind_step(board_before_pop: chess.Board, last_mv: chess.Move, board_after_pop: chess.Board) -> dict:
    moved_piece = board_after_pop.piece_at(last_mv.from_square)
    if board_after_pop.is_en_passant(last_mv):
        ep_sq = chess.square(
            chess.square_file(last_mv.to_square),
            chess.square_rank(last_mv.from_square),
        )
        restored = board_after_pop.piece_at(ep_sq)
        restored_sq = chess.square_name(ep_sq) if restored else None
    else:
        restored = board_after_pop.piece_at(last_mv.to_square)
        restored_sq = chess.square_name(last_mv.to_square) if restored else None
    step: dict = {
        "from_sq": chess.square_name(last_mv.to_square),
        "to_sq": chess.square_name(last_mv.from_square),
        "piece": moved_piece.symbol().lower() if moved_piece else "p",
        "color": "white" if (moved_piece and moved_piece.color == chess.WHITE) else "black",
        "is_knight": bool(moved_piece is not None and moved_piece.piece_type == chess.KNIGHT),
        "restored_piece": restored.symbol().lower() if restored else None,
        "restored_color": ("white" if restored.color == chess.WHITE else "black") if restored else None,
        "restored_sq": restored_sq,
    }
    if last_mv.promotion is not None:
        step["was_promotion"] = True
        step["promoted_piece"] = chess.piece_symbol(last_mv.promotion)
    if moved_piece is not None and moved_piece.piece_type == chess.KING:
        df = chess.square_file(last_mv.to_square) - chess.square_file(last_mv.from_square)
        if abs(df) == 2:
            rank_str = chess.square_name(last_mv.from_square)[1]
            step["rook_from_sq"] = ("f" if df > 0 else "d") + rank_str
            step["rook_to_sq"] = ("h" if df > 0 else "a") + rank_str
    return step


def compile_timeline(
    script: ScriptDoc,
    tts_data: dict,
    endcard_handle: str = "",
    min_duration: float = 61.0,
) -> TimelineDoc:
    board = chess.Board()
    seg_map = {s["id"]: s for s in tts_data["segments"]}
    words_by_seg: dict[str, list[dict]] = {}
    for w in tts_data.get("words", []):
        sid = w.get("seg_id")
        if sid:
            words_by_seg.setdefault(sid, []).append(w)

    moves_out: list[TimelineMove] = []
    arrows_out: list[dict] = []
    red_out: list[dict] = []
    badges_out: list[TimelineBadge] = []
    beat_contexts: list[dict] = []
    banners_out: list[TimelineBanner] = []
    sfx_out: list[TimelineSfx] = []
    prev_move_end: float = -1.0
    ply_idx: int = 0

    if script.hook_moves:
        hook_seg = seg_map.get("hook")
        h_t0 = float(hook_seg["t_start"]) if hook_seg else 0.0
        h_t1 = float(hook_seg["t_end"]) if hook_seg else 2.0
        hook_words = words_by_seg.get("hook", [])

        # Pre-parse hook moves so two-pass monotone alignment sees all destination squares up front
        hook_parsed: list[tuple[chess.Move, chess.Piece | None, chess.Piece | None, bool, str, str, str]] = []
        hook_preview = board.copy(stack=False)
        for san in script.hook_moves:
            pmv = hook_preview.parse_san(san)
            pmover = hook_preview.piece_at(pmv.from_square)
            pvictim = hook_preview.piece_at(pmv.to_square)
            pis_cap = hook_preview.is_capture(pmv)
            pfrom = chess.square_name(pmv.from_square)
            pto = chess.square_name(pmv.to_square)
            ppiece = pmover.symbol().lower() if pmover else "p"
            hook_parsed.append((pmv, pmover, pvictim, pis_cap, pfrom, pto, ppiece))
            hook_preview.push(pmv)

        hook_slots = _align_beat_moves_to_words(
            [(pto, ppiece, pis_cap) for (_pmv, _pm, _pv, pis_cap, _pf, pto, ppiece) in hook_parsed],
            hook_words,
            h_t0,
            h_t1,
        )

        for hm_idx, san in enumerate(script.hook_moves):
            mv = board.parse_san(san)
            mover = board.piece_at(mv.from_square)
            victim = board.piece_at(mv.to_square)
            is_cap = board.is_capture(mv)
            board.push(mv)
            is_chk = board.is_check()
            is_mate = board.is_checkmate()
            check_king_sq = (
                chess.square_name(board.king(board.turn))
                if (is_chk and board.king(board.turn) is not None)
                else None
            )
            check_attacker_sqs = (
                sorted(chess.square_name(s) for s in board.checkers())
                if is_chk
                else []
            )

            from_sq = chess.square_name(mv.from_square)
            to_sq = chess.square_name(mv.to_square)
            piece_char = mover.symbol().lower() if mover else "p"

            min_t = max(h_t0, prev_move_end + MIN_MOVE_GAP_S) if prev_move_end >= 0.0 else h_t0
            slot_t = hook_slots[hm_idx]
            t_slam = max(min_t, slot_t - MOVE_AUDIO_LEAD_S) if hook_words else max(min_t, slot_t)
            t_cue = max(0.0, t_slam - 0.28)
            t_end = t_slam + MOVE_DURATION_S

            if is_mate:
                sfx_out.append(TimelineSfx(t=round(t_end, 3), kind="mate_boom", gain=1.0))
            elif is_cap:
                sfx_out.append(TimelineSfx(t=round(t_slam + CAPTURE_SFX_OFFSET_S, 3), kind="capture", gain=0.95))
            else:
                sfx_out.append(TimelineSfx(t=round(t_end, 3), kind="move", gain=0.85))
            if is_chk and not is_mate:
                sfx_out.append(TimelineSfx(t=round(t_end, 3), kind="check", gain=0.85))

            moves_out.append(
                TimelineMove(
                    t_cue=round(t_cue, 3),
                    t_start=round(t_slam, 3),
                    t_end=round(t_end, 3),
                    san=san,
                    uci=mv.uci(),
                    from_sq=from_sq,
                    to_sq=to_sq,
                    piece=piece_char,
                    color="white" if (mover and mover.color == chess.WHITE) else "black",
                    is_knight=(mover is not None and mover.piece_type == chess.KNIGHT),
                    is_capture=is_cap,
                    captured_piece=victim.symbol().lower() if victim else ("p" if is_cap else None),
                    captured_color=(
                        ("white" if victim.color == chess.WHITE else "black")
                        if victim
                        else (("black" if (mover and mover.color == chess.WHITE) else "white") if is_cap else None)
                    ),
                    promotion=chess.piece_symbol(mv.promotion) if mv.promotion else None,
                    is_check=is_chk,
                    is_mate=is_mate,
                    check_king_sq=check_king_sq,
                    check_attacker_sqs=check_attacker_sqs,
                    hover_mate=False,
                    t_hover_start=None,
                    fen_after=board.fen(),
                )
            )
            prev_move_end = t_end
            ply_idx += 1

    for b_idx, beat in enumerate(script.beats):
        seg_id = f"beat_{b_idx}"
        seg = seg_map.get(seg_id)
        if not seg:
            continue
        t0, t1 = float(seg["t_start"]), float(seg["t_end"])
        seg_words = words_by_seg.get(seg_id, [])
        beat_start_ply = ply_idx
        hover_mate_info: dict | None = None
        king_sqs_in_beat: set[str] = set()
        for k_col in (chess.WHITE, chess.BLACK):
            k_sq = board.king(k_col)
            if k_sq is not None:
                king_sqs_in_beat.add(chess.square_name(k_sq))

        did_reset_rewind = False
        rewind_end_t: float | None = None
        if beat.rewind_to_ply is not None or beat.rewind_plies > 2:
            target_ply = (
                beat.rewind_to_ply
                if beat.rewind_to_ply is not None
                else max(0, len(board.move_stack) - beat.rewind_plies)
            )
            if target_ply < len(board.move_stack):
                did_reset_rewind = True
                t_r0 = _find_rewind_cue_time(seg_words, t0, prev_move_end)
                _clamp_prior_overlays_before_rewind(t_r0, banners_out, badges_out, red_out, arrows_out)
                sfx_out.append(TimelineSfx(t=round(t_r0, 3), kind="rewind", gain=0.9))
                rewind_steps: list[dict] = []
                while len(board.move_stack) > target_ply:
                    snap_before = board.copy(stack=False)
                    last_mv = board.pop()
                    rewind_steps.append(_extract_rewind_step(snap_before, last_mv, board))
                for k_col in (chess.WHITE, chess.BLACK):
                    k_sq = board.king(k_col)
                    if k_sq is not None:
                        king_sqs_in_beat.add(chess.square_name(k_sq))
                r_is_chk = board.is_check()
                r_check_king_sq = (
                    chess.square_name(board.king(board.turn))
                    if (r_is_chk and board.king(board.turn) is not None)
                    else None
                )
                r_check_attackers = (
                    sorted(chess.square_name(s) for s in board.checkers())
                    if r_is_chk
                    else []
                )
                t_r_end = t_r0 + 0.42
                rewind_end_t = t_r_end
                moves_out.append(
                    TimelineMove(
                        t_cue=round(t_r0, 3),
                        t_start=round(t_r0, 3),
                        t_end=round(t_r_end, 3),
                        san="RESET",
                        uci="0000",
                        from_sq="e4",
                        to_sq="e4",
                        piece="p",
                        color="white",
                        is_check=r_is_chk,
                        check_king_sq=r_check_king_sq,
                        check_attacker_sqs=r_check_attackers,
                        is_rewind=True,
                        rewind_steps=rewind_steps,
                        fen_after=board.fen(),
                    )
                )
                prev_move_end = t_r_end
                ply_idx = len(board.move_stack)
        elif beat.rewind_plies:
            t_r_base = _find_rewind_cue_time(seg_words, t0, prev_move_end)
            _clamp_prior_overlays_before_rewind(t_r_base, banners_out, badges_out, red_out, arrows_out)
            sfx_out.append(TimelineSfx(t=round(t_r_base, 3), kind="rewind", gain=0.9))
            n_to_pop = min(beat.rewind_plies, len(board.move_stack))
            parallel_2ply = (
                n_to_pop == 2
                and len(board.move_stack) >= 2
                and board.move_stack[-1].to_square != board.move_stack[-2].to_square
            )
            step_stagger = 0.08 if parallel_2ply else 0.34
            step_dur = 0.36 if parallel_2ply else 0.34
            for r_i in range(n_to_pop):
                snap_before = board.copy(stack=False)
                last_mv = board.pop()
                step_info = _extract_rewind_step(snap_before, last_mv, board)
                for k_col in (chess.WHITE, chess.BLACK):
                    k_sq = board.king(k_col)
                    if k_sq is not None:
                        king_sqs_in_beat.add(chess.square_name(k_sq))
                t_r0 = t_r_base + r_i * step_stagger
                t_r_end = t_r0 + step_dur
                rewind_end_t = t_r_end
                piece_obj = board.piece_at(last_mv.from_square)
                is_last_rewind = r_i == n_to_pop - 1
                r_is_chk = board.is_check() if is_last_rewind else False
                r_check_king_sq = (
                    chess.square_name(board.king(board.turn))
                    if (r_is_chk and board.king(board.turn) is not None)
                    else None
                )
                r_check_attackers = (
                    sorted(chess.square_name(s) for s in board.checkers())
                    if r_is_chk
                    else []
                )
                moves_out.append(
                    TimelineMove(
                        t_cue=round(t_r0, 3),
                        t_start=round(t_r0, 3),
                        t_end=round(t_r_end, 3),
                        san="REWIND",
                        uci=last_mv.uci(),
                        from_sq=chess.square_name(last_mv.to_square),
                        to_sq=chess.square_name(last_mv.from_square),
                        piece=piece_obj.symbol().lower() if piece_obj else "p",
                        color="white" if (piece_obj and piece_obj.color == chess.WHITE) else "black",
                        is_knight=bool(piece_obj is not None and piece_obj.piece_type == chess.KNIGHT),
                        is_check=r_is_chk,
                        check_king_sq=r_check_king_sq,
                        check_attacker_sqs=r_check_attackers,
                        is_rewind=True,
                        rewind_steps=[step_info],
                        fen_after=board.fen(),
                    )
                )
                prev_move_end = t_r_end
            ply_idx = len(board.move_stack)

        n_moves = len(beat.moves)
        base_window = t0 + (0.50 if did_reset_rewind else (0.45 if beat.rewind_plies else 0.0))
        move_window_start = max(base_window, rewind_end_t + 0.08) if rewind_end_t is not None else base_window
        beat_moves_out: list[TimelineMove] = []

        beat_specs: list[tuple[str, str, bool]] = []
        preview_board = board.copy(stack=False)
        for san in beat.moves:
            pmv = preview_board.parse_san(san)
            pmover = preview_board.piece_at(pmv.from_square)
            pis_cap = preview_board.is_capture(pmv)
            beat_specs.append((chess.square_name(pmv.to_square), pmover.symbol().lower() if pmover else "p", pis_cap))
            preview_board.push(pmv)

        beat_align_start = (
            max(move_window_start, prev_move_end + MIN_MOVE_GAP_S)
            if prev_move_end >= 0.0
            else move_window_start
        )
        beat_slots = _align_beat_moves_to_words(beat_specs, seg_words, beat_align_start, t1)

        for m_idx, san in enumerate(beat.moves):
            mv = board.parse_san(san)
            mover = board.piece_at(mv.from_square)
            victim = board.piece_at(mv.to_square)
            is_cap = board.is_capture(mv)
            board.push(mv)
            for k_col in (chess.WHITE, chess.BLACK):
                k_sq = board.king(k_col)
                if k_sq is not None:
                    king_sqs_in_beat.add(chess.square_name(k_sq))
            is_chk = board.is_check()
            is_mate = board.is_checkmate()
            check_king_sq = (
                chess.square_name(board.king(board.turn))
                if (is_chk and board.king(board.turn) is not None)
                else None
            )
            check_attacker_sqs = (
                sorted(chess.square_name(s) for s in board.checkers())
                if is_chk
                else []
            )

            from_sq = chess.square_name(mv.from_square)
            to_sq = chess.square_name(mv.to_square)
            piece_char = mover.symbol().lower() if mover else "p"

            min_t = max(move_window_start, prev_move_end + MIN_MOVE_GAP_S) if prev_move_end >= 0.0 else move_window_start
            slot_t = beat_slots[m_idx]
            is_hover_mate = beat.hover_mate and m_idx == n_moves - 1 and is_mate

            badge_sym = (
                beat.move_badges.get(san)
                or beat.move_badges.get(san.rstrip("+#"))
                or beat.move_badges.get(to_sq)
            )
            if is_hover_mate:
                q_pauses = seg.get("question_pauses") or []
                q_start: float | None = None
                q_end: float | None = None
                if q_pauses:
                    q_start = float(q_pauses[-1]["t_start"])
                    q_end = float(q_pauses[-1]["t_end"])
                else:
                    for wi in range(len(seg_words) - 1):
                        if seg_words[wi]["w"].rstrip("\"'”’)").endswith("?"):
                            gap = float(seg_words[wi + 1]["s"]) - float(seg_words[wi]["e"])
                            if gap >= 0.8:
                                q_start = float(seg_words[wi]["e"])
                                q_end = float(seg_words[wi + 1]["s"])
                has_q_pause = bool(q_start is not None and q_end is not None and q_end < t1)
                mate_word_s: float | None = None
                search_after = (q_end + 0.35) if has_q_pause else (min_t + 0.35)
                for w_item in seg_words:
                    ws = float(w_item["s"])
                    if ws < search_after:
                        continue
                    w_clean = re.sub(r"[^a-zA-Z0-9]", "", str(w_item["w"])).lower()
                    if w_clean in ("checkmate", "mate"):
                        mate_word_s = ws
                        break

                if has_q_pause:
                    # Anti-spoiler: do NOT lift the piece, draw cue arrows, or push camera
                    # before the thinking pause ends and the answer move is spoken.
                    t_hover = max(min_t, q_end)
                    if mate_word_s is not None:
                        t_slam = min(t1 - 0.22, max(t_hover + 0.55, mate_word_s - 0.05))
                    else:
                        t_hover = max(min_t, q_end, t1 - 1.45)
                        t_slam = max(t_hover + 0.55, t1 - 0.22)
                    t_cam_push = t_hover
                else:
                    if mate_word_s is not None and mate_word_s < t1 - 0.8:
                        t_hover = max(min_t, mate_word_s - 1.15)
                        t_slam = max(t_hover + 0.55, mate_word_s - 0.05)
                    else:
                        t_hover = max(min_t, t1 - 1.45)
                        t_slam = max(t_hover + 0.65, t1 - 0.22)
                    t_cam_push = t_hover
                t_end = t_slam + 0.14
                # Anti-spoiler: never draw pre-cue yellow highlight / red arrow inside the thinking pause
                t_cue = t_hover if has_q_pause else max(0.0, t_hover - 0.28)
                hover_mate_info = {
                    "t_cam_push": t_cam_push,
                    "t_hover": t_hover,
                    "t_slam": t_slam,
                    "t_end": t_end,
                    "to_sq": to_sq,
                    "king_sq": check_king_sq,
                    "has_question_pause": has_q_pause,
                }
                sfx_out.append(TimelineSfx(t=round(t_end, 3), kind="mate_boom", gain=1.0))
            else:
                t_hover = None
                t_slam = max(min_t, slot_t - MOVE_AUDIO_LEAD_S) if seg_words else max(min_t, slot_t)
                cue_floor = rewind_end_t if rewind_end_t is not None else 0.0
                t_cue = max(cue_floor, t_slam - 0.28)
                t_end = t_slam + MOVE_DURATION_S
                if is_mate:
                    sfx_out.append(TimelineSfx(t=round(t_end, 3), kind="mate_boom", gain=1.0))
                elif is_cap:
                    sfx_out.append(TimelineSfx(t=round(t_slam + CAPTURE_SFX_OFFSET_S, 3), kind="capture", gain=0.95))
                else:
                    sfx_out.append(TimelineSfx(t=round(t_end, 3), kind="move", gain=0.85))
                if is_chk and not is_mate:
                    sfx_out.append(TimelineSfx(t=round(t_end, 3), kind="check", gain=0.85))

            if badge_sym is not None:
                badges_out.append(
                    TimelineBadge(
                        t_start=round(t_end + 0.02, 3),
                        t_end=round(max(t_end + 1.8, t1 + 0.2), 3),
                        sq=to_sq,
                        symbol=badge_sym,
                    )
                )
                if badge_sym in ("!!", "!"):
                    sfx_out.append(TimelineSfx(t=round(t_end + 0.04, 3), kind="brilliant", gain=0.9))
                elif badge_sym in ("??", "?"):
                    sfx_out.append(TimelineSfx(t=round(t_end + 0.04, 3), kind="blunder", gain=0.85))

            prev_move_end = t_end
            ply_idx += 1

            tl_mv = TimelineMove(
                t_cue=round(t_cue, 3),
                t_start=round(t_slam, 3),
                t_end=round(t_end, 3),
                san=san,
                uci=mv.uci(),
                from_sq=from_sq,
                to_sq=to_sq,
                piece=piece_char,
                color="white" if (mover and mover.color == chess.WHITE) else "black",
                is_knight=(mover is not None and mover.piece_type == chess.KNIGHT),
                is_capture=is_cap,
                captured_piece=victim.symbol().lower() if victim else ("p" if is_cap else None),
                captured_color=(
                    ("white" if victim.color == chess.WHITE else "black")
                    if victim
                    else (("black" if (mover and mover.color == chess.WHITE) else "white") if is_cap else None)
                ),
                promotion=chess.piece_symbol(mv.promotion) if mv.promotion else None,
                is_check=is_chk,
                is_mate=is_mate,
                check_king_sq=check_king_sq,
                check_attacker_sqs=check_attacker_sqs,
                hover_mate=is_hover_mate,
                t_hover_start=round(t_hover, 3) if t_hover is not None else None,
                fen_after=board.fen(),
            )
            moves_out.append(tl_mv)
            beat_moves_out.append(tl_mv)

        move_by_pair = {(m.from_sq.lower(), m.to_sq.lower()): m for m in beat_moves_out}
        beat_check_pairs = {
            (att.lower(), m.check_king_sq.lower())
            for m in beat_moves_out
            if m.is_check and m.check_king_sq
            for att in m.check_attacker_sqs
        }
        landing_by_sq: dict[str, float] = {}
        for m in beat_moves_out:
            landing_by_sq[m.to_sq.lower()] = m.t_end

        prev_arrow_t: float = rewind_end_t if rewind_end_t is not None else t0
        for arrow in beat.arrows:
            a_from, a_to, a_col = arrow[0], arrow[1], arrow[2]
            trigger_word = arrow[3] if len(arrow) == 4 else None
            af, at = a_from.lower(), a_to.lower()
            if a_col.lower() == "red" and (af, at) in beat_check_pairs:
                continue
            if (af, at) in move_by_pair:
                if a_col.lower() != "green":
                    continue
                arrow_start = max(t0, move_by_pair[(af, at)].t_cue)
            else:
                arrow_start = _find_arrow_word_time(
                    seg_words=seg_words,
                    to_sq=a_to,
                    trigger_word=trigger_word,
                    min_t=prev_arrow_t,
                    fallback_t=max(t0, prev_arrow_t),
                )
                if af in landing_by_sq:
                    arrow_start = max(arrow_start, landing_by_sq[af] + 0.05)
            prev_arrow_t = arrow_start + 0.15
            arrows_out.append(
                {
                    "t_start": round(arrow_start, 3),
                    "t_end": round(t1 + 0.2, 3),
                    "from": a_from,
                    "to": a_to,
                    "color": a_col,
                }
            )
        for sq in beat.highlight_red:
            if sq.lower() in king_sqs_in_beat:
                continue
            # Event-locked: if a piece lands on sq during this beat, highlight ONLY after it lands
            default_rh_t = rewind_end_t if rewind_end_t is not None else t0
            rh_start = landing_by_sq.get(sq.lower(), default_rh_t)
            red_out.append({"t_start": round(rh_start, 3), "t_end": round(t1 + 0.3, 3), "sq": sq})

        active_squares: list[str] = []
        for m in beat_moves_out:
            active_squares.extend([m.from_sq, m.to_sq])
        for arrow in beat.arrows:
            active_squares.extend([arrow[0], arrow[1]])
        active_squares.extend(beat.highlight_red)

        focus_sq = (
            beat_moves_out[-1].to_sq
            if beat_moves_out
            else (moves_out[-1].to_sq if moves_out else None)
        )
        beat_contexts.append(
            {
                "beat": beat,
                "t0": t0,
                "t1": t1,
                "beat_start_ply": beat_start_ply,
                "active_squares": active_squares,
                "focus_sq": focus_sq,
                "has_check": any(m.is_check for m in beat_moves_out),
                "has_mate": any(m.is_mate for m in beat_moves_out),
                "hover_mate_info": hover_mate_info,
            }
        )
        if beat.banner:
            is_rewind_beat = bool(did_reset_rewind or beat.rewind_plies > 0)
            is_sideline_question = beat.banner.color in ("yellow", "blue")
            if beat.hover_mate and beat_moves_out:
                b_start = round(beat_moves_out[-1].t_end, 3)
            elif is_sideline_question and beat_moves_out:
                # Sideline question banner (e.g. "WHAT IF D4 ?" / "WHAT IF KNIGHT G6 ?"):
                # introduce right before the first sideline move cues, and never during a rewind slide.
                b_start = round(beat_moves_out[0].t_cue - 0.25, 3)
                if is_rewind_beat and rewind_end_t is not None:
                    b_start = round(max(rewind_end_t + 0.12, b_start), 3)
                else:
                    b_start = round(max(t0 + 0.08, b_start), 3)
            elif beat.banner.color == "mystery" or not beat_moves_out:
                if is_rewind_beat and rewind_end_t is not None:
                    b_start = round(max(rewind_end_t + 0.12, t0 + 0.08), 3)
                else:
                    b_start = round(t0 + 0.08, 3)
            else:
                # Event-locked: fire tactical banners (DOUBLE CHECK, A FORK, THE BLUNDER ??)
                # on the impact of the triggering move, never before the move is played —
                # even when the beat begins with a rewind.
                b_upper = beat.banner.text.upper()
                wants_blunder = ("BLUNDER" in b_upper) or ("MISTAKE" in b_upper) or ("??" in b_upper)
                def _mv_badge(m: TimelineMove) -> str | None:
                    return (
                        beat.move_badges.get(m.san)
                        or beat.move_badges.get(m.san.rstrip("+#"))
                        or beat.move_badges.get(m.to_sq)
                    )

                blunder_mv = (
                    next((m for m in beat_moves_out if _mv_badge(m) in ("??", "?")), None)
                    if wants_blunder
                    else None
                )
                mate_mv = next((m for m in reversed(beat_moves_out) if m.is_mate), None)
                pos_badged_mv = next(
                    (m for m in reversed(beat_moves_out) if _mv_badge(m) in ("!!", "!", "!?")),
                    None,
                )
                any_badged_mv = next((m for m in reversed(beat_moves_out) if _mv_badge(m) is not None), None)
                check_mv = next((m for m in beat_moves_out if m.is_check), None)
                capture_mv = next((m for m in reversed(beat_moves_out) if m.is_capture), None)
                trigger_mv = (
                    blunder_mv
                    or mate_mv
                    or pos_badged_mv
                    or any_badged_mv
                    or check_mv
                    or capture_mv
                    or beat_moves_out[-1]
                )
                b_start = round(trigger_mv.t_end, 3)
                if is_rewind_beat and rewind_end_t is not None:
                    b_start = round(max(rewind_end_t + 0.12, b_start), 3)
            if is_sideline_question and beat_moves_out:
                b_end = round(min(t1 + 0.2, max(b_start + 1.8, b_start + 3.6)), 3)
            else:
                b_end = round(max(b_start + 1.5, t1 + 0.4), 3)
            banners_out.append(
                TimelineBanner(
                    t_start=b_start,
                    t_end=b_end,
                    text=beat.banner.text,
                    color=beat.banner.color,
                    slot=beat.banner.slot,
                    blanks=beat.banner.blanks,
                )
            )
            sfx_out.append(TimelineSfx(t=b_start, kind="banner", gain=0.75))

    hook_end = float(seg_map.get("hook", {"t_end": 2.0})["t_end"])
    cameras_out = plan_camera_shots(beat_contexts, script.perspective, hook_end=hook_end)

    captions = _group_captions(tts_data["words"], script.keywords)
    cta_seg = seg_map.get("cta")
    endcard_start = round(cta_seg["t_start"] if cta_seg else float(tts_data["duration"]), 3)
    total_duration = round(max(float(tts_data["duration"]) + 0.5, endcard_start + 2.8, min_duration), 3)

    hover_mate_moves = [m for m in moves_out if m.hover_mate]
    if hover_mate_moves:
        mate_mv = hover_mate_moves[-1]
        has_post_mate_move = any(m.t_start > mate_mv.t_end for m in moves_out)
        if not has_post_mate_move:
            endcard_start = round(max(endcard_start, mate_mv.t_end + 1.85), 3)
        for banner in banners_out:
            if "CHECKMATE" in banner.text.upper():
                next_rewind_after = next(
                    (m.t_start for m in moves_out if m.is_rewind and m.t_start > banner.t_start),
                    None,
                )
                if next_rewind_after is not None:
                    banner.t_end = round(min(banner.t_end, max(banner.t_start, next_rewind_after - 0.06)), 3)
                else:
                    banner.t_end = round(endcard_start + 0.05, 3)
        total_duration = round(max(total_duration, endcard_start + 2.8, min_duration), 3)

    return TimelineDoc(
        duration=total_duration,
        fps=60,
        theme=script.theme,
        perspective=script.perspective,
        initial_fen=chess.STARTING_FEN,
        moves=moves_out,
        arrows=arrows_out,
        red_highlights=red_out,
        badges=badges_out,
        cameras=cameras_out,
        captions=captions,
        banners=banners_out,
        sfx=sorted(sfx_out, key=lambda x: x.t),
        endcard_start=endcard_start,
        endcard_cta="FOLLOW FOR A NEW TRAP EVERY DAY",
        endcard_handle=endcard_handle,
    )


def audit_timeline_sync(
    script: ScriptDoc,
    tts_data: dict,
    timeline: TimelineDoc,
    max_beat_overflow_s: float = 0.45,
    max_square_drift_s: float = 0.55,
) -> list[str]:
    """Verify tight sound-to-animation-to-text synchronization across the compiled timeline.

    Returns a list of human-readable sync error strings (empty list == in sync).
    """
    errors: list[str] = []
    seg_map = {s["id"]: s for s in tts_data.get("segments", [])}
    words_by_seg: dict[str, list[dict]] = {}
    for w in tts_data.get("words", []):
        sid = w.get("seg_id")
        if sid:
            words_by_seg.setdefault(sid, []).append(w)

    non_rewind_moves = [m for m in timeline.moves if not m.is_rewind]
    cursor = 0

    groups: list[tuple[str, list[str], bool]] = []
    if script.hook_moves:
        groups.append(("hook", list(script.hook_moves), False))
    for b_idx, beat in enumerate(script.beats):
        if beat.moves:
            groups.append((f"beat_{b_idx}", list(beat.moves), bool(beat.hover_mate)))

    for seg_id, sans, is_hover_beat in groups:
        seg = seg_map.get(seg_id)
        seg_moves = non_rewind_moves[cursor : cursor + len(sans)]
        cursor += len(sans)
        if not seg:
            continue
        t0, t1 = float(seg["t_start"]), float(seg["t_end"])
        seg_words = words_by_seg.get(seg_id, [])
        tokens = [
            (idx, re.sub(r"[^a-zA-Z0-9]", "", str(w["w"])).lower(), float(w["s"]))
            for idx, w in enumerate(seg_words)
        ]
        last_sq_idx = -1
        for m_idx, mv in enumerate(seg_moves):
            if mv.t_start > t1 + max_beat_overflow_s:
                errors.append(
                    f"{seg_id} move '{mv.san}' starts at {mv.t_start:.3f}s, overflowing segment end {t1:.3f}s "
                    f"by {mv.t_start - t1:.2f}s"
                )
            if mv.t_start < t0 - 0.15:
                errors.append(
                    f"{seg_id} move '{mv.san}' starts at {mv.t_start:.3f}s before segment start {t0:.3f}s"
                )
            # Check explicit destination-square drift for standard moves
            if not (is_hover_beat and m_idx == len(seg_moves) - 1):
                target_sq = mv.to_sq.lower()
                for idx, clean, s in tokens:
                    if idx <= last_sq_idx:
                        continue
                    if clean == target_sq:
                        last_sq_idx = idx
                        drift = abs(mv.t_start - s)
                        if drift > max_square_drift_s:
                            errors.append(
                                f"{seg_id} move '{mv.san}' ({mv.to_sq}) starts at {mv.t_start:.3f}s vs spoken "
                                f"'{mv.to_sq}' at {s:.3f}s (drift {drift:.2f}s > {max_square_drift_s:.2f}s)"
                            )
                        break

    # Verify no CHECKMATE banner overlaps any subsequent rewind move
    rewind_moves = [m for m in timeline.moves if m.is_rewind]
    for banner in timeline.banners:
        if "CHECKMATE" in banner.text.upper():
            for r_mv in rewind_moves:
                if r_mv.t_start > banner.t_start and banner.t_end > r_mv.t_start:
                    errors.append(
                        f"CHECKMATE banner [{banner.t_start:.3f}..{banner.t_end:.3f}] overlaps subsequent rewind "
                        f"at {r_mv.t_start:.3f}s"
                    )

    # Verify red/green tactical payoff banners never fire before their beat's first move lands
    b_cursor = 0
    m_cursor = len(script.hook_moves)
    for b_idx, beat in enumerate(script.beats):
        seg = seg_map.get(f"beat_{b_idx}")
        b_moves = non_rewind_moves[m_cursor : m_cursor + len(beat.moves)]
        m_cursor += len(beat.moves)
        if not seg:
            continue
        if beat.banner is not None:
            if b_cursor < len(timeline.banners):
                tl_banner = timeline.banners[b_cursor]
                if beat.banner.color in ("red", "green") and b_moves:
                    earliest_land = b_moves[0].t_end
                    if tl_banner.t_start < earliest_land - 0.05:
                        errors.append(
                            f"beat_{b_idx} tactical banner '{tl_banner.text}' fires at {tl_banner.t_start:.3f}s "
                            f"before first beat move '{b_moves[0].san}' lands at {earliest_land:.3f}s"
                        )
            b_cursor += 1

    # Verify captions are strictly non-overlapping and stay locked to spoken word onsets
    for prev_c, next_c in zip(timeline.captions, timeline.captions[1:]):
        if prev_c.t_end > next_c.t_start + 1e-6:
            errors.append(
                f"Caption overlap: [{prev_c.t_start:.3f}..{prev_c.t_end:.3f}] overlaps "
                f"[{next_c.t_start:.3f}..{next_c.t_end:.3f}]"
            )

    all_words = tts_data.get("words", [])
    w_cursor = 0
    for cap in timeline.captions:
        if w_cursor < len(all_words):
            word_s = float(all_words[w_cursor]["s"])
            cap_lag = cap.t_start - word_s
            if cap_lag > 0.15:
                errors.append(
                    f"Caption '{' '.join(w['text'] for w in cap.words)}' lags spoken word by {cap_lag:.2f}s "
                    f"(cap={cap.t_start:.3f}s vs word={word_s:.3f}s)"
                )
        w_cursor += len(cap.words)

    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", required=True, type=Path)
    parser.add_argument("--words", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--handle", default="")
    args = parser.parse_args()
    script = ScriptDoc(**json.loads(args.script.read_text(encoding="utf-8")))
    tts_data = json.loads(args.words.read_text(encoding="utf-8"))
    tl = compile_timeline(script, tts_data, endcard_handle=args.handle)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(tl.model_dump_json(indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
