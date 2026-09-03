"""
Rebuilds both venues' books from the capture tapes and applies the QA rules of
prereg amendment 1 (seq continuity, delta validation, snapshot cutover,
crossed-book invariant). Writes outputs/qa_blocks.csv (verified blocks),
outputs/qa_summary.csv (per pair coverage and failure shares) and outputs/qa_report.txt.
"""

import csv
import gzip
import json
import pathlib
from collections import defaultdict
from dataclasses import dataclass, field

import books
from books import KalshiBook, PolyBook

CAPTURE_DIR = pathlib.Path("data/raw/capture")
OUT_DIR = pathlib.Path("outputs")
PAIRS_PATH = pathlib.Path("pairs.csv")
PAIRS_FALLBACK = pathlib.Path("pairs_draft.csv")
GRID_NS = 10 * 1_000_000_000
# Amendment 1(l): a level counts as eligible liquidity when the displayed size
# at the best ask on each side is worth at least this much at that price.
ELIGIBLE_DOLLARS = 50
# Without a WebSocket leg the Kalshi book is only known at REST snapshots; two
# snapshots this far apart still count as one block, further apart is a gap.
REST_MAX_GAP_NS = 150 * 1_000_000_000
NS_PER_HOUR = 3600 * 1_000_000_000


@dataclass
class Tracker:
    # Per market/token QA state: current block start, verification checkpoint,
    # counters, and the decision-grid bookkeeping.
    key: str
    venue: str
    book: object
    block_start_ns: int = 0
    checkpoint_ns: int = 0
    events: int = 0
    failed: int = 0
    grid_total: int = 0
    grid_verified: int = 0
    grid_eligible: int = 0
    next_grid_ns: int = 0
    last_ns: int = 0
    hash_calibrated: bool = False
    recent: list = field(default_factory=list)
    blocks: list = field(default_factory=list)


def read_pairs() -> list:
    path = PAIRS_PATH if PAIRS_PATH.exists() else PAIRS_FALLBACK
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def iter_lines(venue: str):
    for path in sorted((CAPTURE_DIR / venue).glob("*.jsonl.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


def advance_grid(tr: Tracker, now_ns: int) -> None:
    # The state has not changed since the last event, so every grid point up
    # to `now_ns` sees the same book; count them in one go.
    if tr.next_grid_ns == 0:
        tr.next_grid_ns = (now_ns // GRID_NS + 1) * GRID_NS
        return
    while tr.next_grid_ns <= now_ns:
        tr.grid_total += 1
        if tr.book.verified and tr.block_start_ns:
            tr.grid_verified += 1
            if eligible(tr.book):
                tr.grid_eligible += 1
        tr.next_grid_ns += GRID_NS


def eligible(book) -> bool:
    for side in ("yes", "no"):
        levels = books.ask_levels(book, side)
        if not levels:
            return False
        price, size = levels[0]
        if books.cost_dollars(price, size) < ELIGIBLE_DOLLARS:
            return False
    return True


def end_block(tr: Tracker, end_ns: int, reason: str) -> None:
    if tr.block_start_ns and end_ns > tr.block_start_ns:
        tr.blocks.append((tr.venue, tr.key, tr.block_start_ns, end_ns, reason))
    tr.block_start_ns = 0
    tr.book.verified = False


def start_block(tr: Tracker, ns: int) -> None:
    tr.block_start_ns = ns
    tr.checkpoint_ns = ns


def fail(tr: Tracker, ns: int, reason: str, from_checkpoint: bool = False) -> None:
    # Amendment 1(d): a failed snapshot comparison excludes everything back to
    # the last verified state; a bad delta only ends the block at that event.
    tr.failed += 1
    end_block(tr, tr.checkpoint_ns if from_checkpoint else ns, reason)


def after_update(tr: Tracker, ns: int) -> None:
    if tr.block_start_ns and books.is_crossed(tr.book):
        fail(tr, ns, "crossed")


def kalshi_ws_event(tr: Tracker, msg: dict, ns: int, sid_ok: bool) -> None:
    body = msg.get("msg", {})
    if msg["type"] == "orderbook_snapshot":
        end_block(tr, ns, "new_snapshot")
        reason = tr.book.apply_snapshot(body, msg.get("seq", 0), msg.get("sid", 0))
        if reason:
            fail(tr, ns, reason)
        else:
            start_block(tr, ns)
            after_update(tr, ns)
        return
    if not sid_ok:
        end_block(tr, ns, "seq_gap")
        return
    # books.KalshiBook counts seq per book; the sid-level check above already
    # covered continuity, so the book is fed its own next number.
    reason = tr.book.apply_delta(body, tr.book.seq + 1)
    if reason and reason != "unverified":
        fail(tr, ns, reason)
    elif not reason:
        after_update(tr, ns)


def kalshi_rest_event(tr: Tracker, rec: dict, ws_seen: bool) -> None:
    body, ns = rec.get("body") or {}, rec["recv_ns"]
    if rec.get("http_status") != 200 or "orderbook_fp" not in body:
        return
    snapshot = KalshiBook(tr.key)
    if snapshot.apply_rest(body):
        return
    if not ws_seen:
        # REST-only mode: consecutive snapshots close enough form a block.
        if tr.block_start_ns and ns - tr.last_ns > REST_MAX_GAP_NS:
            end_block(tr, tr.last_ns, "poll_gap")
        tr.book.apply_rest(body)
        if not tr.block_start_ns:
            start_block(tr, ns)
        tr.checkpoint_ns = ns
        after_update(tr, ns)
        return
    moved = any(r_ns >= rec.get("sent_ns", ns) for r_ns in tr.recent)
    if tr.book.verified and not moved:
        same = (snapshot.yes_bids == tr.book.yes_bids and snapshot.no_bids == tr.book.no_bids)
        if same:
            tr.checkpoint_ns = ns
        else:
            fail(tr, ns, "rest_mismatch", from_checkpoint=True)


def run_kalshi(pairs: list) -> dict:
    tickers = {r["kalshi_ticker"] for r in pairs}
    trackers = {t: Tracker(t, "kalshi", KalshiBook(t)) for t in tickers}
    sid_seq, sid_members, ws_seen = {}, defaultdict(set), False
    for rec in iter_lines("kalshi"):
        ns = rec["recv_ns"]
        if rec.get("kind") == "ws":
            ws_seen = True
            try:
                msg = json.loads(rec["raw"])
            except json.JSONDecodeError:
                continue
            kalshi_ws_dispatch(trackers, msg, ns, sid_seq, sid_members)
        elif rec.get("kind") == "rest_book" and rec.get("market") in trackers:
            tr = trackers[rec["market"]]
            advance_grid(tr, ns)
            tr.events += 1
            kalshi_rest_event(tr, rec, ws_seen)
            tr.last_ns = ns
        elif rec.get("kind") == "meta" and rec.get("event") == "disconnect":
            for tr in trackers.values():
                end_block(tr, ns, "disconnect")
    return trackers


def kalshi_ws_dispatch(trackers: dict, msg: dict, ns: int, sid_seq: dict, sid_members: dict) -> None:
    if msg.get("type") not in ("orderbook_snapshot", "orderbook_delta"):
        return
    ticker = (msg.get("msg") or {}).get("market_ticker")
    sid, seq = msg.get("sid"), msg.get("seq")
    sid_ok = True
    if msg["type"] == "orderbook_delta" and sid in sid_seq and seq != sid_seq[sid] + 1:
        sid_ok = False
        for other in sid_members[sid]:
            if other != ticker and other in trackers:
                end_block(trackers[other], ns, "seq_gap")
    sid_seq[sid] = seq
    if ticker not in trackers:
        return
    sid_members[sid].add(ticker)
    tr = trackers[ticker]
    advance_grid(tr, ns)
    tr.events += 1
    kalshi_ws_event(tr, msg, ns, sid_ok)
    tr.recent = [r for r in tr.recent if ns - r < 120 * 1_000_000_000] + [ns]
    tr.last_ns = ns


def poly_ws_event(tr: Tracker, ev: dict, ns: int) -> None:
    kind = ev.get("event_type")
    if kind == "book":
        end_block(tr, ns, "new_book")
        reason = tr.book.apply_book(ev)
        if reason:
            fail(tr, ns, reason)
        else:
            start_block(tr, ns)
            after_update(tr, ns)
    elif kind == "price_change":
        ts_ms = int(ev.get("timestamp") or 0)
        for change in ev.get("price_changes", []):
            if change.get("asset_id") != tr.key:
                continue
            tr.recent.append((change, ts_ms, ns))
            reason = tr.book.apply_price_change(change, ts_ms)
            if reason and reason != "unverified":
                fail(tr, ns, reason)
            elif not reason:
                check_hash(tr, change, ns)
                after_update(tr, ns)
    elif kind == "last_trade_price" and ev.get("price") is not None:
        tr.book.last_trade_price = str(ev["price"])
    elif kind == "tick_size_change" and ev.get("new_tick_size"):
        tr.book.tick = books.to_units(ev["new_tick_size"], books.PRICE_SCALE)


def check_hash(tr: Tracker, change: dict, ns: int) -> None:
    # The hash covers last_trade_price too, which moves on its own event, so a
    # mismatch only counts once the recipe has matched at least once on this stream.
    ours, theirs = tr.book.compute_hash(), change.get("hash")
    if not ours or not theirs:
        return
    if ours == theirs:
        tr.hash_calibrated = True
    elif tr.hash_calibrated:
        fail(tr, ns, "hash_mismatch")


def poly_rest_event(tr: Tracker, rec: dict) -> None:
    body, ns, sent_ns = rec.get("body") or {}, rec["recv_ns"], rec.get("sent_ns", rec["recv_ns"])
    if rec.get("http_status") != 200 or "bids" not in body:
        return
    buffered = [(c, ts) for c, ts, r_ns in tr.recent if r_ns >= sent_ns]
    if tr.book.verified:
        # Compare the live book against the snapshot with in-flight events replayed.
        candidate = PolyBook(tr.key, tick=tr.book.tick)
        reason = books.merge_snapshot(candidate, body, buffered)
        if reason:
            fail(tr, ns, f"snapshot:{reason}")
        elif candidate.bids != tr.book.bids or candidate.asks != tr.book.asks:
            fail(tr, ns, "snapshot_mismatch", from_checkpoint=True)
        else:
            tr.checkpoint_ns = ns
            copy_static(tr.book, body)
            return
    reason = books.merge_snapshot(tr.book, body, buffered)
    if reason:
        fail(tr, ns, f"resync:{reason}")
    else:
        start_block(tr, ns)
        after_update(tr, ns)


def copy_static(book: PolyBook, body: dict) -> None:
    for key in ("last_trade_price", "min_order_size"):
        if body.get(key) is not None:
            setattr(book, key, str(body[key]))
    if body.get("neg_risk") is not None:
        book.neg_risk = body["neg_risk"]


def run_polymarket(pairs: list) -> dict:
    tokens = {r["poly_yes_token_id"] for r in pairs} | {r["poly_no_token_id"] for r in pairs}
    trackers = {t: Tracker(t, "polymarket", PolyBook(t)) for t in tokens}
    for rec in iter_lines("polymarket"):
        ns = rec["recv_ns"]
        if rec.get("kind") == "ws":
            try:
                payload = json.loads(rec["raw"])
            except json.JSONDecodeError:
                continue
            # The subscribe reply is a list of book events; later frames are single.
            for ev in payload if isinstance(payload, list) else [payload]:
                token = ev.get("asset_id") or ""
                targets = [token] if token in trackers else [
                    c.get("asset_id") for c in ev.get("price_changes", []) if c.get("asset_id") in trackers]
                for t in dict.fromkeys(targets):
                    tr = trackers[t]
                    advance_grid(tr, ns)
                    tr.events += 1
                    poly_ws_event(tr, ev, ns)
                    trim_recent(tr, ns)
        elif rec.get("kind") == "rest_book" and rec.get("token") in trackers:
            tr = trackers[rec["token"]]
            advance_grid(tr, ns)
            tr.events += 1
            poly_rest_event(tr, rec)
            trim_recent(tr, ns)
        elif rec.get("kind") == "meta" and rec.get("event") == "disconnect":
            for tr in trackers.values():
                end_block(tr, ns, "disconnect")
    return trackers


def trim_recent(tr: Tracker, ns: int) -> None:
    # Keep two minutes of events, enough to cover any in-flight REST request.
    tr.recent = [r for r in tr.recent if ns - r[2] < 120 * 1_000_000_000]
    tr.last_ns = ns


def finish(trackers: dict) -> None:
    for tr in trackers.values():
        if tr.last_ns:
            advance_grid(tr, tr.last_ns)
            end_block(tr, tr.last_ns, "end_of_tape")


def verified_hours(tr: Tracker) -> float:
    return sum(b[3] - b[2] for b in tr.blocks) / NS_PER_HOUR


def summarise_pair(row: dict, k: dict, p: dict) -> dict:
    kt = k.get(row["kalshi_ticker"])
    py, pn = p.get(row["poly_yes_token_id"]), p.get(row["poly_no_token_id"])
    poly = [t for t in (py, pn) if t is not None]
    share = lambda trs, num, den: (sum(getattr(t, num) for t in trs) / max(1, sum(getattr(t, den) for t in trs)))
    return {
        "pair_id": row.get("pair_id", ""), "tier": row.get("tier", ""),
        "kalshi_ticker": row["kalshi_ticker"], "poly_condition_id": row.get("poly_condition_id", ""),
        "kalshi_verified_hours": round(verified_hours(kt), 3) if kt else 0.0,
        "poly_yes_verified_hours": round(verified_hours(py), 3) if py else 0.0,
        "poly_no_verified_hours": round(verified_hours(pn), 3) if pn else 0.0,
        "kalshi_events": kt.events if kt else 0, "poly_events": sum(t.events for t in poly),
        "kalshi_fail_share": round(share([kt], "failed", "events"), 4) if kt else 0.0,
        "poly_fail_share": round(share(poly, "failed", "events"), 4) if poly else 0.0,
        "kalshi_eligible_share": round(share([kt], "grid_eligible", "grid_verified"), 4) if kt else 0.0,
        "poly_eligible_share": round(share(poly, "grid_eligible", "grid_verified"), 4) if poly else 0.0,
    }


def write_outputs(pairs: list, k: dict, p: dict) -> list:
    OUT_DIR.mkdir(exist_ok=True)
    with (OUT_DIR / "qa_blocks.csv").open("w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["venue", "market", "start_ns", "end_ns", "reason_ended"])
        for tr in list(k.values()) + list(p.values()):
            w.writerows(tr.blocks)
    rows = [summarise_pair(r, k, p) for r in pairs]
    with (OUT_DIR / "qa_summary.csv").open("w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["pair_id"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def write_report(rows: list, k: dict, p: dict) -> str:
    reasons = defaultdict(int)
    for tr in list(k.values()) + list(p.values()):
        for b in tr.blocks:
            reasons[(b[0], b[4])] += 1
    covered = [r for r in rows if r["kalshi_verified_hours"] >= 12 and
               min(r["poly_yes_verified_hours"], r["poly_no_verified_hours"]) >= 12]
    poly_fail = [r["poly_fail_share"] for r in rows if r["poly_events"]]
    lines = [f"pairs: {len(rows)}",
             f"pairs with >= 12 verified hours on both venues: {len(covered)}",
             f"mean Polymarket QA failure share: {sum(poly_fail) / max(1, len(poly_fail)):.4f} "
             f"(kill criterion 0.20 per amendment 1(r))",
             f"kalshi ws frames seen: {'yes' if any(tr.book.sid for tr in k.values()) else 'no (REST-only blocks)'}",
             "", "block end reasons:"]
    lines += [f"  {v:>10} {r:<22} {n}" for (v, r), n in sorted(reasons.items())]
    text = "\n".join(lines) + "\n"
    (OUT_DIR / "qa_report.txt").write_text(text, encoding="utf-8", newline="\n")
    return text


def main() -> None:
    pairs = read_pairs()
    k, p = run_kalshi(pairs), run_polymarket(pairs)
    finish(k)
    finish(p)
    rows = write_outputs(pairs, k, p)
    print(write_report(rows, k, p))


if __name__ == "__main__":
    main()
