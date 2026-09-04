"""
Offline checks for books.py and fees.py on hand-written message sequences and
the fee tables in the 2022 Kalshi filing. Run `python tests.py`; exits 1 on the
first failed assert.
"""

import gzip
import importlib
import json
import pathlib
import shutil
import sys
import tempfile
from decimal import Decimal

import books
import fees
from books import KalshiBook, PolyBook, PRICE_SCALE, SIZE_SCALE

PROBE_DIR = pathlib.Path("data/raw/probe_20260903")
D = Decimal


def price(text: str) -> int:
    return books.to_units(text, PRICE_SCALE)


def size(text: str) -> int:
    return books.to_units(text, SIZE_SCALE)


def test_kalshi_snapshot_and_deltas() -> None:
    b = KalshiBook("T")
    snap = {"yes_dollars_fp": [["0.4000", "10.00"], ["0.4200", "13.00"]],
            "no_dollars_fp": [["0.5600", "17.00"]]}
    assert b.apply_snapshot(snap, seq=2, sid=1) == ""
    assert b.verified and b.seq == 2
    assert books.best_yes_bid(b) == price("0.42")
    assert books.best_yes_ask(b) == price("0.44")   # 1 - best NO bid
    assert books.best_no_ask(b) == price("0.58")    # 1 - best YES bid
    # add to an existing level, then remove one entirely
    assert b.apply_delta({"price_dollars": "0.420", "delta_fp": "7.00", "side": "yes"}, seq=3) == ""
    assert b.yes_bids[price("0.42")] == size("20")
    assert b.apply_delta({"price_dollars": "0.4000", "delta_fp": "-10.00", "side": "yes"}, seq=4) == ""
    assert price("0.40") not in b.yes_bids
    # over-removal is a data error
    assert b.apply_delta({"price_dollars": "0.5600", "delta_fp": "-18.00", "side": "no"}, seq=5).startswith("negative_level")
    assert not b.verified


def test_kalshi_seq_skip() -> None:
    b = KalshiBook("T")
    b.apply_snapshot({"yes_dollars_fp": [["0.5000", "5.00"]]}, seq=10, sid=3)
    assert b.apply_delta({"price_dollars": "0.5000", "delta_fp": "1.00", "side": "yes"}, seq=11) == ""
    reason = b.apply_delta({"price_dollars": "0.5000", "delta_fp": "1.00", "side": "yes"}, seq=13)
    assert reason == "seq_gap:11->13", reason
    assert not b.verified
    # the delta after the gap is not applied and the book stays unverified
    assert b.apply_delta({"price_dollars": "0.5000", "delta_fp": "1.00", "side": "yes"}, seq=14) == "unverified"
    assert b.yes_bids[price("0.50")] == size("6")
    # a new snapshot re-verifies
    assert b.apply_snapshot({"yes_dollars_fp": [["0.5000", "9.00"]]}, seq=20, sid=3) == ""
    assert b.verified and b.yes_bids[price("0.50")] == size("9")


def test_kalshi_rest_and_crossed() -> None:
    b = KalshiBook("T")
    assert b.apply_rest({"orderbook_fp": {"yes_dollars": [["0.4000", "10.00"]],
                                          "no_dollars": [["0.5500", "3.00"]]}}) == ""
    assert not books.is_crossed(b)                      # 0.40 + 0.55 <= 1
    b.apply_rest({"orderbook_fp": {"yes_dollars": [["0.4600", "1.00"]], "no_dollars": [["0.5500", "3.00"]]}})
    assert books.is_crossed(b)                          # 0.46 + 0.55 > 1
    b.apply_rest({"orderbook_fp": {"yes_dollars": [["0.4500", "1.00"]], "no_dollars": [["0.5500", "3.00"]]}})
    assert not books.is_crossed(b)                      # exactly 1.00 is allowed by 1(g)
    b.apply_rest({"orderbook_fp": {"yes_dollars": [], "no_dollars": None}})
    assert books.best_yes_ask(b) is None and not books.is_crossed(b)


def test_qa_kalshi_batch_orderbooks() -> None:
    qa = importlib.import_module("02_qa_capture")
    temp_dir = pathlib.Path(tempfile.mkdtemp())
    old_capture_dir = qa.CAPTURE_DIR
    try:
        qa.CAPTURE_DIR = temp_dir
        kalshi_dir = temp_dir / "kalshi"
        kalshi_dir.mkdir()
        path = kalshi_dir / "20260904_00.jsonl.gz"

        def entry(ticker: str, yes_price: str, no_price: str) -> dict:
            return {"ticker": ticker, "orderbook_fp": {
                "yes_dollars": [[yes_price, "120.00"]],
                "no_dollars": [[no_price, "130.00"]]}}

        first = 1_000_000_000
        second = first + 6 * 1_000_000_000
        third = second + 60 * 1_000_000_000
        records = [
            {"kind": "meta", "event": "capture_start", "recv_ns": 0},
            {"kind": "rest_orderbooks", "recv_ns": first, "sent_ns": first - 1,
             "http_status": 200,
             "body": {"orderbooks": [entry("T1", "0.4500", "0.5000"),
                                      entry("T2", "0.4400", "0.5100")]}},
            {"kind": "rest_markets", "recv_ns": 2, "http_status": 200,
             "body": {"markets": [{"ticker": "T1"}, {"ticker": "T2"}]}},
            {"kind": "rest_orderbooks", "recv_ns": second, "sent_ns": second - 1,
             "http_status": 200, "body": {"orderbooks": [entry("T1", "0.4600", "0.4900"),
                                                            entry("T2", "0.4300", "0.5200")]}},
            {"kind": "rest_orderbooks", "recv_ns": third, "sent_ns": third - 1,
             "http_status": 200, "body": {"orderbooks": [entry("T1", "0.4700", "0.4800"),
                                                            entry("T2", "0.4200", "0.5300")]}}
        ]
        with gzip.open(path, "wt", encoding="utf-8", newline="\n") as f:
            for record in records:
                f.write(json.dumps(record) + "\n")

        trackers = qa.run_kalshi([{"kalshi_ticker": "T1"}, {"kalshi_ticker": "T2"}])
        qa.finish(trackers)
        expected = {"T1": ("0.4700", "0.4800"), "T2": ("0.4200", "0.5300")}
        for ticker, tr in trackers.items():
            yes_price, no_price = expected[ticker]
            assert tr.events == 3
            assert tr.book.yes_bids == {price(yes_price): size("120.00")}
            assert tr.book.no_bids == {price(no_price): size("130.00")}
            # The 60 s gap ends the first block; the block that starts at the
            # last snapshot has no duration and is dropped, as on a real tape.
            assert len(tr.blocks) == 1, tr.blocks
            assert tr.blocks[0][4] == "poll_gap"
            assert tr.blocks[0][2] == first and tr.blocks[0][3] == second
    finally:
        qa.CAPTURE_DIR = old_capture_dir
        shutil.rmtree(temp_dir)


def test_poly_book_and_price_change() -> None:
    b = PolyBook("TOK")
    book = {"market": "0xm", "asset_id": "TOK", "timestamp": "1000", "hash": "h0", "tick_size": "0.01",
            "bids": [{"price": "0.40", "size": "100"}, {"price": "0.48", "size": "30"}],
            "asks": [{"price": "0.60", "size": "50"}, {"price": "0.52", "size": "20"}]}
    assert b.apply_book(book) == ""
    assert books.best_yes_ask(b) == price("0.52") and books.best_yes_bid(b) == price("0.48")
    assert books.best_no_ask(b) == price("0.52")        # 1 - best bid
    # add a level
    ch = {"asset_id": "TOK", "price": "0.50", "size": "10", "side": "SELL", "best_bid": "0.48", "best_ask": "0.50"}
    assert b.apply_price_change(ch, 1001) == ""
    assert b.asks[price("0.50")] == size("10")
    # zero it again
    ch = {"asset_id": "TOK", "price": "0.50", "size": "0", "side": "SELL", "best_bid": "0.48", "best_ask": "0.52"}
    assert b.apply_price_change(ch, 1002) == ""
    assert price("0.50") not in b.asks and b.verified
    # top-of-book disagreement with the venue marks the book unverified
    ch = {"asset_id": "TOK", "price": "0.49", "size": "5", "side": "BUY", "best_bid": "0.48", "best_ask": "0.52"}
    assert b.apply_price_change(ch, 1003) == "top_mismatch:best_bid"
    assert not b.verified
    # off-tick price and wrong asset
    b.apply_book(book)
    assert b.apply_price_change({"asset_id": "TOK", "price": "0.505", "size": "1", "side": "BUY"}, 1004) == "bad_level"
    b.apply_book(book)
    assert b.apply_price_change({"asset_id": "OTHER", "price": "0.50", "size": "1", "side": "BUY"}, 1005) == "wrong_asset"
    assert b.verified


def test_poly_crossed_and_merge() -> None:
    b = PolyBook("TOK")
    b.apply_book({"bids": [{"price": "0.50", "size": "1"}], "asks": [{"price": "0.49", "size": "1"}], "tick_size": "0.01"})
    assert books.is_crossed(b)
    snap = {"asset_id": "TOK", "timestamp": "2000", "tick_size": "0.01",
            "bids": [{"price": "0.40", "size": "10"}], "asks": [{"price": "0.60", "size": "10"}]}
    buffered = [({"asset_id": "TOK", "price": "0.41", "size": "5", "side": "BUY"}, 1999),   # older, dropped
                ({"asset_id": "TOK", "price": "0.42", "size": "5", "side": "BUY"}, 2001)]   # newer, applied
    assert books.merge_snapshot(b, snap, buffered) == ""
    assert price("0.41") not in b.bids and b.bids[price("0.42")] == size("5")
    assert not books.is_crossed(b)
    # a change in the snapshot's own millisecond cannot be ordered against it
    same_ms = [({"asset_id": "TOK", "price": "0.43", "size": "5", "side": "BUY"}, 2000)]
    assert books.merge_snapshot(b, snap, same_ms) == "ambiguous_cutover"
    assert not b.verified


def test_depth_walk_partial_fills() -> None:
    b = PolyBook("TOK")
    b.apply_book({"tick_size": "0.01",
                  "bids": [{"price": "0.40", "size": "100"}, {"price": "0.45", "size": "30"}],
                  "asks": [{"price": "0.60", "size": "50"}, {"price": "0.50", "size": "20"}]})
    # 20 at 0.50 then 15 of the 50 at 0.60: cost 10 + 9 = 19
    filled, cost = books.walk_asks(b, "yes", price("0.60"), size("35"))
    assert filled == size("35") and cost == D("19"), (filled, cost)
    # limit below the second level stops the walk
    filled, cost = books.walk_asks(b, "yes", price("0.55"), size("35"))
    assert filled == size("20") and cost == D("10")
    # half-size assumption (b): 10 at 0.50 and 25 at 0.60
    filled, cost = books.walk_asks(b, "yes", price("0.60"), size("35"), fraction=2)
    assert filled == size("35") and cost == D("5") + D("15")
    # selling into bids: 30 at 0.45 then 10 at 0.40
    filled, proceeds = books.walk_bids(b, "yes", price("0.40"), size("40"))
    assert filled == size("40") and proceeds == D("13.5") + D("4")
    # Kalshi implied asks: NO bids at 0.55 (3) and 0.50 (10) are YES asks at 0.45 and 0.50
    k = KalshiBook("T")
    k.apply_rest({"orderbook_fp": {"yes_dollars": [["0.4000", "10.00"]],
                                   "no_dollars": [["0.5000", "10.00"], ["0.5500", "3.00"]]}})
    filled, cost = books.walk_asks(k, "yes", price("0.50"), size("5"))
    assert filled == size("5") and cost == D("0.45") * 3 + D("0.50") * 2
    assert books.size_at(k, "yes", "ask") == size("3")


def test_poly_hash_on_probe() -> None:
    # The sha1 recipe is only trusted because it reproduces the venue's hash on
    # the probe book; skip quietly if the probe files are not here.
    rest_path = PROBE_DIR / "polymarket_book_probe.json.gz"
    ws_path = PROBE_DIR / "polymarket_ws_smoke.jsonl.gz"
    if not rest_path.exists():
        print("  (probe book not found, hash check skipped)")
        return
    rest = json.loads(gzip.decompress(rest_path.read_bytes()))
    b = PolyBook(rest["asset_id"])
    assert b.apply_book(rest) == ""
    assert b.compute_hash() == rest["hash"], "hash recipe no longer matches the REST book"
    if ws_path.exists():
        with gzip.open(ws_path, "rt", encoding="utf-8") as f:
            frame = json.loads(json.loads(f.readline())["raw"])[0]
        w = PolyBook(frame["asset_id"])
        w.apply_book(rest)          # static fields come from the REST shape
        w.apply_book(frame)         # WS frame lacks min_order_size and neg_risk
        assert w.compute_hash() == frame["hash"], "hash recipe fails on the WS book frame"


def test_kalshi_fee_table() -> None:
    # General fee table in the 2022 filing, 100 contracts, rounded up to the cent.
    table = {"0.01": "0.07", "0.05": "0.34", "0.10": "0.63", "0.15": "0.90", "0.20": "1.12",
             "0.25": "1.32", "0.30": "1.47", "0.35": "1.60", "0.40": "1.68", "0.45": "1.74",
             "0.50": "1.75", "0.55": "1.74", "0.60": "1.68", "0.75": "1.32", "0.99": "0.07"}
    for p, fee in table.items():
        got = fees.kalshi_taker_fee(D(100), D(p), rounding="cent")
        assert got == D(fee), (p, got, fee)
    # "Fee for 1 contract" column: $0.01 at 0.01 and 0.05, $0.02 at 0.20 to 0.80
    assert fees.kalshi_taker_fee(D(1), D("0.01"), rounding="cent") == D("0.01")
    assert fees.kalshi_taker_fee(D(1), D("0.50"), rounding="cent") == D("0.02")
    assert fees.kalshi_taker_fee(D(1), D("0.85"), rounding="cent") == D("0.01")
    # micro rounding (fee_rounding page): 0.07 x 100 x 0.05 x 0.95 = 0.3325 exactly
    assert fees.kalshi_taker_fee(D(100), D("0.05")) == D("0.332500")
    assert fees.kalshi_taker_fee(D(1), D("0.01")) == D("0.000693")
    # 0.07 x 1 x 0.333 x 0.667 = 0.01554777 rounds up, never down
    assert fees.kalshi_taker_fee(D(1), D("0.333")) == D("0.015548")


def test_poly_fee() -> None:
    # Crypto table on the fees page: 100 shares at 0.50 with rate 0.07 is $1.75
    assert fees.poly_taker_fee(D(100), D("0.50"), D("0.07")) == D("1.75")
    assert fees.poly_taker_fee(D(100), D("0.05"), D("0.05")) == D("0.2375")   # sports row shows $0.24
    assert fees.poly_taker_fee(D(10), D("0.30"), D(0)) == D(0)
    assert fees.poly_fee_rate({"feesEnabled": True, "feeSchedule": {"rate": 0.04}}) == D("0.04")
    assert fees.poly_fee_rate({"feesEnabled": False}) == D(0)
    assert fees.poly_fee_rate({}) is None


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        try:
            t()
            print(f"ok    {t.__name__}")
        except AssertionError as exc:
            print(f"FAIL  {t.__name__}: {exc!r}")
            return 1
    print(f"{len(tests)} tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
