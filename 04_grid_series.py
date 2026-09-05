"""
EXPLORATORY step (prereg B, Tier 2 and Tier 3 pairs only; the confirmatory endpoint
died at kill criterion 1). One pass over the capture tapes that re-runs the QA
reconstruction of 02_qa_capture.py unchanged and, alongside it, writes out the
top-of-book series both venues displayed, so that 05_gaps.py can compute the
displayed after-fee gap at the decision times of amendment 1(l) without reading
the tapes again. The QA module is imported and its bookkeeping functions are
wrapped; nothing in it is edited.

Writes under outputs/analysis/ (prices in micro-dollars, sizes in micro-contracts,
books.PRICE_SCALE and books.SIZE_SCALE; an empty level is a blank field):
  kalshi_sweeps.csv        one row per 2 s /markets sweep (amendment 2(a)); a status other
                           than 200 is a hole for every ticker (2(c))
  kalshi_tob_2s.csv.gz     per ticker, on change only: best YES bid/ask with sizes as the
                           sweep showed them
  kalshi_depth_top.csv.gz  per ticker, on change only: best levels of the reconstructed
                           6 s depth book, with the QA verified flag at that moment
  poly_tob.csv.gz          per Polymarket token (YES and NO), on change only: best bid/ask
                           with sizes and the QA verified flag at that moment
  blocks.csv               verified blocks, same rule as outputs/qa_blocks.csv
  eligible_grid.csv        decision-grid points at which a market met rule 1(j)
  meta.json                run id, pilot end, grid step, pairs used, row counts

The verified flag on a row is what the QA believed when the row was written. A
snapshot mismatch ends a block retroactively at the last checkpoint (amendment
1(d)), so rows inside an excluded stretch still say verified. blocks.csv is the
authority: a state counts at time t only if t lies inside a verified block of
that market.
"""

import argparse
import csv
import gzip
import importlib
import json
import pathlib
import sys
import time

import books

qa = importlib.import_module("02_qa_capture")

OUT_DIR = pathlib.Path("outputs/analysis")
SLOW_POLL_NS = 5 * 1_000_000_000      # amendment 2(c): polls slower than 5 s are flagged


class Emitter:
    # Change-only CSV writers keyed by file name; state tuples compared per market.
    def __init__(self, out_dir: pathlib.Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir = out_dir
        self.files, self.writers, self.last, self.rows = {}, {}, {}, {}

    def open(self, name: str, header: list) -> None:
        path = self.out_dir / name
        f = (gzip.open(path, "wt", encoding="utf-8", newline="") if name.endswith(".gz")
             else path.open("w", encoding="utf-8", newline=""))
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        self.files[name], self.writers[name], self.rows[name] = f, w, 0

    def row(self, name: str, values: list) -> None:
        self.writers[name].writerow(values)
        self.rows[name] += 1

    def on_change(self, name: str, key: str, ns: int, state: tuple, extra: tuple = ()) -> None:
        if self.last.get((name, key)) == state:
            return
        self.last[(name, key)] = state
        self.row(name, [key, ns, *extra, *state])

    def close(self) -> None:
        for f in self.files.values():
            f.close()


def top_of_book(book) -> tuple:
    # (yes_bid, yes_bid_size, yes_ask, yes_ask_size) from either book class.
    bids, asks = books.bid_levels(book, "yes"), books.ask_levels(book, "yes")
    return (bids[0][0] if bids else "", bids[0][1] if bids else "",
            asks[0][0] if asks else "", asks[0][1] if asks else "")


def sweep_level(price_text, size_text, kind: str) -> tuple:
    # /markets gives "0.0000" for no bid and "1.0000" for no ask, with size "0.00".
    try:
        price = books.to_units(price_text, books.PRICE_SCALE)
        size = books.to_units(size_text, books.SIZE_SCALE)
    except (ValueError, TypeError):
        return ("", "")
    present = size > 0 and (0 < price < books.ONE_DOLLAR)
    return (price, size) if present else ("", "")


class Hooks:
    def __init__(self, em: Emitter, tickers: set, yes_tokens: set) -> None:
        self.em, self.tickers, self.yes_tokens = em, tickers, yes_tokens
        self.sweep_id = 0
        self.first_ns, self.last_ns, self.run_id = 0, 0, ""
        self.lines = 0
        self.bad_levels = 0
        self.t0 = time.time()

    def record_state(self, tr, ns: int) -> None:
        # Both Polymarket tokens are written: the NO leg of a gap is priced from the
        # captured NO-token book, not inferred from the YES book (05 reports how far
        # the two agree).
        name = "kalshi_depth_top.csv.gz" if tr.venue == "kalshi" else "poly_tob.csv.gz"
        verified = int(bool(tr.book.verified and tr.block_start_ns))
        self.em.on_change(name, tr.key, ns, (verified, *top_of_book(tr.book)))

    def record_sweep(self, rec: dict) -> None:
        self.sweep_id += 1
        recv = rec["recv_ns"]
        sent = rec.get("sent_ns") or recv
        status = rec.get("http_status")
        body = rec.get("body") or {}
        markets = body.get("markets") if status == 200 and isinstance(body, dict) else None
        markets = markets if isinstance(markets, list) else []
        rt_ms = round((recv - sent) / 1e6, 1)
        self.em.row("kalshi_sweeps.csv", [self.sweep_id, sent, recv, status, rec.get("requested"),
                                          len(markets), rt_ms, int(recv - sent > SLOW_POLL_NS)])
        for m in markets:
            ticker = m.get("ticker") if isinstance(m, dict) else None
            if ticker not in self.tickers:
                continue
            bid = sweep_level(m.get("yes_bid_dollars"), m.get("yes_bid_size_fp"), "bid")
            ask = sweep_level(m.get("yes_ask_dollars"), m.get("yes_ask_size_fp"), "ask")
            if bid == ("", "") and m.get("yes_bid_size_fp") not in (None, "0.00", "0", "0.0"):
                self.bad_levels += 1
            self.em.on_change("kalshi_tob_2s.csv.gz", ticker, recv, (*bid, *ask), extra=(self.sweep_id,))

    def iter_lines(self, orig, venue: str):
        for rec in orig(venue):
            ns = rec.get("recv_ns")
            if ns:
                self.first_ns = min(self.first_ns or ns, ns)
                self.last_ns = max(self.last_ns, ns)
            if not self.run_id and rec.get("run"):
                self.run_id = rec["run"]
            if venue == "kalshi" and rec.get("kind") == "rest_markets":
                self.record_sweep(rec)
            self.lines += 1
            if self.lines % 1_000_000 == 0:
                print(f"  {venue}: {self.lines / 1e6:.0f}M lines, {time.time() - self.t0:.0f} s", flush=True)
            yield rec


def install(hooks: Hooks) -> None:
    orig_update, orig_end, orig_iter = qa.update_liquidity, qa.end_block, qa.iter_lines

    def update_liquidity(tr, ns):
        orig_update(tr, ns)
        hooks.record_state(tr, ns)

    def end_block(tr, end_ns, reason):
        orig_end(tr, end_ns, reason)
        hooks.record_state(tr, end_ns)

    def iter_lines(venue):
        return hooks.iter_lines(orig_iter, venue)

    qa.update_liquidity, qa.end_block, qa.iter_lines = update_liquidity, end_block, iter_lines


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default="pairs.csv")
    ap.add_argument("--tiers", default="2,3", help="tiers whose tapes are used (default 2,3)")
    ap.add_argument("--capture-dir", default=None, help="override data/raw/capture (smoke tests)")
    ap.add_argument("--out", default=str(OUT_DIR))
    args = ap.parse_args()
    tiers = {t.strip() for t in args.tiers.split(",")}
    pairs = [r for r in qa.read_pairs(pathlib.Path(args.pairs)) if r.get("tier", "").strip() in tiers]
    if not pairs:
        raise SystemExit(f"no pairs with tier in {sorted(tiers)} in {args.pairs}")
    if args.capture_dir:
        qa.CAPTURE_DIR = pathlib.Path(args.capture_dir)
    out_dir = pathlib.Path(args.out)
    em = Emitter(out_dir)
    em.open("kalshi_sweeps.csv", ["sweep_id", "sent_ns", "recv_ns", "http_status", "requested",
                                  "returned", "rt_ms", "slow"])
    em.open("kalshi_tob_2s.csv.gz", ["ticker", "recv_ns", "sweep_id", "yes_bid", "yes_bid_sz",
                                     "yes_ask", "yes_ask_sz"])
    em.open("kalshi_depth_top.csv.gz", ["ticker", "recv_ns", "verified", "yes_bid", "yes_bid_sz",
                                        "yes_ask", "yes_ask_sz"])
    em.open("poly_tob.csv.gz", ["token", "recv_ns", "verified", "bid", "bid_sz", "ask", "ask_sz"])
    hooks = Hooks(em, {r["kalshi_ticker"] for r in pairs}, {r["poly_yes_token_id"] for r in pairs})
    install(hooks)

    print(f"pairs used: {len(pairs)} (tiers {sorted(tiers)}); replaying kalshi tape", flush=True)
    k = qa.run_kalshi(pairs)
    print(f"kalshi done after {time.time() - hooks.t0:.0f} s; replaying polymarket tape", flush=True)
    p = qa.run_polymarket(pairs)
    qa.finish(k)
    qa.finish(p)
    em.close()

    with (out_dir / "blocks.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["venue", "market", "start_ns", "end_ns", "reason_ended"])
        for tr in list(k.values()) + list(p.values()):
            w.writerows(tr.blocks)
    with (out_dir / "eligible_grid.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["venue", "market", "grid_index"])
        for tr in list(k.values()) + list(p.values()):
            for g in sorted(tr.eligible_grid):
                w.writerow([tr.venue, tr.key, g])
    pilot_end = max((tr.pilot_end_ns for tr in list(k.values()) + list(p.values())), default=0)
    meta = {
        "status": "exploratory (prereg B amendment 4(e); Tier 2 and 3 pairs, kill 1 fired)",
        "run_id": hooks.run_id, "pairs_file": args.pairs, "tiers": sorted(tiers), "pairs": len(pairs),
        "grid_ns": qa.GRID_NS, "pilot_end_ns": pilot_end, "first_ns": hooks.first_ns,
        "last_ns": hooks.last_ns, "sweeps": hooks.sweep_id, "slow_poll_ns": SLOW_POLL_NS,
        "lines_read": hooks.lines, "unparsed_sweep_levels": hooks.bad_levels, "rows": em.rows,
        "kalshi_ws_seen": any(tr.book.sid for tr in k.values()),
        "elapsed_s": round(time.time() - hooks.t0),
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps(meta, indent=1), flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    main()
