"""
Rebuilds both venues' books from the capture tapes and applies the QA rules of
prereg amendment 1 (seq continuity, delta validation, snapshot cutover,
crossed-book invariant), then walks the decision grid of 1(l): every 10 s after
the 2 h pilot, which pairs had a verified book on both venues and met the 1(j)
liquidity rule. Writes outputs/qa_blocks.csv (verified blocks),
outputs/qa_summary.csv (per pair coverage, failure shares, eligible decision
times) and outputs/qa_report.txt (the numbers behind kill criteria 1 and 2).
"""

import argparse
import csv
import datetime as dt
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
GRID_NS = 10 * 1_000_000_000
# Amendment 1(j): a pair is eligible at t when, through the 60 s before t, both
# venues showed a YES bid and a YES ask worth at least $50 at the best level.
ELIGIBLE_DOLLARS = 50
LIQ_WINDOW_NS = 60 * 1_000_000_000
# Amendment 1(h): the first two hours are a pilot and count for nothing.
PILOT_NS = 2 * 3600 * 1_000_000_000
# Without a WebSocket leg the Kalshi book is only known at REST snapshots; two
# snapshots up to 30 s apart are one block, more than that is a gap.
REST_MAX_GAP_NS = 30 * 1_000_000_000
NS_PER_HOUR = 3600 * 1_000_000_000
KILL_1_PAIRS = 30
KILL_2_HOURS = 12
KILL_2_FAIL_SHARE = 0.20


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
    pilot_end_ns: int = 0
    liq_since_ns: int = 0          # start of the current run of verified, liquid states
    hash_calibrated: bool = False
    recent: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    eligible_grid: set = field(default_factory=set)


def read_pairs(path: pathlib.Path) -> list:
    if not path.exists():
        raise SystemExit(f"{path} not found; pass --pairs for a file other than pairs.csv")
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def iter_lines(venue: str):
    # A hard kill leaves the last file without its gzip trailer; whatever was
    # flushed before that is still read and the truncation is reported.
    for path in sorted((CAPTURE_DIR / venue).glob("*.jsonl.gz")):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        continue
        except (EOFError, gzip.BadGzipFile, OSError) as exc:
            print(f"warning: {path.as_posix()} truncated ({type(exc).__name__}); lines before it were used")


def advance_grid(tr: Tracker, now_ns: int) -> None:
    # The state has not changed since the last event, so every grid point up
    # to `now_ns` sees the same book; count them in one go. Points inside the
    # pilot, or before any capture_start record, are skipped.
    if tr.next_grid_ns == 0:
        tr.next_grid_ns = (now_ns // GRID_NS + 1) * GRID_NS
        return
    while tr.next_grid_ns <= now_ns:
        g = tr.next_grid_ns
        tr.next_grid_ns += GRID_NS
        if not tr.pilot_end_ns or g < tr.pilot_end_ns:
            continue
        tr.grid_total += 1
        if tr.book.verified and tr.block_start_ns:
            tr.grid_verified += 1
            if tr.liq_since_ns and g - tr.liq_since_ns >= LIQ_WINDOW_NS:
                tr.grid_eligible += 1
                tr.eligible_grid.add(g // GRID_NS)


def liquid(book) -> bool:
    # 1(j): a YES bid and a YES ask, each worth at least $50 at the best level.
    for levels in (books.bid_levels(book, "yes"), books.ask_levels(book, "yes")):
        if not levels or books.cost_dollars(*levels[0]) < ELIGIBLE_DOLLARS:
            return False
    return True


def update_liquidity(tr: Tracker, ns: int) -> None:
    # After every event: liq_since_ns marks the start of the unbroken run of
    # verified, liquid states, or is zero when the current state is not one.
    if tr.book.verified and tr.block_start_ns and liquid(tr.book):
        if not tr.liq_since_ns:
            tr.liq_since_ns = ns
    else:
        tr.liq_since_ns = 0


def end_block(tr: Tracker, end_ns: int, reason: str) -> None:
    if tr.block_start_ns and end_ns > tr.block_start_ns:
        tr.blocks.append((tr.venue, tr.key, tr.block_start_ns, end_ns, reason))
    tr.block_start_ns = 0
    tr.liq_since_ns = 0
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


def meta_event(trackers: dict, rec: dict, ns: int, conn_tokens: dict | None = None) -> None:
    # capture_start fixes the pilot end for every tracker (the first one wins,
    # so smoke-test tapes must not share the directory); a disconnect ends the
    # blocks of the markets on that socket only.
    event = rec.get("event")
    if event == "capture_start":
        for tr in trackers.values():
            if not tr.pilot_end_ns:
                tr.pilot_end_ns = ns + PILOT_NS
    elif event == "connect" and conn_tokens is not None and "token_ids" in rec:
        conn_tokens[rec.get("conn")] = rec["token_ids"]
    elif event == "disconnect":
        keys = conn_tokens.get(rec.get("conn")) if conn_tokens else None
        for key in (list(trackers) if keys is None else keys):
            if key in trackers:
                advance_grid(trackers[key], ns)
                end_block(trackers[key], ns, "disconnect")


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
            apply_kalshi_rest(trackers[rec["market"]], rec, ws_seen)
        elif rec.get("kind") == "rest_orderbooks":
            orderbooks = (rec.get("body") or {}).get("orderbooks")
            if rec.get("http_status") != 200 or not isinstance(orderbooks, list):
                continue
            for entry in orderbooks:
                ticker = entry.get("ticker") if isinstance(entry, dict) else None
                if ticker in trackers:
                    market_rec = {"recv_ns": rec["recv_ns"], "sent_ns": rec.get("sent_ns"),
                                  "http_status": rec.get("http_status"), "body": entry}
                    apply_kalshi_rest(trackers[ticker], market_rec, ws_seen)
        # rest_markets is top of book only, so I leave it for later analysis.
        elif rec.get("kind") == "meta":
            meta_event(trackers, rec, ns)
    return trackers


def apply_kalshi_rest(tr: Tracker, rec: dict, ws_seen: bool) -> None:
    ns = rec["recv_ns"]
    advance_grid(tr, ns)
    tr.events += 1
    kalshi_rest_event(tr, rec, ws_seen)
    update_liquidity(tr, ns)
    tr.last_ns = ns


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
    update_liquidity(tr, ns)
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
        if reason == "ambiguous_cutover":
            return          # 1(c): cannot be ordered against the stream, so no verdict either way
        if reason:
            fail(tr, ns, f"snapshot:{reason}")
        elif candidate.bids != tr.book.bids or candidate.asks != tr.book.asks:
            fail(tr, ns, "snapshot_mismatch", from_checkpoint=True)
        else:
            tr.checkpoint_ns = ns
            copy_static(tr.book, body)
            return
    reason = books.merge_snapshot(tr.book, body, buffered)
    if reason == "ambiguous_cutover":
        return              # stays unverified until the next clean book event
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
    conn_tokens: dict = {}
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
                    update_liquidity(tr, ns)
                    trim_recent(tr, ns)
        elif rec.get("kind") == "rest_book" and rec.get("token") in trackers:
            tr = trackers[rec["token"]]
            advance_grid(tr, ns)
            tr.events += 1
            poly_rest_event(tr, rec)
            update_liquidity(tr, ns)
            trim_recent(tr, ns)
        elif rec.get("kind") == "meta":
            meta_event(trackers, rec, ns, conn_tokens)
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
    # Blocks are clipped to the part after the pilot (1(h)); with no
    # capture_start record on the tape nothing is clipped and the report says so.
    total = 0
    for _, _, start, end, _ in tr.blocks:
        total += max(0, end - max(start, tr.pilot_end_ns))
    return total / NS_PER_HOUR


def summarise_pair(row: dict, k: dict, p: dict) -> dict:
    kt = k.get(row["kalshi_ticker"])
    py, pn = p.get(row["poly_yes_token_id"]), p.get(row["poly_no_token_id"])
    poly = [t for t in (py, pn) if t is not None]
    share = lambda trs, num, den: (sum(getattr(t, num) for t in trs) / max(1, sum(getattr(t, den) for t in trs)))
    # Pair eligibility (1(j)) is joint: the Kalshi market and the Polymarket YES
    # token both liquid and verified at the same decision time.
    joint = kt.eligible_grid & py.eligible_grid if kt and py else set()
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
        "grid_points": kt.grid_total if kt else 0,
        "pair_eligible_points": len(joint),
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


def eligible_counts(rows: list, k: dict, p: dict) -> tuple:
    # (pairs eligible at one or more decision times, most pairs eligible at one time)
    ever, per_grid = 0, defaultdict(int)
    for r in rows:
        kt, py = k.get(r["kalshi_ticker"]), p.get(r["poly_yes_token_id"])
        joint = kt.eligible_grid & py.eligible_grid if kt and py else set()
        ever += bool(joint)
        for g in joint:
            per_grid[g] += 1
    return ever, max(per_grid.values(), default=0)


def kill_1_counts(pairs: list, k: dict, p: dict) -> tuple:
    # Kill criterion 1 counts Tier 1 pairs. A draft file has no tier filled at
    # all, so then every pair is counted and the report labels it as such; a
    # reviewed file with no Tier 1 pair counts zero, as the criterion says.
    filled = [r for r in pairs if r.get("tier", "").strip()]
    tier1 = [r for r in filled if r["tier"].strip() == "1"]
    rows, label = (tier1, "tier 1") if filled else (pairs, "all (no tiers assigned)")
    ever, most = eligible_counts(rows, k, p)
    return label, len(rows), ever, most


def write_report(pairs: list, rows: list, k: dict, p: dict) -> str:
    reasons = defaultdict(int)
    for tr in list(k.values()) + list(p.values()):
        for b in tr.blocks:
            reasons[(b[0], b[4])] += 1
    pilot_end = max((tr.pilot_end_ns for tr in list(k.values()) + list(p.values())), default=0)
    pilot_iso = (dt.datetime.fromtimestamp(pilot_end / 1e9, dt.timezone.utc).isoformat()
                 if pilot_end else "no capture_start record; nothing excluded, grid not counted")
    covered = [r for r in rows if r["kalshi_verified_hours"] >= KILL_2_HOURS and
               min(r["poly_yes_verified_hours"], r["poly_no_verified_hours"]) >= KILL_2_HOURS]
    poly_fail = [r["poly_fail_share"] for r in rows if r["poly_events"]]
    label, n_rows, ever, most = kill_1_counts(pairs, k, p)
    lines = [f"pairs: {len(rows)}",
             f"pilot end (1(h)): {pilot_iso}",
             f"decision grid points after the pilot: {max((r['grid_points'] for r in rows), default=0)}",
             f"kill 1 (needs {KILL_1_PAIRS} eligible pairs), counted over {label}, {n_rows} pairs:",
             f"  pairs eligible at one or more decision times: {ever}",
             f"  most pairs eligible at a single decision time: {most}",
             *[f"tier {t}, descriptive only (not kill 1): {n} pairs, {e} eligible at one or more "
               f"decision times, most at a single decision time {m}"
               for t in ("2", "3")
               for rows_t in [[r for r in pairs if r.get("tier", "").strip() == t]]
               for n, (e, m) in [(len(rows_t), eligible_counts(rows_t, k, p))] if n],
             f"kill 2: pairs with >= {KILL_2_HOURS} verified hours on both venues after the pilot: {len(covered)}",
             f"  mean Polymarket QA failure share: {sum(poly_fail) / max(1, len(poly_fail)):.4f} "
             f"(kill at {KILL_2_FAIL_SHARE:.2f})",
             f"kalshi ws frames seen: {'yes' if any(tr.book.sid for tr in k.values()) else 'no (REST-only blocks)'}",
             "", "block end reasons:"]
    lines += [f"  {v:>10} {r:<22} {n}" for (v, r), n in sorted(reasons.items())]
    text = "\n".join(lines) + "\n"
    (OUT_DIR / "qa_report.txt").write_text(text, encoding="utf-8", newline="\n")
    return text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default=str(PAIRS_PATH), help="pairs csv (pairs_draft.csv for a smoke test)")
    args = ap.parse_args()
    pairs = read_pairs(pathlib.Path(args.pairs))
    k, p = run_kalshi(pairs), run_polymarket(pairs)
    finish(k)
    finish(p)
    rows = write_outputs(pairs, k, p)
    print(write_report(pairs, rows, k, p))


if __name__ == "__main__":
    main()
