"""
Teardown (prereg B teardown section, amendment 5(h)). EXPLORATORY. Walks the signals
that 05_gaps.py selected (outputs/analysis/teardown_signals.json) by hand from the raw
tapes and writes outputs/analysis/teardown.md: for each selection, both venues' books
at the decision time, the next valid Kalshi sweep (was the gap present at both polls?),
and the fee arithmetic line by line. Every reconstruction failure is listed rather than
papered over. Nothing here changes any number in the gap tables; it is the audit trail
for a reader who wants to check one signal against the tapes.

Reminder that applies to every line printed: the two contracts of a Tier 2 or Tier 3
pair do not settle identically, so the "cf gap" is the after-fee gap IF both settled
the same way. It is not P&L and nothing was executed.
"""

import argparse
import csv
import datetime as dt
import gzip
import json
import pathlib
import re
import sys
from decimal import Decimal

import books
import fees
from books import PolyBook

CAPTURE_DIR = pathlib.Path("data/raw/capture")
ANALYSIS_DIR = pathlib.Path("outputs/analysis")
BACK_NS = 20 * 60 * 1_000_000_000    # look-back for the last Polymarket snapshot / Kalshi depth poll
FWD_NS = 60 * 1_000_000_000          # look-ahead for the next valid 2 s sweep
SLOW_MS = 5000                       # amendment 2(c)
LEVELS = 5
KIND_RE = re.compile(r'"kind":\s*"([a-z_]+)"')
RECV_RE = re.compile(r'"recv_ns":\s*(\d+)')
PRICE, SIZE, ONE = books.PRICE_SCALE, books.SIZE_SCALE, books.ONE_DOLLAR


def utc(ns) -> str:
    return dt.datetime.fromtimestamp(ns / 1e9, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " UTC"


def hour_name(ns: int) -> str:
    return dt.datetime.fromtimestamp(ns / 1e9, tz=dt.timezone.utc).strftime("%Y%m%d_%H")


def px(micro) -> str:
    return "-" if micro in ("", None) else f"{Decimal(int(micro)) / PRICE:.4f}"


def ct(micro) -> str:
    return "-" if micro in ("", None) else f"{Decimal(int(micro)) / SIZE:.2f}"


def has_field(line: str, key: str, value: str) -> bool:
    return f'"{key}": "{value}"' in line or f'"{key}":"{value}"' in line


class Need:
    # Everything one selection needs from the tapes, collected in a single pass per file.
    def __init__(self, sel: dict):
        self.sel = sel
        self.g = int(sel["g_ns"])
        self.ticker = sel["kalshi_ticker"]
        self.tokens = {"YES": sel["poly_yes_token_id"], "NO": sel["poly_no_token_id"]}
        self.sweep_at = None          # the rest_markets record 05 used
        self.sweeps_after = []        # rest_markets records after g (first few)
        self.depth = None             # (recv_ns, this ticker's orderbook) last depth poll <= g
        self.rest = {t: None for t in self.tokens.values()}   # (sent_ns, recv_ns, body)
        self.ws = {t: [] for t in self.tokens.values()}       # (recv_ns, event)
        self.failures = []

    def window(self, recv: int) -> bool:
        return self.g - BACK_NS <= recv <= self.g + FWD_NS


def hours_for(needs: list) -> list:
    names = set()
    for n in needs:
        for ns in (n.g - BACK_NS, n.g, n.g + FWD_NS):
            names.add(hour_name(ns))
    return sorted(names)


def scan_kalshi(needs: list) -> None:
    for name in hours_for(needs):
        path = CAPTURE_DIR / "kalshi" / f"{name}.jsonl.gz"
        if not path.exists():
            continue
        print(f"  kalshi {name}", flush=True)
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                m = RECV_RE.search(line)
                k = KIND_RE.search(line)
                if not m or not k:
                    continue
                recv, kind = int(m.group(1)), k.group(1)
                for n in needs:
                    if not n.window(recv):
                        continue
                    if kind == "rest_markets":
                        if recv == int(n.sel["k_recv_ns"]):
                            n.sweep_at = json.loads(line)
                        elif recv > n.g and len(n.sweeps_after) < 6:
                            n.sweeps_after.append(json.loads(line))
                    elif kind == "rest_orderbooks" and recv <= n.g and has_field(line, "ticker", n.ticker):
                        rec = json.loads(line)
                        if rec.get("http_status") != 200:
                            continue
                        for ob in (rec.get("body") or {}).get("orderbooks") or []:
                            if ob.get("ticker") == n.ticker and (n.depth is None or recv >= n.depth[0]):
                                n.depth = (recv, ob)


def scan_polymarket(needs: list) -> None:
    for name in hours_for(needs):
        path = CAPTURE_DIR / "polymarket" / f"{name}.jsonl.gz"
        if not path.exists():
            continue
        print(f"  polymarket {name}", flush=True)
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                m = RECV_RE.search(line)
                k = KIND_RE.search(line)
                if not m or not k:
                    continue
                recv, kind = int(m.group(1)), k.group(1)
                for n in needs:
                    if not n.window(recv):
                        continue
                    for tok in n.tokens.values():
                        if tok not in line:
                            continue
                        if kind == "rest_book" and recv <= n.g and has_field(line, "token", tok):
                            rec = json.loads(line)
                            if rec.get("http_status") == 200 and "bids" in (rec.get("body") or {}):
                                if n.rest[tok] is None or recv >= n.rest[tok][1]:
                                    n.rest[tok] = (int(rec.get("sent_ns") or recv), recv, rec["body"])
                        elif kind == "ws":
                            rec = json.loads(line)
                            raw = rec.get("raw")
                            if isinstance(raw, str):
                                try:
                                    raw = json.loads(raw)
                                except json.JSONDecodeError:
                                    continue
                            for ev in raw if isinstance(raw, list) else [raw]:
                                if isinstance(ev, dict) and event_touches(ev, tok):
                                    n.ws[tok].append((recv, ev))


def event_touches(ev: dict, tok: str) -> bool:
    if ev.get("asset_id") == tok:
        return True
    return any(c.get("asset_id") == tok for c in ev.get("price_changes") or [] if isinstance(c, dict))


def changes_for(ev: dict, tok: str) -> list:
    ts = int(ev.get("timestamp") or 0)
    if ev.get("event_type") != "price_change":
        return []
    return [(c, ts) for c in ev.get("price_changes") or [] if c.get("asset_id") == tok]


def rebuild_poly(need: Need, tok: str, t_ns: int, label: str):
    # Seed = the latest full snapshot at or before t_ns, either a REST /book reply (in-flight
    # stream events merged the way the QA does it) or a stream "book" event (the QA seeds from
    # those too), then the stream forward to t_ns. Returns (book, seed description, events
    # applied) or None. Failures are recorded, not hidden.
    events = sorted(need.ws[tok], key=lambda x: x[0])
    ws_books = [(r, ev) for r, ev in events if r <= t_ns and ev.get("event_type") == "book" and ev.get("asset_id") == tok]
    rest = need.rest.get(tok)
    if rest is not None and rest[1] > t_ns:
        rest = None
    if rest is None and not ws_books:
        need.failures.append(f"{label}: no REST /book reply or stream book snapshot within {BACK_NS // 60_000_000_000} min before t0")
        return None
    book = PolyBook(tok)
    if ws_books and (rest is None or ws_books[-1][0] > rest[1]):
        recv, ev = ws_books[-1]
        book.apply_book(ev)
        seed = f"stream book snapshot received {utc(recv)} ({(t_ns - recv) / 1e9:.1f} s before)"
    else:
        sent, recv, body = rest
        buffered = [c for r, ev in events if sent <= r <= recv for c in changes_for(ev, tok)]
        reason = books.merge_snapshot(book, body, buffered)
        if reason:
            need.failures.append(f"{label}: merge_snapshot said '{reason}'; the REST reply is applied without the in-flight events")
            book = PolyBook(tok)
            book.apply_book(body)
        seed = f"REST /book reply received {utc(recv)} ({(t_ns - recv) / 1e9:.1f} s before)"
    n_applied = 0
    for r, ev in events:
        if recv < r <= t_ns:
            if ev.get("event_type") == "book" and ev.get("asset_id") == tok:
                book.apply_book(ev)
                n_applied += 1
            for c, ts in changes_for(ev, tok):
                out = book.apply_price_change(c, ts)
                n_applied += 1
                if out:
                    need.failures.append(f"{label}: price_change at {utc(r)} returned '{out}'")
    return book, seed, n_applied


def levels_table(book, side_name: str) -> str:
    bids = books.bid_levels(book, "yes")[:LEVELS]
    asks = books.ask_levels(book, "yes")[:LEVELS]
    lines = [f"| {side_name} bid | size | {side_name} ask | size |", "|---|---|---|---|"]
    for i in range(max(len(bids), len(asks), 1)):
        b = bids[i] if i < len(bids) else ("", "")
        a = asks[i] if i < len(asks) else ("", "")
        lines.append(f"| {px(b[0])} | {ct(b[1])} | {px(a[0])} | {ct(a[1])} |")
    return "\n".join(lines)


def kalshi_depth_table(ob: dict) -> str:
    fp = ob.get("orderbook_fp") or {}
    yes = sorted(((books.to_units(p, PRICE), books.to_units(s, SIZE)) for p, s in fp.get("yes_dollars") or []), reverse=True)
    no = sorted(((books.to_units(p, PRICE), books.to_units(s, SIZE)) for p, s in fp.get("no_dollars") or []), reverse=True)
    lines = ["| YES bid | size | NO bid | size | implied YES ask (1 - NO bid) |", "|---|---|---|---|---|"]
    for i in range(max(len(yes), len(no), 1)):
        y = yes[i] if i < len(yes) else ("", "")
        n = no[i] if i < len(no) else ("", "")
        implied = px(ONE - n[0]) if n[0] != "" else "-"
        lines.append(f"| {px(y[0])} | {ct(y[1])} | {px(n[0])} | {ct(n[1])} | {implied} |")
    best_bid = yes[0] if yes else None
    best_ask = (ONE - no[0][0], no[0][1]) if no else None
    return "\n".join(lines[:LEVELS + 2]), best_bid, best_ask


def sweep_quotes(rec: dict, ticker: str) -> dict | None:
    for m in (rec.get("body") or {}).get("markets") or []:
        if m.get("ticker") == ticker:
            return m
    return None


def sweep_valid(rec: dict) -> tuple:
    rt_ms = (rec["recv_ns"] - int(rec.get("sent_ns") or rec["recv_ns"])) / 1e6
    body = rec.get("body") or {}
    returned = len(body.get("markets") or []) if isinstance(body, dict) else 0
    ok = rec.get("http_status") == 200 and returned == rec.get("requested") and rt_ms <= SLOW_MS
    return ok, rt_ms, returned


def level(text_price, text_size) -> tuple:
    try:
        p, s = books.to_units(text_price, PRICE), books.to_units(text_size, SIZE)
    except (ValueError, TypeError):
        return None
    return (p, s) if s > 0 and 0 < p < ONE else None


def arithmetic(direction: str, q: int, a: int, n: int, rate: Decimal, venue_a: str, venue_n: str) -> tuple:
    # Returns (lines, cf_gap_micro, cf_gap_cent). Kalshi leg is the one on Kalshi.
    C = Decimal(q) / SIZE
    A, N = Decimal(a) / PRICE, Decimal(n) / PRICE
    gross = C * (1 - A - N)
    if venue_a == "kalshi":
        fk = fees.kalshi_taker_fee(C, A, "micro")
        fkc = fees.kalshi_taker_fee(C, A, "cent")
        fp = fees.poly_taker_fee(C, N, rate)
        fk_line = f"F_Kalshi = ceil_1e-6(0.07 x {C} x {A} x {1 - A}) = ${fk} (cent rounding: ${fkc})"
        fp_line = f"F_Polymarket = ceil_1e-6({C} x {rate} x {N} x {1 - N}) = ${fp}"
    else:
        fk = fees.kalshi_taker_fee(C, N, "micro")
        fkc = fees.kalshi_taker_fee(C, N, "cent")
        fp = fees.poly_taker_fee(C, A, rate)
        fk_line = f"F_Kalshi = ceil_1e-6(0.07 x {C} x {N} x {1 - N}) = ${fk} (cent rounding: ${fkc})"
        fp_line = f"F_Polymarket = ceil_1e-6({C} x {rate} x {A} x {1 - A}) = ${fp}"
    cf, cfc = gross - fk - fp, gross - fkc - fp
    cost = C * (A + N) + fk + fp
    lines = [
        f"direction {direction}: buy YES on {venue_a} at {A} and NO on {venue_n} at {N}; q = {C} contracts",
        f"gross = {C} x (1 - {A} - {N}) = {C} x {1 - A - N} = ${gross}",
        fk_line, fp_line,
        f"cf gap = {gross} - {fk} - {fp} = ${cf} (cent rounding: ${cfc})",
        f"cost = {C} x ({A} + {N}) + {fk} + {fp} = ${cost}; cf gap per dollar = {(cf / cost).quantize(Decimal('0.000001')) if cost else 'n/a'}",
    ]
    return lines, cf, cfc


def walk(need: Need, rates: dict, out: list) -> None:
    sel = need.sel
    g = need.g
    out.append(f"## {sel.get('role')} (pool: {sel.get('pool', '?')}): pair {sel.get('pair_id')}, tier {sel.get('tier')}")
    out.append(f"Kalshi `{need.ticker}`; Polymarket YES `{need.tokens['YES'][:12]}...`, NO `{need.tokens['NO'][:12]}...`.  ")
    out.append(f"Decision time t0 = {utc(g)} (grid point {g}); eligible under 1(j): {sel.get('eligible')}.  ")
    out.append("The two contracts do not settle identically. Every dollar figure below is the counterfactual "
               "gap if they did, not P&L; nothing was executed.")
    out.append("")
    # Kalshi sweep
    out.append("### Kalshi, the 2 s sweep 05 used")
    if need.sweep_at is None:
        need.failures.append("Kalshi: the sweep record at k_recv_ns was not found in the tape")
        m = None
    else:
        ok, rt_ms, returned = sweep_valid(need.sweep_at)
        out.append(f"Sweep received {utc(need.sweep_at['recv_ns'])}, HTTP {need.sweep_at.get('http_status')}, "
                   f"{returned} of {need.sweep_at.get('requested')} markets, round trip {rt_ms:.0f} ms, valid: {ok}.  ")
        m = sweep_quotes(need.sweep_at, need.ticker)
        if m is None:
            need.failures.append("Kalshi: the ticker was not in the sweep 05 used")
        else:
            out.append(f"Displayed: YES bid {m.get('yes_bid_dollars')} x {m.get('yes_bid_size_fp')}, "
                       f"YES ask {m.get('yes_ask_dollars')} x {m.get('yes_ask_size_fp')}, "
                       f"NO bid {m.get('no_bid_dollars')}, NO ask {m.get('no_ask_dollars')}.  ")
            q = sel.get("quotes", {})
            same = (px(q.get("yes_bid_K")) == f"{Decimal(m.get('yes_bid_dollars') or 0):.4f}" or (q.get("yes_bid_K") in ("", None) and level(m.get("yes_bid_dollars"), m.get("yes_bid_size_fp")) is None)) and \
                   (px(q.get("yes_ask_K")) == f"{Decimal(m.get('yes_ask_dollars') or 0):.4f}" or (q.get("yes_ask_K") in ("", None) and level(m.get("yes_ask_dollars"), m.get("yes_ask_size_fp")) is None))
            out.append(f"Agrees with the state in teardown_signals.json (YES bid {px(q.get('yes_bid_K'))}, YES ask {px(q.get('yes_ask_K'))}): {same}.  ")
            if not same:
                need.failures.append("Kalshi: sweep quotes differ from the state 05 recorded")
    out.append("")
    # Kalshi depth
    out.append("### Kalshi, last 6 s depth poll at or before t0")
    if need.depth is None:
        need.failures.append("Kalshi: no depth poll for the ticker within the look-back window")
    else:
        table, best_bid, best_ask = kalshi_depth_table(need.depth[1])
        out.append(f"Received {utc(need.depth[0])}, {(g - need.depth[0]) / 1e9:.1f} s before t0.  ")
        out.append(table)
        if m is not None:
            sb = level(m.get("yes_bid_dollars"), m.get("yes_bid_size_fp"))
            sa = level(m.get("yes_ask_dollars"), m.get("yes_ask_size_fp"))
            out.append("")
            out.append(f"Depth top vs sweep: YES bid {px(best_bid[0]) if best_bid else '-'} vs {px(sb[0]) if sb else '-'}; "
                       f"YES ask {px(best_ask[0]) if best_ask else '-'} vs {px(sa[0]) if sa else '-'}.  ")
    out.append("")
    # Polymarket books
    poly_books = {}
    for side, tok in need.tokens.items():
        out.append(f"### Polymarket {side} token at t0")
        res = rebuild_poly(need, tok, g, f"Polymarket {side}")
        poly_books[side] = res[0] if res else None
        if res is None:
            out.append("Not reconstructable (see failures).")
        else:
            book, seed, n_ev = res
            out.append(f"Seeded from {seed}, then {n_ev} stream events for this token up to t0.  ")
            out.append(levels_table(book, side))
        out.append("")
    q = sel.get("quotes", {})
    if poly_books.get("YES") is not None and poly_books.get("NO") is not None:
        yb, ya = books.bid_levels(poly_books["YES"], "yes"), books.ask_levels(poly_books["YES"], "yes")
        na = books.ask_levels(poly_books["NO"], "yes")
        out.append(f"Rebuilt tops: YES bid {px(yb[0][0]) if yb else '-'}, YES ask {px(ya[0][0]) if ya else '-'}, NO ask {px(na[0][0]) if na else '-'}; "
                   f"05 recorded YES bid {px(q.get('bid_YES_P'))}, YES ask {px(q.get('ask_YES_P'))}, NO ask {px(q.get('ask_NO_P'))}.  ")
        mirror = (na and yb and na[0][0] == ONE - yb[0][0])
        out.append(f"Mirror check (NO ask == 1 - YES bid) at t0: {bool(mirror)}.  ")
        agree = (px(q.get("bid_YES_P")) == (px(yb[0][0]) if yb else "-") and px(q.get("ask_YES_P")) == (px(ya[0][0]) if ya else "-")
                 and px(q.get("ask_NO_P")) == (px(na[0][0]) if na else "-"))
        if not agree:
            need.failures.append("Polymarket: rebuilt tops differ from the state 05 recorded (the QA's block logic may have excluded or re-seeded the book)")
    out.append("")
    # Arithmetic
    out.append("### Fee arithmetic (1(f), 1(l)) for the direction 05 chose")
    direction = sel.get("best_dir") or ""
    rate = Decimal(str(rates.get(sel.get("pair_id"), "0") or "0"))
    if direction in ("KP", "PK") and q:
        try:
            if direction == "KP":
                a, n, qty = int(q["yes_ask_K"]), int(q["ask_NO_P"]), int(sel["q"])
                lines, cf, cfc = arithmetic("KP", qty, a, n, rate, "kalshi", "polymarket")
            else:
                a, n, qty = int(q["ask_YES_P"]), ONE - int(q["yes_bid_K"]), int(sel["q"])
                lines, cf, cfc = arithmetic("PK", qty, a, n, rate, "polymarket", "kalshi")
            out.extend(f"- {ln}" for ln in lines)
            rec = Decimal(str(sel.get("cf_gap_micro", "0")))
            out.append(f"- 05 recorded cf gap ${rec}; recomputed here ${cf}: {'agree' if rec == cf else 'DIFFER'}.")
            if rec != cf:
                need.failures.append("arithmetic: recomputed cf gap differs from 05")
        except (KeyError, ValueError, TypeError) as exc:
            need.failures.append(f"arithmetic: missing field {exc}")
    else:
        out.append("No direction recorded (Tier 3 rows carry none by design).")
    out.append("")
    # Next valid sweep
    out.append("### The next valid 2 s sweep after t0")
    nxt = None
    for rec in need.sweeps_after:
        ok, rt_ms, returned = sweep_valid(rec)
        if ok:
            nxt = rec
            break
    if nxt is None:
        out.append(f"No valid sweep within {FWD_NS // 1_000_000_000} s after t0 among {len(need.sweeps_after)} records seen (hole).")
        need.failures.append("Kalshi: no valid sweep after t0 in the window")
    else:
        m2 = sweep_quotes(nxt, need.ticker)
        t1 = nxt["recv_ns"]
        out.append(f"Received {utc(t1)}, {(t1 - g) / 1e9:.1f} s after t0.  ")
        if m2 is None:
            need.failures.append("Kalshi: ticker missing from the next sweep")
        else:
            out.append(f"Displayed: YES bid {m2.get('yes_bid_dollars')} x {m2.get('yes_bid_size_fp')}, "
                       f"YES ask {m2.get('yes_ask_dollars')} x {m2.get('yes_ask_size_fp')}.  ")
            yes_b = level(m2.get("yes_bid_dollars"), m2.get("yes_bid_size_fp"))
            yes_a = level(m2.get("yes_ask_dollars"), m2.get("yes_ask_size_fp"))
            r_yes = rebuild_poly(need, need.tokens["YES"], t1, "Polymarket YES at next sweep")
            r_no = rebuild_poly(need, need.tokens["NO"], t1, "Polymarket NO at next sweep")
            b_yes = r_yes[0] if r_yes else None
            b_no = r_no[0] if r_no else None
            if direction == "KP" and yes_a and b_no is not None and books.ask_levels(b_no, "yes"):
                na = books.ask_levels(b_no, "yes")[0]
                qty = min(yes_a[1], na[1])
                lines, cf, _ = arithmetic("KP", qty, yes_a[0], na[0], rate, "kalshi", "polymarket")
                out.extend(f"- {ln}" for ln in lines)
                out.append(f"- Present at both polls (cf gap > 0 at t0 and at the next valid sweep): {cf > 0}. "
                           "Continuity between the two polls is unknown.")
            elif direction == "PK" and yes_b and b_yes is not None and books.ask_levels(b_yes, "yes"):
                ya = books.ask_levels(b_yes, "yes")[0]
                qty = min(ya[1], yes_b[1])
                lines, cf, _ = arithmetic("PK", qty, ya[0], ONE - yes_b[0], rate, "polymarket", "kalshi")
                out.extend(f"- {ln}" for ln in lines)
                out.append(f"- Present at both polls (cf gap > 0 at t0 and at the next valid sweep): {cf > 0}. "
                           "Continuity between the two polls is unknown.")
            else:
                out.append("- One of the quotes needed for the same direction is absent at the next sweep: not present at both polls.")
    out.append("")
    out.append("### Reconstruction failures")
    out.extend(f"- {f}" for f in need.failures) if need.failures else out.append("- none")
    out.append("")


def main() -> None:
    global CAPTURE_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--selections", default=str(ANALYSIS_DIR / "teardown_signals.json"))
    ap.add_argument("--pairs", default="pairs.csv")
    ap.add_argument("--capture-dir", default=str(CAPTURE_DIR))
    ap.add_argument("--out", default=str(ANALYSIS_DIR / "teardown.md"))
    args = ap.parse_args()
    CAPTURE_DIR = pathlib.Path(args.capture_dir)
    sels = json.loads(pathlib.Path(args.selections).read_text(encoding="utf-8"))
    rates = {r["pair_id"]: r.get("poly_fee_rate") or "0" for r in csv.DictReader(open(args.pairs, encoding="utf-8"))}
    needs = [Need(s) for s in sels if s.get("g_ns") is not None]
    statements = [s for s in sels if s.get("g_ns") is None]
    print(f"{len(needs)} selections to walk, {len(statements)} statements", flush=True)
    scan_kalshi(needs)
    scan_polymarket(needs)
    out = ["# Teardown of the selected signals (EXPLORATORY; prereg B teardown section, amendment 5(h))", "",
           "Selections from `teardown_signals.json` (05_gaps.py), books rebuilt from the raw tapes by "
           "`06_teardown.py`. Prices in dollars, sizes in contracts. The two contracts of each pair do not "
           "settle identically: every gap is the counterfactual under common resolution, never P&L, and nothing "
           "was executed. Whether the gap was present at the next valid poll is stated per signal; the adjacency "
           "counts in gaps_report.md are the authority for that statistic.", ""]
    for n in needs:
        walk(n, rates, out)
    for s in statements:
        out.append(f"## {s.get('role')}")
        out.append(s.get("status", ""))
        out.append("")
    pathlib.Path(args.out).write_text("\n".join(out), encoding="utf-8")
    fails = sum(len(n.failures) for n in needs)
    print(f"wrote {args.out}; {fails} reconstruction failures listed", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    main()
