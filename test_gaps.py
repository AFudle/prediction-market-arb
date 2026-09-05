"""Plain-assert tests for 05_gaps.py.  Run with: python test_gaps.py"""

from __future__ import annotations

import csv
import gzip
import importlib.util
import json
import math
import random
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from books import PRICE_SCALE, SIZE_SCALE
from fees import kalshi_taker_fee, poly_taker_fee


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("gaps05", HERE / "05_gaps.py")
GAPS = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = GAPS
SPEC.loader.exec_module(GAPS)


def test_fee_arithmetic_10_000() -> None:
    rng = random.Random(18051984)
    rates = [
        Decimal("0"), Decimal("0.03"), Decimal("0.04"), Decimal("0.05"),
        Decimal("0.07"), Decimal("0.123456"),
    ]
    for _ in range(10_000):
        q = rng.randrange(0, 1_000_000_000_001)
        price = rng.randrange(0, PRICE_SCALE + 1)
        rate = rng.choice(rates)
        contracts = Decimal(q) / SIZE_SCALE
        price_dollars = Decimal(price) / PRICE_SCALE
        for rounding in ("micro", "cent"):
            expected = kalshi_taker_fee(contracts, price_dollars, rounding)
            actual = GAPS.kalshi_fee_from_units(q, price, rounding)
            assert actual == expected, (q, price, rounding, actual, expected)
        expected_poly = poly_taker_fee(contracts, price_dollars, rate)
        actual_poly = GAPS.poly_fee_from_units(q, price, rate)
        assert actual_poly == expected_poly, (q, price, rate, actual_poly, expected_poly)


def test_state_gating() -> None:
    poly_rows = [
        {"token": "P", "recv_ns": 100, "verified": 0, "bid": 10, "bid_sz": 1, "ask": 90, "ask_sz": 1},
        {"token": "P", "recv_ns": 300, "verified": 1, "bid": 30, "bid_sz": 3, "ask": 70, "ask_sz": 3},
        {"token": "P", "recv_ns": 200, "verified": 0, "bid": 20, "bid_sz": 2, "ask": 80, "ask_sz": 2},
        {"token": "P", "recv_ns": 200, "verified": 0, "bid": 22, "bid_sz": 22, "ask": 78, "ask_sz": 22},
    ]
    poly_blocks = [
        {"venue": "polymarket", "market": "P", "start_ns": 90, "end_ns": 220},
        {"venue": "polymarket", "market": "P", "start_ns": 260, "end_ns": 400},
    ]
    states = GAPS.poly_states_at(
        poly_rows, poly_blocks, [150, 210, 220, 230, 270, 310, 400, 401], "P"
    )
    assert states[0]["bid"] == 10
    assert states[1]["bid"] == 22  # stable sort; later equal-time source row wins
    assert states[2]["bid"] == 22  # inclusive block endpoint
    assert states[3] is None
    assert states[4] is None  # old state cannot cross into the new block
    assert states[5]["bid"] == 30
    assert states[6]["bid"] == 30
    assert states[7] is None

    sweeps = [
        {"sweep_id": 1, "sent_ns": 9, "recv_ns": 10, "http_status": 200,
         "requested": 1, "returned": 1, "rt_ms": 10, "slow": 0},
        {"sweep_id": 2, "sent_ns": 11, "recv_ns": 12, "http_status": 500,
         "requested": 1, "returned": 0, "rt_ms": 10, "slow": 0},
        {"sweep_id": 3, "sent_ns": 13, "recv_ns": 14, "http_status": 200,
         "requested": 1, "returned": 0, "rt_ms": 10, "slow": 0},
        {"sweep_id": 4, "sent_ns": 15, "recv_ns": 16, "http_status": 200,
         "requested": 1, "returned": 1, "rt_ms": 6000, "slow": 1},
        {"sweep_id": 5, "sent_ns": 17, "recv_ns": 18, "http_status": 200,
         "requested": 1, "returned": 1, "rt_ms": 10, "slow": 0},
    ]
    k_rows = [{
        "ticker": "K", "recv_ns": 10, "sweep_id": 1,
        "yes_bid": 400_000, "yes_bid_sz": SIZE_SCALE,
        "yes_ask": 500_000, "yes_ask_sz": SIZE_SCALE,
    }]
    k_blocks = [{"venue": "kalshi", "market": "K", "start_ns": 0, "end_ns": 30}]
    states = GAPS.kalshi_states_at(
        sweeps, k_rows, k_blocks, [10, 12, 14, 16, 18, 28, 29], 10, "K"
    )
    assert states[0] is not None
    assert states[1] is None  # status hole; do not fall back
    assert states[2] is None  # partial; do not fall back
    assert states[3] is None  # slow; do not fall back
    assert states[4] is not None
    assert states[5] is not None  # exactly 10 old is allowed
    assert states[6] is None


def test_direction_arithmetic() -> None:
    value = GAPS.evaluate_direction(
        400_000, 100 * SIZE_SCALE, 370_000, 50 * SIZE_SCALE, Decimal("0.04")
    )
    assert value is not None
    assert value.q == 50 * SIZE_SCALE
    assert value.gross == 230_000
    assert value.gross_dollars == Decimal("11.5")
    assert value.fee_k_micro == Decimal("0.84")
    assert value.fee_p == Decimal("0.4662")
    assert value.cf_micro == Decimal("10.1938")
    assert value.cost_micro == Decimal("39.8062")
    expected_ratio = 10.1938 / 39.8062
    assert abs(float(value.per_dollar_micro) - expected_ratio) < 1e-9

    killed = GAPS.evaluate_direction(
        490_000, SIZE_SCALE, 490_000, SIZE_SCALE, Decimal("0.04")
    )
    assert killed.gross == 20_000
    assert killed.cf_micro < 0
    assert GAPS.evaluate_direction(None, SIZE_SCALE, 400_000, SIZE_SCALE, Decimal("0.04")) is None
    assert GAPS.choose_best("3", value, killed) == ("", None)
    assert GAPS.choose_best("2", value, value)[0] == "KP"  # deterministic tie


def _event(sweep_id: int, recv_ns: int, *, valid: bool = True,
           positive: bool = True, key=(0, 100), cf="1") -> dict:
    return {
        "sweep_id": sweep_id,
        "recv_ns": recv_ns,
        "valid": valid,
        "positive": positive,
        "best_dir": "KP",
        "cf_gap": Decimal(cf),
        "block_keys": None if key is None else (key, key, key),
    }


def test_run_counting_and_censoring() -> None:
    runs = GAPS.assemble_runs("P", [
        _event(1, 10), _event(2, 12), _event(3, 14, valid=False, key=None),
        _event(4, 16), _event(5, 18),
    ], lambda _: True)
    assert len(runs) == 2
    assert runs[0]["censored"] == "hole"
    assert runs[0]["n_polls"] == 2
    assert runs[1]["censored"] == "tape_end"

    runs = GAPS.assemble_runs("P", [
        _event(1, 10, key=(0, 11)),
        _event(2, 12, key=(12, 30)),
    ], lambda _: False)
    assert [row["censored"] for row in runs] == ["block_end", "tape_end"]

    runs = GAPS.assemble_runs("P", [
        _event(1, 10), _event(2, 12, positive=False),
    ], lambda _: True)
    assert len(runs) == 1
    assert runs[0]["censored"] == ""
    assert runs[0]["span_s"] == "0"


def _cluster(index: int) -> dict:
    points = index + 2
    signals = index % points
    return {
        "cluster": f"C{index}",
        "event_family": f"E{index}",
        "utc_hour": index,
        "n_points": points,
        "n_signals": signals,
        "sum_signal_per_dollar": signals * (0.01 + index / 100),
        "n_best_defined": points,
        "sum_best_cf": points * (-0.1 + index / 20),
    }


def _linear_percentile(values: list[float], q: float) -> float:
    values = sorted(values)
    location = (len(values) - 1) * q
    lo, hi = math.floor(location), math.ceil(location)
    if lo == hi:
        return values[lo]
    return values[lo] * (hi - location) + values[hi] * (location - lo)


def test_cluster_bootstrap() -> None:
    one = GAPS.bootstrap_from_clusters([_cluster(1)], 100, 77)
    assert one["cluster_count"] == 1
    assert one["interval_label"] == "UNDEFINED"
    assert one["intervals"]["share_positive"]["low"] is None

    source = [_cluster(i) for i in range(5)]
    result1 = GAPS.bootstrap_from_clusters([dict(item) for item in source], 300, 91)
    result2 = GAPS.bootstrap_from_clusters([dict(item) for item in source], 300, 91)
    assert result1 == result2
    assert result1["interval_label"] == "unstable descriptive interval (<20 clusters)"

    ordered = sorted(source, key=lambda item: item["cluster"])
    try:
        import numpy as np
    except ImportError:
        np = None
    samples = []
    if np is not None:
        rng = np.random.default_rng(91)
        for _ in range(300):
            chosen = [ordered[i] for i in rng.integers(0, 5, size=5).tolist()]
            samples.append(sum(x["n_signals"] for x in chosen) /
                           sum(x["n_points"] for x in chosen))
        expected = np.percentile(samples, [2.5, 97.5]).tolist()
    else:
        rng = random.Random(91)
        for _ in range(300):
            chosen = [ordered[rng.randrange(5)] for _ in range(5)]
            samples.append(sum(x["n_signals"] for x in chosen) /
                           sum(x["n_points"] for x in chosen))
        expected = [_linear_percentile(samples, 0.025), _linear_percentile(samples, 0.975)]
    actual = result1["intervals"]["share_positive"]
    assert abs(actual["low"] - expected[0]) < 1e-15
    assert abs(actual["high"] - expected[1]) < 1e-15


def test_whole_pipeline_and_report_rules() -> None:
    with tempfile.TemporaryDirectory(prefix="test_gaps_pipeline_") as directory:
        inputs, out, pairs = GAPS._build_selftest_fixture(Path(directory))
        result = GAPS.run_analysis(
            inputs, out, pairs, inputs / "market_objects_selftest.json.gz",
            bootstrap_b=50,
        )
        assert result["signals_eligible"] == 5
        with gzip.open(out / "grid_points.csv.gz", "rt", encoding="utf-8", newline="") as handle:
            grid_rows = list(csv.DictReader(handle))
            assert handle.closed is False
        assert list(grid_rows[0]) == GAPS.GRID_COLUMNS
        tier3 = [row for row in grid_rows if row["tier"] == "3"]
        assert tier3 and all(row["best_dir"] == "" for row in tier3)
        with gzip.open(out / "signals.csv.gz", "rt", encoding="utf-8", newline="") as handle:
            signal_rows = list(csv.DictReader(handle))
        assert signal_rows and {row["tier"] for row in signal_rows} == {"2"}
        report = (out / "gaps_report.md").read_text(encoding="utf-8")
        assert "common-outcome counterfactual after-fee gap" in report
        assert "the gap was observed at k adjacent valid poll snapshots (2 s apart); its continuity between snapshots is unknown" in report
        assert not [word for word in GAPS.FORBIDDEN_REPORT_WORDS if word in report.lower()]
        assert all(line.lstrip("# ").startswith("EXPLORATORY")
                   for line in report.splitlines() if line.startswith("#"))
        teardown = json.loads((out / "teardown_signals.json").read_text(encoding="utf-8"))
        assert len(teardown) == 6
        assert teardown[-1]["role"] == "largest_loss_D1s"


def test_real_format_fixture_smoke() -> None:
    """Runs 05 on the 04 outputs of the 3 September smoke tape (ten minutes, so no decision
    point falls after the pilot). The fixture is derived Kalshi data and stays off git with
    the tapes; the test is skipped when it is absent."""
    fixture = HERE / "data" / "raw" / "capture_fixture05"
    object_path = fixture / "market_objects_20260903T234710Z.json.gz"
    if not object_path.exists():
        print("SKIP test_real_format_fixture_smoke (fixture not on this machine)")
        return
    with tempfile.TemporaryDirectory(prefix="test_gaps_real_fixture_") as directory:
        result = GAPS.run_analysis(
            fixture, Path(directory), HERE / "pairs.csv", object_path,
            bootstrap_b=25,
        )
        assert result["coverage"]["all"]["grid"] == 0
        assert result["coverage"]["all"]["all"] == 0
        assert result["signals_eligible"] == 0
        for name in (
            "grid_points.csv.gz", "signals.csv.gz", "per_pair.csv", "runs.csv",
            "bootstrap.json", "teardown_signals.json", "gaps_report.md",
        ):
            assert (Path(directory) / name).exists(), name


def main() -> None:
    tests = [
        test_fee_arithmetic_10_000,
        test_state_gating,
        test_direction_arithmetic,
        test_run_counting_and_censoring,
        test_cluster_bootstrap,
        test_whole_pipeline_and_report_rules,
        test_real_format_fixture_smoke,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    # The public self-test repeats the tiny end-to-end checks through its CLI path.
    GAPS.run_selftest()
    print(f"PASS all {len(tests)} tests plus public selftest")


if __name__ == "__main__":
    main()
