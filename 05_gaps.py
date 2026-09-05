#!/usr/bin/env python3
"""Exploratory displayed-gap analysis for non-equivalent prediction contracts.

The implementation deliberately keeps prices and sizes in integer micro-units.
Decimal conversion happens only at the small, auditable boundary where dollar
values are emitted.  The replay itself uses the standard library so the script
also works in stripped-down capture environments; NumPy is used for bootstrap
draws and percentiles when it is installed, as required by the study spec.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import importlib.util
import json
import math
import random
import statistics
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, getcontext
from pathlib import Path
from typing import Any, Callable, Iterable

from books import ONE_DOLLAR, PRICE_SCALE, SIZE_SCALE
from fees import kalshi_taker_fee, poly_fee_rate, poly_taker_fee

getcontext().prec = 40

NS_PER_SECOND = 1_000_000_000
NS_PER_HOUR = 3_600_000_000_000
DEFAULT_GRID_NS = 10_000_000_000
FORBIDDEN_REPORT_WORDS = (
    "p&l", "pnl", "profit", "arbitrage", "executable", "persist",
    "survive", "lasted", "duration", "earned", "riskless", "opportunity",
)


BASE_COLUMNS = [
    "pair_id", "tier", "kalshi_ticker", "poly_yes_token_id",
    "poly_no_token_id", "event_family", "g_ns", "k_sweep_id",
    "k_recv_ns", "p_yes_recv_ns", "p_no_recv_ns", "staleness_ms",
    "eligible", "yes_bid_K", "yes_bid_sz_K", "yes_ask_K", "yes_ask_sz_K",
    "bid_YES_P", "bid_sz_YES_P", "ask_YES_P", "ask_sz_YES_P",
    "ask_NO_P", "ask_sz_NO_P", "mirror_price_ok", "gross_KP", "gross_PK",
    "q_KP", "q_PK",
]
DIRECTION_VALUE_COLUMNS = [
    "fee_k_micro", "fee_k_cent", "fee_p", "cost", "cf_gap_micro",
    "cf_gap_cent", "cf_gap_per_dollar",
]
GRID_COLUMNS = (
    BASE_COLUMNS
    + [f"{name}_KP" for name in DIRECTION_VALUE_COLUMNS]
    + [f"{name}_PK" for name in DIRECTION_VALUE_COLUMNS]
    + ["best_dir", "cf_gap_micro_best", "cf_gap_per_dollar_best"]
)
PER_PAIR_COLUMNS = [
    "pair_id", "tier", "kalshi_ticker", "event_family", "poly_fee_rate",
    "points_all_states", "points_eligible", "quote_obs_positive",
    "signals_eligible", "share_positive_all", "share_signal_eligible",
    "mean_cf_per_dollar_positive_all",
    "mean_cf_per_dollar_signals_eligible", "max_cf_gap",
    "gross_pos_share", "fee_killed_share",
]
RUN_COLUMNS = [
    "pair_id", "direction", "first_sweep_id", "last_sweep_id", "n_polls",
    "first_ns", "last_ns", "span_s", "censored", "max_cf_gap",
    "eligible_at_first_poll",
]


def _int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def decimal_string(value: Decimal | int | float | None) -> str:
    if value is None:
        return ""
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return format(value, "f")


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return decimal_string(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _open_text(path: Path, mode: str = "rt"):
    if path.name.endswith(".gz"):
        return gzip.open(path, mode, encoding="utf-8", newline="")
    encoding = "utf-8-sig" if "r" in mode else "utf-8"
    return path.open(mode.replace("t", ""), encoding=encoding, newline="")


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with _open_text(path) as handle:
        return list(csv.DictReader(handle))


def write_csv_rows(path: Path, columns: list[str], rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _open_text(path, "wt") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: "" if row.get(name) is None else row.get(name, "")
                             for name in columns})


def _ceil_div(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return -(-numerator // denominator)


def kalshi_fee_from_units(q: int, price: int, rounding: str = "micro") -> Decimal:
    """Exact Kalshi fee from micro-contracts and micro-dollars.

    This is the integer form of fees.kalshi_taker_fee.  It avoids binary
    floating point and is fast enough to use for internal negative-gap values.
    """
    if rounding not in {"micro", "cent"}:
        raise ValueError("rounding must be 'micro' or 'cent'")
    product = q * price * (PRICE_SCALE - price)
    numerator = 7 * product
    if rounding == "micro":
        units = _ceil_div(numerator, 100_000_000_000_000)
        return Decimal(units) / Decimal(1_000_000)
    units = _ceil_div(numerator, 1_000_000_000_000_000_000)
    return Decimal(units) / Decimal(100)


def _decimal_ratio(value: Decimal) -> tuple[int, int]:
    sign, digits, exponent = value.as_tuple()
    coefficient = 0
    for digit in digits:
        coefficient = coefficient * 10 + digit
    if sign:
        coefficient = -coefficient
    if exponent >= 0:
        return coefficient * (10 ** exponent), 1
    denominator = 10 ** (-exponent)
    common = math.gcd(abs(coefficient), denominator)
    return coefficient // common, denominator // common


def poly_fee_from_units(q: int, price: int, rate: Decimal) -> Decimal:
    """Exact Polymarket fee from micro-contracts and micro-dollars."""
    rate_numerator, rate_denominator = _decimal_ratio(Decimal(rate))
    product = q * price * (PRICE_SCALE - price)
    numerator = product * rate_numerator
    denominator = rate_denominator * 1_000_000_000_000
    units = _ceil_div(numerator, denominator)
    return Decimal(units) / Decimal(1_000_000)


@dataclass(frozen=True)
class Block:
    start_ns: int
    end_ns: int


@dataclass
class PairInfo:
    pair_id: str
    tier: str
    kalshi_ticker: str
    poly_yes_token_id: str
    poly_no_token_id: str
    poly_condition_id: str
    csv_fee_rate: Decimal
    fee_rate: Decimal
    event_family: str = ""
    fee_source: str = "pairs.csv"


@dataclass
class DirectionResult:
    gross: int
    q: int
    k_price: int
    p_price: int
    fee_k_micro: Decimal
    fee_k_cent: Decimal
    fee_p: Decimal
    gross_dollars: Decimal
    cost_micro: Decimal
    cost_cent: Decimal
    cf_micro: Decimal
    cf_cent: Decimal
    per_dollar_micro: Decimal | None
    per_dollar_cent: Decimal | None


def evaluate_direction(k_price: int | None, k_size: int | None,
                       p_price: int | None, p_size: int | None,
                       rate: Decimal) -> DirectionResult | None:
    """Evaluate one direction; arguments are the actual tokens bought."""
    if any(value is None for value in (k_price, k_size, p_price, p_size)):
        return None
    q = min(int(k_size), int(p_size))
    gross = ONE_DOLLAR - int(k_price) - int(p_price)

    fee_k_micro = kalshi_fee_from_units(q, int(k_price), "micro")
    fee_k_cent = kalshi_fee_from_units(q, int(k_price), "cent")
    fee_p = poly_fee_from_units(q, int(p_price), Decimal(rate))

    scale = Decimal(PRICE_SCALE) * Decimal(SIZE_SCALE)
    gross_dollars = Decimal(q * gross) / scale
    quote_cost = Decimal(q * (int(k_price) + int(p_price))) / scale
    cost_micro = quote_cost + fee_k_micro + fee_p
    cost_cent = quote_cost + fee_k_cent + fee_p
    cf_micro = gross_dollars - fee_k_micro - fee_p
    cf_cent = gross_dollars - fee_k_cent - fee_p
    per_micro = None if cost_micro == 0 else cf_micro / cost_micro
    per_cent = None if cost_cent == 0 else cf_cent / cost_cent
    return DirectionResult(
        gross=gross, q=q, k_price=int(k_price), p_price=int(p_price),
        fee_k_micro=fee_k_micro, fee_k_cent=fee_k_cent, fee_p=fee_p,
        gross_dollars=gross_dollars, cost_micro=cost_micro,
        cost_cent=cost_cent, cf_micro=cf_micro, cf_cent=cf_cent,
        per_dollar_micro=per_micro, per_dollar_cent=per_cent,
    )


def _normalise_sweep(row: dict) -> dict:
    status = _int(row.get("http_status"))
    requested = _int(row.get("requested"))
    returned = _int(row.get("returned"))
    rt_ms = _float(row.get("rt_ms"))
    valid = (
        status == 200 and requested is not None and returned == requested
        and rt_ms is not None and rt_ms <= 5000
    )
    return {
        **row,
        "sweep_id": _int(row.get("sweep_id")),
        "sent_ns": _int(row.get("sent_ns")),
        "recv_ns": _int(row.get("recv_ns")),
        "http_status": status,
        "requested": requested,
        "returned": returned,
        "rt_ms": rt_ms,
        "valid": valid,
    }


def _normalise_quote(row: dict, *, kalshi: bool) -> dict:
    names = ("yes_bid", "yes_bid_sz", "yes_ask", "yes_ask_sz") if kalshi else (
        "bid", "bid_sz", "ask", "ask_sz")
    result = dict(row)
    for name in names:
        result[name] = _int(row.get(name))
    result["recv_ns"] = _int(row.get("recv_ns"))
    if kalshi:
        result["sweep_id"] = _int(row.get("sweep_id"))
    return result


class ReplayData:
    def __init__(self, sweeps: list[dict], kalshi_rows: list[dict],
                 poly_rows: list[dict], block_rows: list[dict]):
        self.sweeps_input = [_normalise_sweep(row) for row in sweeps]
        self.sweeps_by_recv = sorted(
            enumerate(self.sweeps_input),
            key=lambda item: (item[1]["recv_ns"], item[0]),
        )
        self.sweep_recv = [item[1]["recv_ns"] for item in self.sweeps_by_recv]

        self.kalshi_rows: dict[str, list[dict]] = defaultdict(list)
        for source_index, raw in enumerate(kalshi_rows):
            row = _normalise_quote(raw, kalshi=True)
            row["_source_index"] = source_index
            self.kalshi_rows[str(row.get("ticker", ""))].append(row)
        self.kalshi_sweep_ids: dict[str, list[int]] = {}
        for ticker, rows in self.kalshi_rows.items():
            rows.sort(key=lambda row: (row["sweep_id"], row["_source_index"]))
            self.kalshi_sweep_ids[ticker] = [row["sweep_id"] for row in rows]

        self.poly_rows: dict[str, list[dict]] = defaultdict(list)
        for source_index, raw in enumerate(poly_rows):
            row = _normalise_quote(raw, kalshi=False)
            row["_source_index"] = source_index
            self.poly_rows[str(row.get("token", ""))].append(row)
        self.poly_recv: dict[str, list[int]] = {}
        for token, rows in self.poly_rows.items():
            # Python's sort is stable.  The source index makes the equal-time
            # last-row rule explicit for readers and future ports.
            rows.sort(key=lambda row: (row["recv_ns"], row["_source_index"]))
            self.poly_recv[token] = [row["recv_ns"] for row in rows]

        self.blocks: dict[tuple[str, str], list[Block]] = defaultdict(list)
        for raw in block_rows:
            start = _int(raw.get("start_ns"))
            end = _int(raw.get("end_ns"))
            if start is None or end is None:
                continue
            key = (str(raw.get("venue", "")), str(raw.get("market", "")))
            self.blocks[key].append(Block(start, end))
        self.block_starts: dict[tuple[str, str], list[int]] = {}
        for key, blocks in self.blocks.items():
            blocks.sort(key=lambda block: (block.start_ns, block.end_ns))
            self.block_starts[key] = [block.start_ns for block in blocks]

    def block_at(self, venue: str, market: str, when_ns: int) -> Block | None:
        key = (venue, market)
        starts = self.block_starts.get(key)
        if not starts:
            return None
        # At a shared inclusive endpoint, select the later-starting block.  A
        # row at that timestamp is the reset seed for the later block.
        index = bisect.bisect_right(starts, when_ns) - 1
        if index < 0:
            return None
        block = self.blocks[key][index]
        return block if when_ns <= block.end_ns else None

    def last_sweep(self, when_ns: int) -> dict | None:
        index = bisect.bisect_right(self.sweep_recv, when_ns) - 1
        if index < 0:
            return None
        return self.sweeps_by_recv[index][1]

    def kalshi_row_for_sweep(self, ticker: str, sweep_id: int) -> dict | None:
        ids = self.kalshi_sweep_ids.get(ticker)
        if not ids:
            return None
        index = bisect.bisect_right(ids, sweep_id) - 1
        if index < 0:
            return None
        return self.kalshi_rows[ticker][index]

    def kalshi_state(self, ticker: str, when_ns: int,
                     grid_ns: int = DEFAULT_GRID_NS) -> tuple[dict, dict, Block] | None:
        sweep = self.last_sweep(when_ns)
        if sweep is None or not sweep["valid"]:
            return None
        if when_ns - sweep["recv_ns"] > grid_ns:
            return None
        block = self.block_at("kalshi", ticker, when_ns)
        if block is None:
            return None
        row = self.kalshi_row_for_sweep(ticker, sweep["sweep_id"])
        if row is None:
            return None
        return row, sweep, block

    def kalshi_state_at_sweep(self, ticker: str,
                              sweep: dict) -> tuple[dict, Block] | None:
        if not sweep["valid"]:
            return None
        block = self.block_at("kalshi", ticker, sweep["recv_ns"])
        if block is None:
            return None
        row = self.kalshi_row_for_sweep(ticker, sweep["sweep_id"])
        if row is None:
            return None
        return row, block

    def poly_state(self, token: str, when_ns: int) -> tuple[dict, Block] | None:
        block = self.block_at("polymarket", token, when_ns)
        if block is None:
            return None
        times = self.poly_recv.get(token)
        if not times:
            return None
        index = bisect.bisect_right(times, when_ns) - 1
        if index < 0:
            return None
        row = self.poly_rows[token][index]
        if row["recv_ns"] < block.start_ns:
            return None
        return row, block


def kalshi_states_at(sweeps: list[dict], rows: list[dict], blocks: list[dict],
                     times: list[int], grid_ns: int = DEFAULT_GRID_NS,
                     ticker: str | None = None) -> list[dict | None]:
    ticker = ticker or (str(rows[0].get("ticker")) if rows else "")
    replay = ReplayData(sweeps, rows, [], blocks)
    output = []
    for when_ns in times:
        state = replay.kalshi_state(ticker, when_ns, grid_ns)
        output.append(None if state is None else state[0])
    return output


def poly_states_at(rows: list[dict], blocks: list[dict], times: list[int],
                   token: str | None = None) -> list[dict | None]:
    token = token or (str(rows[0].get("token")) if rows else "")
    replay = ReplayData([], [], rows, blocks)
    output = []
    for when_ns in times:
        state = replay.poly_state(token, when_ns)
        output.append(None if state is None else state[0])
    return output


def direction_pair(k_row: dict, yes_row: dict, no_row: dict,
                   rate: Decimal) -> tuple[DirectionResult | None, DirectionResult | None]:
    kp = evaluate_direction(
        k_row.get("yes_ask"), k_row.get("yes_ask_sz"),
        no_row.get("ask"), no_row.get("ask_sz"), rate,
    )
    yes_bid = k_row.get("yes_bid")
    no_ask_k = None if yes_bid is None else ONE_DOLLAR - yes_bid
    pk = evaluate_direction(
        no_ask_k, k_row.get("yes_bid_sz"), yes_row.get("ask"),
        yes_row.get("ask_sz"), rate,
    )
    return kp, pk


def choose_best(tier: str, kp: DirectionResult | None,
                pk: DirectionResult | None) -> tuple[str, DirectionResult | None]:
    if tier != "2":
        return "", None
    candidates = [("KP", kp), ("PK", pk)]
    candidates = [(name, value) for name, value in candidates if value is not None]
    if not candidates:
        return "", None
    # KP wins an exact tie.  Comparison is total dollars, hence quantity matters.
    best_name, best_value = candidates[0]
    for name, value in candidates[1:]:
        if value.cf_micro > best_value.cf_micro:
            best_name, best_value = name, value
    return best_name, best_value


def _pair_from_row(row: dict) -> PairInfo:
    return PairInfo(
        pair_id=str(row["pair_id"]),
        tier=str(row["tier"]),
        kalshi_ticker=str(row["kalshi_ticker"]),
        poly_yes_token_id=str(row["poly_yes_token_id"]),
        poly_no_token_id=str(row["poly_no_token_id"]),
        poly_condition_id=str(row.get("poly_condition_id", "")),
        csv_fee_rate=Decimal(str(row.get("poly_fee_rate") or "0")),
        fee_rate=Decimal(str(row.get("poly_fee_rate") or "0")),
    )


def _unwrap_poly_bodies(value: dict) -> list[dict]:
    if not isinstance(value, dict) or value.get("status") != 200:
        return []
    body = value.get("body")
    if isinstance(body, dict):
        return [body]
    if isinstance(body, list):
        return [item for item in body if isinstance(item, dict)]
    return []


def apply_market_objects(pairs: list[PairInfo], path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") if path.name.endswith(".gz") else path.open(
            "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    objects = payload.get("objects") or {}
    kalshi_objects = objects.get("kalshi") or {}
    poly_objects = objects.get("polymarket") or {}

    token_bodies: dict[str, dict] = {}
    condition_bodies: dict[str, dict] = {}
    for condition_id, value in poly_objects.items():
        for body in _unwrap_poly_bodies(value):
            condition_bodies[str(condition_id)] = body
            condition_bodies[str(body.get("conditionId", ""))] = body
            tokens = body.get("clobTokenIds")
            if isinstance(tokens, str):
                try:
                    tokens = json.loads(tokens)
                except json.JSONDecodeError:
                    tokens = []
            if isinstance(tokens, list):
                for token in tokens:
                    token_bodies[str(token)] = body

    fallback_events = 0
    fee_missing = []
    fee_mismatches = []
    for pair in pairs:
        k_value = kalshi_objects.get(pair.kalshi_ticker) or {}
        k_body = k_value.get("body") if k_value.get("status") == 200 else None
        market = k_body.get("market") if isinstance(k_body, dict) else None
        event = market.get("event_ticker") if isinstance(market, dict) else None
        if not event:
            event = pair.kalshi_ticker.rsplit("-", 1)[0]
            fallback_events += 1
        pair.event_family = str(event)

        body = (
            condition_bodies.get(pair.poly_condition_id)
            or token_bodies.get(pair.poly_yes_token_id)
            or token_bodies.get(pair.poly_no_token_id)
        )
        object_rate = poly_fee_rate(body) if body is not None else None
        if object_rate is None:
            pair.fee_rate = pair.csv_fee_rate
            pair.fee_source = "pairs.csv"
            fee_missing.append(pair.pair_id)
        else:
            pair.fee_rate = object_rate
            pair.fee_source = "market_object"
            if object_rate != pair.csv_fee_rate:
                fee_mismatches.append({
                    "pair_id": pair.pair_id,
                    "pairs_csv": decimal_string(pair.csv_fee_rate),
                    "market_object": decimal_string(object_rate),
                })
    return {
        "event_family_fallback_count": fallback_events,
        "fee_rate_fallback_pair_ids": fee_missing,
        "fee_rate_mismatches": fee_mismatches,
    }


def _direction_columns(name: str, value: DirectionResult | None) -> dict[str, Any]:
    output = {f"{column}_{name}": "" for column in DIRECTION_VALUE_COLUMNS}
    if value is None:
        return output

    # The output masking follows the explicit gross-first rule.  Exact internal
    # values still exist so best-direction selection and the mean that includes
    # negative decision points remain mathematically defined.
    if value.gross <= 0:
        output[f"cost_{name}"] = decimal_string(value.cost_micro)
        return output
    output.update({
        f"fee_k_micro_{name}": decimal_string(value.fee_k_micro),
        f"fee_k_cent_{name}": decimal_string(value.fee_k_cent),
        f"fee_p_{name}": decimal_string(value.fee_p),
        f"cost_{name}": decimal_string(value.cost_micro),
        f"cf_gap_micro_{name}": decimal_string(value.cf_micro),
        f"cf_gap_cent_{name}": decimal_string(value.cf_cent),
        f"cf_gap_per_dollar_{name}": decimal_string(value.per_dollar_micro),
    })
    return output


def make_grid_row(pair: PairInfo, g_ns: int, eligible: bool,
                  k_state: tuple[dict, dict, Block],
                  y_state: tuple[dict, Block], n_state: tuple[dict, Block]) -> tuple[dict, dict]:
    k_row, sweep, _ = k_state
    y_row, _ = y_state
    n_row, _ = n_state
    kp, pk = direction_pair(k_row, y_row, n_row, pair.fee_rate)
    best_name, best = choose_best(pair.tier, kp, pk)

    mirror_price = None
    if n_row.get("ask") is not None and y_row.get("bid") is not None:
        mirror_price = int(n_row["ask"] == ONE_DOLLAR - y_row["bid"])
    mirror_size = None
    if n_row.get("ask_sz") is not None and y_row.get("bid_sz") is not None:
        mirror_size = int(n_row["ask_sz"] == y_row["bid_sz"])

    row: dict[str, Any] = {
        "pair_id": pair.pair_id,
        "tier": pair.tier,
        "kalshi_ticker": pair.kalshi_ticker,
        "poly_yes_token_id": pair.poly_yes_token_id,
        "poly_no_token_id": pair.poly_no_token_id,
        "event_family": pair.event_family,
        "g_ns": g_ns,
        "k_sweep_id": sweep["sweep_id"],
        "k_recv_ns": sweep["recv_ns"],
        "p_yes_recv_ns": y_row["recv_ns"],
        "p_no_recv_ns": n_row["recv_ns"],
        "staleness_ms": decimal_string(
            Decimal(g_ns - sweep["recv_ns"]) / Decimal(1_000_000)
        ),
        "eligible": int(eligible),
        "yes_bid_K": k_row.get("yes_bid"),
        "yes_bid_sz_K": k_row.get("yes_bid_sz"),
        "yes_ask_K": k_row.get("yes_ask"),
        "yes_ask_sz_K": k_row.get("yes_ask_sz"),
        "bid_YES_P": y_row.get("bid"),
        "bid_sz_YES_P": y_row.get("bid_sz"),
        "ask_YES_P": y_row.get("ask"),
        "ask_sz_YES_P": y_row.get("ask_sz"),
        "ask_NO_P": n_row.get("ask"),
        "ask_sz_NO_P": n_row.get("ask_sz"),
        "mirror_price_ok": "" if mirror_price is None else mirror_price,
        "gross_KP": "" if kp is None else kp.gross,
        "gross_PK": "" if pk is None else pk.gross,
        "q_KP": "" if kp is None else kp.q,
        "q_PK": "" if pk is None else pk.q,
        "best_dir": best_name,
        "cf_gap_micro_best": "",
        "cf_gap_per_dollar_best": "",
    }
    row.update(_direction_columns("KP", kp))
    row.update(_direction_columns("PK", pk))
    if best is not None and best.gross > 0:
        row["cf_gap_micro_best"] = decimal_string(best.cf_micro)
        row["cf_gap_per_dollar_best"] = decimal_string(best.per_dollar_micro)

    internal = {
        "kp": kp,
        "pk": pk,
        "best_name": best_name,
        "best": best,
        "mirror_size": mirror_size,
    }
    return row, internal


class PairAccumulator:
    def __init__(self, pair: PairInfo):
        self.pair = pair
        self.points = 0
        self.eligible = 0
        self.positives = 0
        self.signals = 0
        self.positive_per: list[float] = []
        self.signal_per: list[float] = []
        self.best_values: list[Decimal] = []
        self.gross_positive = 0
        self.fee_killed = 0

    def add(self, is_eligible: bool, kp: DirectionResult | None,
            pk: DirectionResult | None, best: DirectionResult | None) -> None:
        self.points += 1
        self.eligible += int(is_eligible)
        gross_positive = any(value is not None and value.gross > 0 for value in (kp, pk))
        self.gross_positive += int(gross_positive)
        if self.pair.tier != "2" or best is None:
            return
        self.best_values.append(best.cf_micro)
        positive = best.cf_micro > 0
        self.positives += int(positive)
        self.signals += int(positive and is_eligible)
        if gross_positive and best.cf_micro <= 0:
            self.fee_killed += 1
        if positive and best.per_dollar_micro is not None:
            self.positive_per.append(float(best.per_dollar_micro))
            if is_eligible:
                self.signal_per.append(float(best.per_dollar_micro))

    def row(self) -> dict:
        tier2 = self.pair.tier == "2"
        return {
            "pair_id": self.pair.pair_id,
            "tier": self.pair.tier,
            "kalshi_ticker": self.pair.kalshi_ticker,
            "event_family": self.pair.event_family,
            "poly_fee_rate": decimal_string(self.pair.fee_rate),
            "points_all_states": self.points,
            "points_eligible": self.eligible,
            "quote_obs_positive": self.positives if tier2 else 0,
            "signals_eligible": self.signals if tier2 else 0,
            "share_positive_all": _ratio_string(self.positives, self.points) if tier2 else "",
            "share_signal_eligible": _ratio_string(self.signals, self.eligible) if tier2 else "",
            "mean_cf_per_dollar_positive_all": _mean_string(self.positive_per) if tier2 else "",
            "mean_cf_per_dollar_signals_eligible": _mean_string(self.signal_per) if tier2 else "",
            "max_cf_gap": (
                decimal_string(max(self.best_values)) if tier2 and self.best_values else ""
            ),
            "gross_pos_share": _ratio_string(self.gross_positive, self.points),
            "fee_killed_share": (
                _ratio_string(self.fee_killed, self.gross_positive) if tier2 else ""
            ),
        }


def _ratio_string(numerator: int, denominator: int) -> str:
    if denominator == 0:
        return ""
    return decimal_string(Decimal(numerator) / Decimal(denominator))


def _mean_string(values: list[float]) -> str:
    if not values:
        return ""
    return decimal_string(Decimal(str(math.fsum(values) / len(values))))


def _new_cluster(cluster_id: tuple[str, int]) -> dict:
    return {
        "cluster": f"{cluster_id[0]}|{cluster_id[1]}",
        "event_family": cluster_id[0],
        "utc_hour": cluster_id[1],
        "n_points": 0,
        "n_signals": 0,
        "sum_signal_per_dollar": 0.0,
        "n_best_defined": 0,
        "sum_best_cf": 0.0,
    }


def add_cluster_value(clusters: dict[tuple[str, int], dict], pair: PairInfo,
                      g_ns: int, best: DirectionResult | None) -> None:
    key = (pair.event_family, g_ns // NS_PER_HOUR)
    cluster = clusters.setdefault(key, _new_cluster(key))
    cluster["n_points"] += 1
    if best is None:
        return
    cluster["n_best_defined"] += 1
    cluster["sum_best_cf"] += float(best.cf_micro)
    if best.cf_micro > 0:
        cluster["n_signals"] += 1
        if best.per_dollar_micro is not None:
            cluster["sum_signal_per_dollar"] += float(best.per_dollar_micro)


def _cluster_statistics(clusters: list[dict]) -> dict[str, float | None]:
    n_points = sum(item["n_points"] for item in clusters)
    n_signals = sum(item["n_signals"] for item in clusters)
    n_best = sum(item["n_best_defined"] for item in clusters)
    return {
        "share_positive": None if n_points == 0 else n_signals / n_points,
        "mean_cf_gap_per_dollar_positive": (
            None if n_signals == 0 else
            math.fsum(item["sum_signal_per_dollar"] for item in clusters) / n_signals
        ),
        "mean_best_cf_gap_dollars": (
            None if n_best == 0 else
            math.fsum(item["sum_best_cf"] for item in clusters) / n_best
        ),
        "n_points": n_points,
        "n_signals": n_signals,
        "n_best_defined": n_best,
    }


def _percentile_fallback(values: list[float], quantile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile of empty sequence")
    location = (len(ordered) - 1) * quantile
    lower = math.floor(location)
    upper = math.ceil(location)
    if lower == upper:
        return ordered[lower]
    weight = location - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def bootstrap_from_clusters(clusters: list[dict], b: int = 10_000,
                            seed: int = 20260902) -> dict:
    ordered = sorted(clusters, key=lambda item: item["cluster"])
    count = len(ordered)
    point = _cluster_statistics(ordered)
    for item in ordered:
        item["share_positive"] = (
            None if item["n_points"] == 0 else item["n_signals"] / item["n_points"]
        )
        item["mean_cf_gap_per_dollar_positive"] = (
            None if item["n_signals"] == 0 else
            item["sum_signal_per_dollar"] / item["n_signals"]
        )
        item["mean_best_cf_gap_dollars"] = (
            None if item["n_best_defined"] == 0 else
            item["sum_best_cf"] / item["n_best_defined"]
        )

    if count < 2:
        return {
            "cluster_count": count,
            "point_estimates": point,
            "interval_label": "UNDEFINED",
            "intervals": {name: {"label": "UNDEFINED", "low": None, "high": None,
                                  "valid_resamples": 0}
                          for name in ("share_positive",
                                       "mean_cf_gap_per_dollar_positive",
                                       "mean_best_cf_gap_dollars")},
            "per_cluster": ordered,
        }

    label = "unstable descriptive interval (<20 clusters)" if count < 20 else "defined"
    sampled: dict[str, list[float]] = {
        "share_positive": [],
        "mean_cf_gap_per_dollar_positive": [],
        "mean_best_cf_gap_dollars": [],
    }
    try:
        import numpy as np  # type: ignore
    except ImportError:
        np = None

    if np is not None:
        rng = np.random.default_rng(seed)
        draw_indices = lambda: rng.integers(0, count, size=count).tolist()
    else:
        rng_fallback = random.Random(seed)
        draw_indices = lambda: [rng_fallback.randrange(count) for _ in range(count)]

    for _ in range(b):
        pooled = [ordered[index] for index in draw_indices()]
        values = _cluster_statistics(pooled)
        for name in sampled:
            value = values[name]
            if value is not None:
                sampled[name].append(float(value))

    intervals = {}
    for name, values in sampled.items():
        if not values:
            intervals[name] = {
                "label": "UNDEFINED", "low": None, "high": None,
                "valid_resamples": 0,
            }
            continue
        if np is not None:
            low, high = np.percentile(values, [2.5, 97.5]).tolist()
        else:
            low = _percentile_fallback(values, 0.025)
            high = _percentile_fallback(values, 0.975)
        intervals[name] = {
            "label": label, "low": float(low), "high": float(high),
            "valid_resamples": len(values),
        }
    return {
        "cluster_count": count,
        "point_estimates": point,
        "interval_label": label,
        "intervals": intervals,
        "per_cluster": ordered,
    }


def assemble_runs(pair_id: str, evaluations: list[dict],
                  eligible_at: Callable[[int], bool]) -> list[dict]:
    """Turn one evaluation per sweep into maximal adjacent-positive runs."""
    runs: list[dict] = []
    active: dict | None = None

    def begin(event: dict) -> dict:
        return {
            "pair_id": pair_id,
            "direction": event["best_dir"],
            "first_sweep_id": event["sweep_id"],
            "last_sweep_id": event["sweep_id"],
            "n_polls": 1,
            "first_ns": event["recv_ns"],
            "last_ns": event["recv_ns"],
            "span_s": Decimal(0),
            "censored": "",
            "max_cf_gap": event["cf_gap"],
            "eligible_at_first_poll": int(eligible_at(event["recv_ns"])),
            "_block_keys": event["block_keys"],
            "_block_end": min(key[1] for key in event["block_keys"]),
        }

    def close(cause: str) -> None:
        nonlocal active
        if active is None:
            return
        active["censored"] = cause
        active["span_s"] = Decimal(active["last_ns"] - active["first_ns"]) / NS_PER_SECOND
        active.pop("_block_keys", None)
        active.pop("_block_end", None)
        active["span_s"] = decimal_string(active["span_s"])
        active["max_cf_gap"] = decimal_string(active["max_cf_gap"])
        runs.append(active)
        active = None

    for event in evaluations:
        if not event["valid"]:
            if active is not None:
                # Whichever censoring boundary occurs first gets the label.
                cause = "block_end" if active["_block_end"] < event["recv_ns"] else "hole"
                close(cause)
            continue

        current_keys = event.get("block_keys")
        if active is not None:
            crossed_block = (
                current_keys is None
                or current_keys != active["_block_keys"]
                or active["_block_end"] < event["recv_ns"]
            )
            if crossed_block:
                close("block_end")
            elif event.get("positive"):
                active["last_sweep_id"] = event["sweep_id"]
                active["last_ns"] = event["recv_ns"]
                active["n_polls"] += 1
                if event["cf_gap"] > active["max_cf_gap"]:
                    active["max_cf_gap"] = event["cf_gap"]
                continue
            else:
                close("")

        if event.get("positive") and current_keys is not None:
            active = begin(event)

    if active is not None:
        close("tape_end")
    return runs


def find_runs(pair: PairInfo, replay: ReplayData, grid_ns: int,
              eligible_pairs: set[tuple[str, str, int]]) -> list[dict]:
    evaluations = []
    for sweep in replay.sweeps_input:
        event = {
            "sweep_id": sweep["sweep_id"],
            "recv_ns": sweep["recv_ns"],
            "valid": sweep["valid"],
            "block_keys": None,
            "positive": False,
            "best_dir": "",
            "cf_gap": Decimal(0),
        }
        if not sweep["valid"]:
            evaluations.append(event)
            continue

        when_ns = sweep["recv_ns"]
        k_block = replay.block_at("kalshi", pair.kalshi_ticker, when_ns)
        y_block = replay.block_at("polymarket", pair.poly_yes_token_id, when_ns)
        n_block = replay.block_at("polymarket", pair.poly_no_token_id, when_ns)
        if k_block is None or y_block is None or n_block is None:
            evaluations.append(event)
            continue
        event["block_keys"] = (
            (k_block.start_ns, k_block.end_ns),
            (y_block.start_ns, y_block.end_ns),
            (n_block.start_ns, n_block.end_ns),
        )
        k_state = replay.kalshi_state_at_sweep(pair.kalshi_ticker, sweep)
        y_state = replay.poly_state(pair.poly_yes_token_id, when_ns)
        n_state = replay.poly_state(pair.poly_no_token_id, when_ns)
        if k_state is None or y_state is None or n_state is None:
            evaluations.append(event)
            continue
        kp, pk = direction_pair(k_state[0], y_state[0], n_state[0], pair.fee_rate)
        best_name, best = choose_best("2", kp, pk)
        if best is not None:
            event["best_dir"] = best_name
            event["cf_gap"] = best.cf_micro
            event["positive"] = best.cf_micro > 0
        evaluations.append(event)

    def eligible_at(when_ns: int) -> bool:
        grid_index = when_ns // grid_ns
        return (
            ("kalshi", pair.kalshi_ticker, grid_index) in eligible_pairs
            and ("polymarket", pair.poly_yes_token_id, grid_index) in eligible_pairs
        )

    return assemble_runs(pair.pair_id, evaluations, eligible_at)


def _describe(values: list[float | int | Decimal]) -> dict[str, Any]:
    numeric = [float(value) for value in values]
    if not numeric:
        return {"n": 0, "mean": None, "median": None, "p90": None, "max": None}
    return {
        "n": len(numeric),
        "mean": math.fsum(numeric) / len(numeric),
        "median": statistics.median(numeric),
        "p90": _percentile_fallback(numeric, 0.90),
        "max": max(numeric),
    }


def _fmt(value: Any) -> str:
    if value is None or value == "":
        return "UNDEFINED"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        return decimal_string(value)
    if isinstance(value, float):
        return f"{value:.9g}"
    return str(value)


def _describe_table(primary: dict, sensitivity: dict | None = None) -> list[str]:
    if sensitivity is None:
        lines = ["| statistic | value |", "|---|---:|"]
        for name in ("n", "mean", "median", "p90", "max"):
            lines.append(f"| {name} | {_fmt(primary[name])} |")
        return lines
    lines = ["| statistic | micro rounding | cent rounding |", "|---|---:|---:|"]
    for name in ("n", "mean", "median", "p90", "max"):
        lines.append(f"| {name} | {_fmt(primary[name])} | {_fmt(sensitivity[name])} |")
    return lines


def _coverage_lines(coverage: dict[str, dict[str, int]]) -> list[str]:
    lines = [
        "| tier | grid points after pilot | Kalshi state | YES-token state | "
        "NO-token state | all states | eligible all-state points |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for tier in sorted(coverage, key=lambda value: (value == "all", value)):
        item = coverage[tier]
        lines.append(
            f"| {tier} | {item['grid']} | {item['kalshi']} | {item['yes']} | "
            f"{item['no']} | {item['all']} | {item['eligible']} |"
        )
    return lines


def _bootstrap_lines(result: dict, row_word: str) -> list[str]:
    lines = [
        f"Cluster count: **{result['cluster_count']}**. Interval status: "
        f"**{result['interval_label']}**.",
        "",
        "| statistic | point estimate | 2.5% | 97.5% | interval label |",
        "|---|---:|---:|---:|---|",
    ]
    labels = {
        "share_positive": f"share of {row_word} that are positive",
        "mean_cf_gap_per_dollar_positive": "mean cf gap per dollar among positive rows",
        "mean_best_cf_gap_dollars": "mean best-direction cf gap in dollars",
    }
    for name, label in labels.items():
        interval = result["intervals"][name]
        lines.append(
            f"| {label} | {_fmt(result['point_estimates'][name])} | "
            f"{_fmt(interval['low'])} | {_fmt(interval['high'])} | {interval['label']} |"
        )
    if result["point_estimates"]["n_signals"] == 0:
        lines.extend(["", "There were zero positive rows, so their conditional mean is UNDEFINED."])
    lines.extend([
        "",
        "| cluster id | n points | n positive | share positive | mean positive cf gap per dollar | mean best cf gap |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for item in result["per_cluster"]:
        lines.append(
            f"| {item['cluster']} | {item['n_points']} | {item['n_signals']} | "
            f"{_fmt(item['share_positive'])} | "
            f"{_fmt(item['mean_cf_gap_per_dollar_positive'])} | "
            f"{_fmt(item['mean_best_cf_gap_dollars'])} |"
        )
    return lines


def depth_agreement(replay: ReplayData, depth_rows: list[dict],
                    grid_ns: int) -> dict:
    comparable = 0
    agreeing = 0
    for raw in depth_rows:
        row = _normalise_quote(raw, kalshi=True)
        ticker = str(raw.get("ticker", ""))
        when_ns = row["recv_ns"]
        sweep = replay.last_sweep(when_ns)
        if sweep is None or not sweep["valid"] or when_ns - sweep["recv_ns"] > grid_ns:
            continue
        state = replay.kalshi_row_for_sweep(ticker, sweep["sweep_id"])
        if state is None:
            continue
        comparable += 1
        if row.get("yes_bid") == state.get("yes_bid") and row.get("yes_ask") == state.get("yes_ask"):
            agreeing += 1
    return {
        "comparable": comparable,
        "agreeing": agreeing,
        "share": None if comparable == 0 else agreeing / comparable,
    }


def _run_summary_rows(runs: list[dict]) -> list[dict]:
    rows = []
    for subset_name, subset in (
        ("all", runs),
        ("eligible at first poll", [row for row in runs if int(row["eligible_at_first_poll"]) == 1]),
    ):
        for ending, selected in (
            ("uncensored", [row for row in subset if row["censored"] == ""]),
            ("censored", [row for row in subset if row["censored"] != ""]),
        ):
            polls = [int(row["n_polls"]) for row in selected]
            spans = [float(row["span_s"]) for row in selected]
            rows.append({
                "subset": subset_name,
                "ending": ending,
                "n": len(selected),
                "ge2": sum(value >= 2 for value in polls),
                "ge3": sum(value >= 3 for value in polls),
                "ge5": sum(value >= 5 for value in polls),
                "polls": _describe(polls),
                "spans": _describe(spans),
            })
    return rows


def _new_pool_metrics() -> dict:
    return {
        "points": 0,
        "best_defined": 0,
        "positive": 0,
        "cf_micro": [],
        "cf_cent": [],
        "per_micro": [],
        "per_cent": [],
        "gross_positive": 0,
        "fee_killed": 0,
        "gross_values": [],
    }


def _add_pool(metrics: dict, kp: DirectionResult | None,
              pk: DirectionResult | None, best: DirectionResult | None) -> None:
    metrics["points"] += 1
    if best is not None:
        metrics["best_defined"] += 1
    positives = [value.gross for value in (kp, pk)
                 if value is not None and value.gross > 0]
    if positives:
        metrics["gross_positive"] += 1
        metrics["gross_values"].append(max(positives))
        if best is not None and best.cf_micro <= 0:
            metrics["fee_killed"] += 1
    if best is None or best.cf_micro <= 0:
        return
    if best.gross <= 0:
        raise AssertionError("positive after-fee value with non-positive gross gap")
    metrics["positive"] += 1
    metrics["cf_micro"].append(best.cf_micro)
    metrics["cf_cent"].append(best.cf_cent)
    if best.per_dollar_micro is not None:
        metrics["per_micro"].append(best.per_dollar_micro)
    if best.per_dollar_cent is not None:
        metrics["per_cent"].append(best.per_dollar_cent)


def _teardown_payload(pair: PairInfo, row: dict, best_name: str,
                      best: DirectionResult, pool: str) -> dict:
    return {
        "role": "",
        "pool": pool,
        "pair_id": pair.pair_id,
        "tier": pair.tier,
        "kalshi_ticker": pair.kalshi_ticker,
        "poly_yes_token_id": pair.poly_yes_token_id,
        "poly_no_token_id": pair.poly_no_token_id,
        "g_ns": int(row["g_ns"]),
        "k_sweep_id": int(row["k_sweep_id"]),
        "k_recv_ns": int(row["k_recv_ns"]),
        "p_yes_recv_ns": int(row["p_yes_recv_ns"]),
        "p_no_recv_ns": int(row["p_no_recv_ns"]),
        "best_dir": best_name,
        "q": best.q,
        "quotes": {
            "yes_bid_K": row["yes_bid_K"],
            "yes_bid_sz_K": row["yes_bid_sz_K"],
            "yes_ask_K": row["yes_ask_K"],
            "yes_ask_sz_K": row["yes_ask_sz_K"],
            "bid_YES_P": row["bid_YES_P"],
            "bid_sz_YES_P": row["bid_sz_YES_P"],
            "ask_YES_P": row["ask_YES_P"],
            "ask_sz_YES_P": row["ask_sz_YES_P"],
            "ask_NO_P": row["ask_NO_P"],
            "ask_sz_NO_P": row["ask_sz_NO_P"],
        },
        "fee_k_micro": decimal_string(best.fee_k_micro),
        "fee_k_cent": decimal_string(best.fee_k_cent),
        "fee_p": decimal_string(best.fee_p),
        "cost": decimal_string(best.cost_micro),
        "cf_gap_micro": decimal_string(best.cf_micro),
        "cf_gap_per_dollar": decimal_string(best.per_dollar_micro),
        "eligible": int(row["eligible"]),
        "_sort_cf": best.cf_micro,
        "_identity": (pair.pair_id, int(row["g_ns"])),
    }


def select_teardown(eligible_records: list[dict], all_records: list[dict],
                    seed: int) -> list[dict]:
    eligible_sorted = sorted(
        eligible_records,
        key=lambda item: (item["_sort_cf"], item["pair_id"], item["g_ns"]),
    )
    all_sorted = sorted(
        all_records,
        key=lambda item: (item["_sort_cf"], item["pair_id"], item["g_ns"]),
    )
    selections: list[dict] = []

    def add(role: str, record: dict | None) -> None:
        if record is None:
            selections.append({
                "role": role,
                "status": "not available: no positive Tier 2 row remained",
            })
            return
        copied = {key: value for key, value in record.items() if not key.startswith("_")}
        copied["role"] = role
        selections.append(copied)

    source = eligible_sorted if eligible_sorted else all_sorted
    add("largest_cf_gap", source[-1] if source else None)
    add("median_cf_gap", source[(len(source) - 1) // 2] if source else None)

    chosen = {
        record.get("_identity") for record in source
        if any(item.get("pair_id") == record.get("pair_id")
               and item.get("g_ns") == record.get("g_ns") for item in selections)
    }
    remaining_eligible = [row for row in eligible_sorted if row["_identity"] not in chosen]
    rng = random.Random(seed)
    take = min(3, len(remaining_eligible))
    random_records = rng.sample(remaining_eligible, take) if take else []
    chosen.update(row["_identity"] for row in random_records)
    if len(random_records) < 3:
        fallback = [row for row in all_sorted if row["_identity"] not in chosen]
        needed = min(3 - len(random_records), len(fallback))
        if needed:
            random_records.extend(rng.sample(fallback, needed))
    for index in range(3):
        add(f"random_{index + 1}", random_records[index] if index < len(random_records) else None)

    selections.append({
        "role": "largest_loss_D1s",
        "status": "not defined: no replay at D = 1 s exists for a polled Kalshi book (amendment 2(b))",
    })
    return selections


def build_report(context: dict) -> str:
    meta = context["meta"]
    coverage = context["coverage"]
    eligible_metrics = context["pool_metrics"]["eligible"]
    all_metrics = context["pool_metrics"]["all_verified"]
    lines = [
        "# EXPLORATORY displayed-gap analysis",
        "",
        "`cf_gap` is the common-outcome counterfactual after-fee gap: what the displayed "
        "quotes would leave after fees if both non-equivalent contracts settled the same way. "
        "It is descriptive, not a settlement outcome or realized return; no orders were "
        "submitted, and the calculation does not establish fillability or a guaranteed payoff. "
        "The paired contracts need not settle alike, so their combined payout can be $0, $1, or $2.",
        "",
        "## EXPLORATORY 0. Inputs and coverage",
        "",
        f"Run id: `{meta.get('run_id', '')}`. Grid: {meta['grid_ns']} ns. "
        f"Decision points span integer grid multiples from {_fmt(context['first_grid_ns'])} "
        f"through {_fmt(context['last_grid_ns'])}.",
        "",
        "The cohort uses tiers from `pairs.csv`, assigned by the confirmatory blind review of "
        "amendment 3. Pair counts: "
        + ", ".join(f"Tier {tier}: {count}" for tier, count in sorted(context["pair_counts"].items()))
        + ".",
        "",
        *_coverage_lines(coverage),
        "",
        f"Points with Kalshi and YES-token states but no NO-token state: "
        f"{context['dropped_for_no']}.",
        "",
        "Invalid-sweep reasons are counted independently and may overlap: "
        f"status={context['invalid_counts']['status']}, "
        f"partial={context['invalid_counts']['partial']}, "
        f"slow={context['invalid_counts']['slow']}; invalid sweeps="
        f"{context['invalid_counts']['invalid_total']}.",
        "",
        "Kalshi staleness in milliseconds among points with a Kalshi state:",
        "",
        *_describe_table(_describe(context["staleness_ms"])),
        "",
        f"Kalshi sweep/depth best-price agreement: "
        f"{context['depth_agreement']['agreeing']}/{context['depth_agreement']['comparable']} "
        f"({_fmt(context['depth_agreement']['share'])}). The comparison uses depth rows with "
        "a valid, at-most-one-grid-old sweep state and compares the YES bid and ask jointly.",
        "",
        f"Polymarket mirror price agreement among comparable all-state points: "
        f"{context['mirror']['price_ok']}/{context['mirror']['price_n']} "
        f"({_fmt(context['mirror']['price_share'])}); size agreement: "
        f"{context['mirror']['size_ok']}/{context['mirror']['size_n']} "
        f"({_fmt(context['mirror']['size_share'])}). The NO-token ask is read directly; it is "
        "never inferred from the YES-token bid.",
        "",
        f"Fee-rate cross-check: {len(context['market_audit']['fee_rate_mismatches'])} mismatch(es); "
        f"{len(context['market_audit']['fee_rate_fallback_pair_ids'])} pair(s) used the CSV rate "
        "because no usable object rate was present. Market-object values take precedence. "
        f"Event-family ticker fallback count: "
        f"{context['market_audit']['event_family_fallback_count']}.",
        "",
        "The general Kalshi taker rate of 0.07 was applied to every Kalshi leg; Kalshi market "
        "objects have no fee fields.",
        "",
        "## EXPLORATORY 1. Eligible common-outcome counterfactual after-fee gap signals, Tier 2",
        "",
        f"Eligible Tier 2 decision points: {eligible_metrics['points']}; signals under the "
        f"1(l) definition: {eligible_metrics['positive']}; share: "
        f"{_fmt(None if eligible_metrics['points'] == 0 else eligible_metrics['positive'] / eligible_metrics['points'])}.",
        "",
        "## EXPLORATORY 2. Eligible common-outcome counterfactual after-fee gap distributions, Tier 2",
        "",
        "Cf gap per dollar among eligible signals:",
        "",
        *_describe_table(_describe(eligible_metrics["per_micro"]),
                         _describe(eligible_metrics["per_cent"])),
        "",
        "Cf gap in dollars among eligible signals:",
        "",
        *_describe_table(_describe(eligible_metrics["cf_micro"]),
                         _describe(eligible_metrics["cf_cent"])),
        "",
        "## EXPLORATORY 3. Eligible common-outcome counterfactual after-fee gap fee wedge, Tier 2",
        "",
        f"Rows with gross gap above zero in either direction: "
        f"{eligible_metrics['gross_positive']}. Of those, {eligible_metrics['fee_killed']} "
        f"({_fmt(None if eligible_metrics['gross_positive'] == 0 else eligible_metrics['fee_killed'] / eligible_metrics['gross_positive'])}) "
        "had best-direction cf gap at or below zero after fees. Gross gap, in micro-dollars per "
        "contract, uses the larger positive directional value:",
        "",
        *_describe_table(_describe(eligible_metrics["gross_values"])),
        "",
        "## EXPLORATORY 4. Eligible common-outcome counterfactual after-fee gap cluster bootstrap, Tier 2",
        "",
        *(_bootstrap_lines(context["bootstrap"]["eligible"], "eligible decision points")),
        "",
        "## EXPLORATORY 5. Presence at adjacent 2 s polls",
        "",
        "For each run, the gap was observed at k adjacent valid poll snapshots (2 s apart); "
        "its continuity between snapshots is unknown. B3 required an unavailable replay series; "
        "this adjacent-poll table is not the pre-registered B3 statistic.",
        "",
        "| subset | ending | runs | n polls >=2 | >=3 | >=5 | median n polls | p90 n polls | median span s | p90 span s |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in context["run_summary"]:
        lines.append(
            f"| {row['subset']} | {row['ending']} | {row['n']} | {row['ge2']} | "
            f"{row['ge3']} | {row['ge5']} | {_fmt(row['polls']['median'])} | "
            f"{_fmt(row['polls']['p90'])} | {_fmt(row['spans']['median'])} | "
            f"{_fmt(row['spans']['p90'])} |"
        )
    lines.extend([
        "",
        "## EXPLORATORY 6. Per-pair common-outcome counterfactual after-fee gap table, Tier 2",
        "",
        "Top 20 pairs by eligible signal count are shown below. The complete table is in `per_pair.csv`. "
        "This is not the pre-registered B5 test; no confirmatory family remains, so no "
        "multiple-testing correction is applied.",
        "",
        "| pair | ticker | family | eligible points | signals | max cf gap |",
        "|---|---|---|---:|---:|---:|",
    ])
    tier2_pair_rows = [row for row in context["per_pair_rows"] if row["tier"] == "2"]
    tier2_pair_rows.sort(key=lambda row: (-int(row["signals_eligible"]), row["pair_id"]))
    for row in tier2_pair_rows[:20]:
        lines.append(
            f"| {row['pair_id']} | {row['kalshi_ticker']} | {row['event_family']} | "
            f"{row['points_eligible']} | {row['signals_eligible']} | {_fmt(row['max_cf_gap'])} |"
        )
    lines.extend([
        "",
        "## EXPLORATORY 7. Tier 3 common-outcome counterfactual after-fee gap bounds",
        "",
        "Each direction is a bound only, orientation not resolved. Tier 3 is excluded from every "
        "pooled count, distribution, and bootstrap above and below.",
        "",
        "| direction | label | all-state points | positive rows | eligible positive rows | max cf gap |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for name in ("KP", "PK"):
        item = context["tier3"][name]
        lines.append(
            f"| {name} | bound only, orientation not resolved | {item['points']} | "
            f"{item['positive']} | {item['eligible_positive']} | {_fmt(item['max_cf'])} |"
        )
    lines.extend([
        "",
        "## EXPLORATORY 8. Common-outcome counterfactual after-fee gap teardown selections",
        "",
        "| role | pool | pair | grid time ns |",
        "|---|---|---|---:|",
    ])
    for item in context["teardown"]:
        if item["role"] == "largest_loss_D1s":
            continue
        lines.append(
            f"| {item['role']} | {item.get('pool', '')} | {item.get('pair_id', '')} | "
            f"{item.get('g_ns', '')} |"
        )
    lines.extend([
        "",
        "The D = 1 s loss selection is not defined because amendment 2(b) provides no replay at "
        "that offset for the polled Kalshi book.",
        "",
        "## EXPLORATORY 9. Not computed and why",
        "",
        "The delay curve and B1/B2 require replay absent under amendment 2(b). Holm correction "
        "is omitted because no confirmatory family remains. Fill and adverse-arrival scenarios, "
        "one-leg unwind, B4, and Kelly sizing under 1(q) are also outside this displayed-quote analysis.",
        "",
        "## EXPLORATORY appendix: quoted-price discrepancies in non-equivalent contracts without the pre-registered liquidity filter (any displayed size; not a tradable set)",
        "",
        "### EXPLORATORY appendix 1. All-verified common-outcome counterfactual after-fee gap quote observations, Tier 2",
        "",
        f"All-verified Tier 2 decision points: {all_metrics['points']}; quote observations: "
        f"{all_metrics['positive']}; share: "
        f"{_fmt(None if all_metrics['points'] == 0 else all_metrics['positive'] / all_metrics['points'])}.",
        "",
        "### EXPLORATORY appendix 2. All-verified common-outcome counterfactual after-fee gap distributions, Tier 2",
        "",
        "Cf gap per dollar among quote observations:",
        "",
        *_describe_table(_describe(all_metrics["per_micro"]), _describe(all_metrics["per_cent"])),
        "",
        "Cf gap in dollars among quote observations:",
        "",
        *_describe_table(_describe(all_metrics["cf_micro"]), _describe(all_metrics["cf_cent"])),
        "",
        "### EXPLORATORY appendix 3. All-verified common-outcome counterfactual after-fee gap fee wedge, Tier 2",
        "",
        f"Rows with gross gap above zero in either direction: {all_metrics['gross_positive']}. "
        f"Rows at or below zero after fees: {all_metrics['fee_killed']} "
        f"({_fmt(None if all_metrics['gross_positive'] == 0 else all_metrics['fee_killed'] / all_metrics['gross_positive'])}).",
        "",
        *_describe_table(_describe(all_metrics["gross_values"])),
        "",
        "### EXPLORATORY appendix 4. All-verified common-outcome counterfactual after-fee gap cluster bootstrap, Tier 2",
        "",
        *(_bootstrap_lines(context["bootstrap"]["all_verified"], "all-verified decision points")),
        "",
    ])
    report = "\n".join(lines)
    lowered = report.lower()
    found = [word for word in FORBIDDEN_REPORT_WORDS if word in lowered]
    if found:
        raise AssertionError(f"forbidden report word(s): {found}")
    for line in report.splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip()
            if not title.startswith("EXPLORATORY"):
                raise AssertionError(f"heading lacks EXPLORATORY: {line}")
    return report


def _resolve_market_objects(inputs: Path, supplied: Path | None) -> Path:
    if supplied is not None:
        return supplied
    matches = sorted(inputs.glob("market_objects_*.json.gz"))
    if len(matches) != 1:
        raise FileNotFoundError(
            "--market-objects is required unless inputs contains exactly one matching file"
        )
    return matches[0]


def _progress(started: float, stage: str) -> None:
    print(f"stage={stage} elapsed_s={time.monotonic() - started:.3f}", flush=True)


def run_analysis(inputs: str | Path, out: str | Path, pairs_path: str | Path,
                 market_objects_path: str | Path | None = None,
                 tiers: tuple[str, ...] = ("2", "3"), bootstrap_b: int = 10_000,
                 seed: int = 20260902) -> dict:
    started = time.monotonic()
    inputs = Path(inputs)
    out = Path(out)
    pairs_path = Path(pairs_path)
    out.mkdir(parents=True, exist_ok=True)
    market_objects = _resolve_market_objects(
        inputs, None if market_objects_path is None else Path(market_objects_path)
    )

    with (inputs / "meta.json").open("r", encoding="utf-8") as handle:
        meta = json.load(handle)
    grid_ns = int(meta["grid_ns"])
    pilot_end_ns = int(meta["pilot_end_ns"])
    last_ns = int(meta["last_ns"])
    first_grid_index = (pilot_end_ns + grid_ns - 1) // grid_ns
    last_grid_index = last_ns // grid_ns
    if first_grid_index <= last_grid_index:
        grid_indices = range(first_grid_index, last_grid_index + 1)
        first_grid_ns: int | None = first_grid_index * grid_ns
        last_grid_ns: int | None = last_grid_index * grid_ns
    else:
        grid_indices = range(0)
        first_grid_ns = None
        last_grid_ns = None
    grid_count = len(grid_indices)

    raw_pairs = read_csv_rows(pairs_path)
    selected_pairs = [_pair_from_row(row) for row in raw_pairs if str(row.get("tier")) in tiers]
    pair_counts: dict[str, int] = defaultdict(int)
    for pair in selected_pairs:
        pair_counts[pair.tier] += 1
    market_audit = apply_market_objects(selected_pairs, market_objects)
    _progress(started, "metadata_and_pairs_loaded")

    sweep_rows = read_csv_rows(inputs / "kalshi_sweeps.csv")
    kalshi_rows = read_csv_rows(inputs / "kalshi_tob_2s.csv.gz")
    depth_rows = read_csv_rows(inputs / "kalshi_depth_top.csv.gz")
    poly_rows = read_csv_rows(inputs / "poly_tob.csv.gz")
    block_rows = read_csv_rows(inputs / "blocks.csv")
    eligible_rows = read_csv_rows(inputs / "eligible_grid.csv")
    replay = ReplayData(sweep_rows, kalshi_rows, poly_rows, block_rows)
    eligible_membership = {
        (str(row.get("venue", "")), str(row.get("market", "")), int(row["grid_index"]))
        for row in eligible_rows if _int(row.get("grid_index")) is not None
    }
    _progress(started, "capture_inputs_loaded")

    invalid_counts = {
        "status": sum(row["http_status"] != 200 for row in replay.sweeps_input),
        "partial": sum(row["returned"] != row["requested"] for row in replay.sweeps_input),
        "slow": sum(row["rt_ms"] is None or row["rt_ms"] > 5000
                    for row in replay.sweeps_input),
        "invalid_total": sum(not row["valid"] for row in replay.sweeps_input),
    }
    depth_result = depth_agreement(replay, depth_rows, grid_ns)

    coverage: dict[str, dict[str, int]] = {}
    for tier in sorted(pair_counts):
        coverage[tier] = {name: 0 for name in ("grid", "kalshi", "yes", "no", "all", "eligible")}
    coverage["all"] = {name: 0 for name in ("grid", "kalshi", "yes", "no", "all", "eligible")}

    pair_accumulators = {pair.pair_id: PairAccumulator(pair) for pair in selected_pairs}
    pool_metrics = {"eligible": _new_pool_metrics(), "all_verified": _new_pool_metrics()}
    clusters: dict[str, dict[tuple[str, int], dict]] = {
        "eligible": {}, "all_verified": {},
    }
    staleness_ms: list[float] = []
    dropped_for_no = 0
    mirror = {"price_n": 0, "price_ok": 0, "size_n": 0, "size_ok": 0}
    all_positive_records: list[dict] = []
    eligible_positive_records: list[dict] = []
    tier3 = {
        "KP": {"points": 0, "positive": 0, "eligible_positive": 0, "max_cf": None},
        "PK": {"points": 0, "positive": 0, "eligible_positive": 0, "max_cf": None},
    }

    grid_path = out / "grid_points.csv.gz"
    signals_path = out / "signals.csv.gz"
    with _open_text(grid_path, "wt") as grid_handle, _open_text(signals_path, "wt") as signal_handle:
        grid_writer = csv.DictWriter(grid_handle, fieldnames=GRID_COLUMNS, extrasaction="ignore")
        signal_writer = csv.DictWriter(signal_handle, fieldnames=GRID_COLUMNS, extrasaction="ignore")
        grid_writer.writeheader()
        signal_writer.writeheader()
        for pair_index, pair in enumerate(selected_pairs, 1):
            accumulator = pair_accumulators[pair.pair_id]
            for tier_key in (pair.tier, "all"):
                coverage[tier_key]["grid"] += grid_count
            for grid_index in grid_indices:
                g_ns = grid_index * grid_ns
                k_state = replay.kalshi_state(pair.kalshi_ticker, g_ns, grid_ns)
                y_state = replay.poly_state(pair.poly_yes_token_id, g_ns)
                n_state = replay.poly_state(pair.poly_no_token_id, g_ns)
                for tier_key in (pair.tier, "all"):
                    coverage[tier_key]["kalshi"] += int(k_state is not None)
                    coverage[tier_key]["yes"] += int(y_state is not None)
                    coverage[tier_key]["no"] += int(n_state is not None)
                if k_state is not None:
                    staleness_ms.append((g_ns - k_state[1]["recv_ns"]) / 1_000_000)
                if k_state is not None and y_state is not None and n_state is None:
                    dropped_for_no += 1
                if k_state is None or y_state is None or n_state is None:
                    continue

                is_eligible = (
                    ("kalshi", pair.kalshi_ticker, grid_index) in eligible_membership
                    and ("polymarket", pair.poly_yes_token_id, grid_index) in eligible_membership
                )
                for tier_key in (pair.tier, "all"):
                    coverage[tier_key]["all"] += 1
                    coverage[tier_key]["eligible"] += int(is_eligible)
                row, internal = make_grid_row(pair, g_ns, is_eligible, k_state, y_state, n_state)
                serialised = {name: "" if row.get(name) is None else row.get(name, "")
                              for name in GRID_COLUMNS}
                grid_writer.writerow(serialised)
                kp = internal["kp"]
                pk = internal["pk"]
                best = internal["best"]
                accumulator.add(is_eligible, kp, pk, best)

                if row["mirror_price_ok"] != "":
                    mirror["price_n"] += 1
                    mirror["price_ok"] += int(row["mirror_price_ok"])
                if internal["mirror_size"] is not None:
                    mirror["size_n"] += 1
                    mirror["size_ok"] += int(internal["mirror_size"])

                if pair.tier == "2":
                    _add_pool(pool_metrics["all_verified"], kp, pk, best)
                    add_cluster_value(clusters["all_verified"], pair, g_ns, best)
                    if is_eligible:
                        _add_pool(pool_metrics["eligible"], kp, pk, best)
                        add_cluster_value(clusters["eligible"], pair, g_ns, best)
                    if best is not None and best.cf_micro > 0:
                        record = _teardown_payload(
                            pair, row, internal["best_name"], best,
                            "eligible" if is_eligible else "all_verified",
                        )
                        all_positive_records.append(record)
                        if is_eligible:
                            eligible_positive_records.append(record)
                            signal_writer.writerow(serialised)
                else:
                    for name, value in (("KP", kp), ("PK", pk)):
                        if value is None:
                            continue
                        item = tier3[name]
                        item["points"] += 1
                        if value.cf_micro > 0:
                            item["positive"] += 1
                            item["eligible_positive"] += int(is_eligible)
                        if item["max_cf"] is None or value.cf_micro > item["max_cf"]:
                            item["max_cf"] = value.cf_micro
            if pair_index % 25 == 0 or pair_index == len(selected_pairs):
                _progress(started, f"grid_pairs_{pair_index}_of_{len(selected_pairs)}")

    if mirror["price_n"]:
        mirror["price_share"] = mirror["price_ok"] / mirror["price_n"]
    else:
        mirror["price_share"] = None
    if mirror["size_n"]:
        mirror["size_share"] = mirror["size_ok"] / mirror["size_n"]
    else:
        mirror["size_share"] = None
    _progress(started, "grid_outputs_written")

    per_pair_rows = [pair_accumulators[pair.pair_id].row() for pair in selected_pairs]
    write_csv_rows(out / "per_pair.csv", PER_PAIR_COLUMNS, per_pair_rows)

    runs = []
    tier2_pairs = [pair for pair in selected_pairs if pair.tier == "2"]
    for pair_index, pair in enumerate(tier2_pairs, 1):
        runs.extend(find_runs(pair, replay, grid_ns, eligible_membership))
        if pair_index % 50 == 0 or pair_index == len(tier2_pairs):
            _progress(started, f"run_pairs_{pair_index}_of_{len(tier2_pairs)}")
    write_csv_rows(out / "runs.csv", RUN_COLUMNS, runs)

    bootstrap = {
        "B": int(bootstrap_b),
        "seed": int(seed),
        "eligible": bootstrap_from_clusters(
            list(clusters["eligible"].values()), bootstrap_b, seed
        ),
        "all_verified": bootstrap_from_clusters(
            list(clusters["all_verified"].values()), bootstrap_b, seed
        ),
    }
    with (out / "bootstrap.json").open("w", encoding="utf-8") as handle:
        json.dump(_jsonable(bootstrap), handle, indent=2, sort_keys=True)
        handle.write("\n")
    _progress(started, "runs_and_bootstrap_written")

    teardown = select_teardown(eligible_positive_records, all_positive_records, seed)
    with (out / "teardown_signals.json").open("w", encoding="utf-8") as handle:
        json.dump(_jsonable(teardown), handle, indent=2, sort_keys=True)
        handle.write("\n")

    context = {
        "meta": meta,
        "coverage": coverage,
        "pair_counts": dict(pair_counts),
        "first_grid_ns": first_grid_ns,
        "last_grid_ns": last_grid_ns,
        "dropped_for_no": dropped_for_no,
        "invalid_counts": invalid_counts,
        "staleness_ms": staleness_ms,
        "depth_agreement": depth_result,
        "mirror": mirror,
        "market_audit": market_audit,
        "pool_metrics": pool_metrics,
        "bootstrap": bootstrap,
        "runs": runs,
        "run_summary": _run_summary_rows(runs),
        "per_pair_rows": per_pair_rows,
        "tier3": tier3,
        "teardown": teardown,
    }
    report = build_report(context)
    (out / "gaps_report.md").write_text(report, encoding="utf-8")
    _progress(started, "report_and_teardown_written")

    print("coverage:")
    for line in _coverage_lines(coverage):
        print(line)
    result = {
        "coverage": coverage,
        "signals_eligible": pool_metrics["eligible"]["positive"],
        "quote_observations": pool_metrics["all_verified"]["positive"],
        "runs": len(runs),
        "out": str(out),
    }
    _progress(started, "complete")
    return result


def _write_fixture_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    write_csv_rows(path, columns, rows)


def _build_selftest_fixture(root: Path) -> tuple[Path, Path, Path]:
    inputs = root / "inputs"
    out = root / "out"
    inputs.mkdir(parents=True)
    base = 1_000_000_000_000
    grid_ns = 10 * NS_PER_SECOND
    meta = {
        "grid_ns": grid_ns,
        "pilot_end_ns": base + 10 * NS_PER_SECOND,
        "first_ns": base,
        "last_ns": base + 50 * NS_PER_SECOND,
        "run_id": "selftest",
    }
    (inputs / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

    sweeps = []
    for sweep_id in range(1, 31):
        recv_ns = base + (sweep_id - 1) * 2 * NS_PER_SECOND
        status = 500 if sweep_id == 15 else 200
        sweeps.append({
            "sweep_id": sweep_id,
            "sent_ns": recv_ns - 100_000_000,
            "recv_ns": recv_ns,
            "http_status": status,
            "requested": 3,
            "returned": 3 if status == 200 else 0,
            "rt_ms": 100,
            "slow": 0,
        })
    _write_fixture_csv(
        inputs / "kalshi_sweeps.csv",
        ["sweep_id", "sent_ns", "recv_ns", "http_status", "requested", "returned", "rt_ms", "slow"],
        sweeps,
    )

    pair_rows = [
        {
            "pair_id": "A", "kalshi_ticker": "EVTA-A", "poly_condition_id": "CA",
            "poly_yes_token_id": "AY", "poly_no_token_id": "AN",
            "poly_fee_rate": "0.04", "tier": "2",
        },
        {
            "pair_id": "B", "kalshi_ticker": "EVTB-B", "poly_condition_id": "CB",
            "poly_yes_token_id": "BY", "poly_no_token_id": "BN",
            "poly_fee_rate": "0.04", "tier": "2",
        },
        {
            "pair_id": "C", "kalshi_ticker": "EVTC-C", "poly_condition_id": "CC",
            "poly_yes_token_id": "CY", "poly_no_token_id": "CN",
            "poly_fee_rate": "0.04", "tier": "3",
        },
    ]
    pair_columns = [
        "pair_id", "kalshi_ticker", "poly_condition_id", "poly_yes_token_id",
        "poly_no_token_id", "poly_fee_rate", "tier",
    ]
    pairs_path = root / "pairs.csv"
    _write_fixture_csv(pairs_path, pair_columns, pair_rows)

    k_values = {
        "EVTA-A": (300_000, 100 * SIZE_SCALE, 400_000, 100 * SIZE_SCALE),
        "EVTB-B": (300_000, 100 * SIZE_SCALE, 600_000, 100 * SIZE_SCALE),
        "EVTC-C": (550_000, 100 * SIZE_SCALE, 400_000, 100 * SIZE_SCALE),
    }
    k_rows = []
    depth_rows = []
    for ticker, values in k_values.items():
        bid, bid_sz, ask, ask_sz = values
        k_rows.append({
            "ticker": ticker, "recv_ns": base, "sweep_id": 1,
            "yes_bid": bid, "yes_bid_sz": bid_sz,
            "yes_ask": ask, "yes_ask_sz": ask_sz,
        })
        depth_rows.append({
            "ticker": ticker, "recv_ns": base, "verified": 1,
            "yes_bid": bid, "yes_bid_sz": bid_sz,
            "yes_ask": ask, "yes_ask_sz": ask_sz,
        })
    quote_columns_k = [
        "ticker", "recv_ns", "sweep_id", "yes_bid", "yes_bid_sz", "yes_ask", "yes_ask_sz",
    ]
    _write_fixture_csv(inputs / "kalshi_tob_2s.csv.gz", quote_columns_k, k_rows)
    _write_fixture_csv(
        inputs / "kalshi_depth_top.csv.gz",
        ["ticker", "recv_ns", "verified", "yes_bid", "yes_bid_sz", "yes_ask", "yes_ask_sz"],
        depth_rows,
    )

    p_values = {
        "AY": (250_000, 50 * SIZE_SCALE, 700_000, 50 * SIZE_SCALE),
        "AN": (600_000, 50 * SIZE_SCALE, 370_000, 50 * SIZE_SCALE),
        "BY": (200_000, 50 * SIZE_SCALE, 700_000, 50 * SIZE_SCALE),
        "BN": (400_000, 50 * SIZE_SCALE, 500_000, 50 * SIZE_SCALE),
        "CY": (600_000, 50 * SIZE_SCALE, 350_000, 50 * SIZE_SCALE),
        "CN": (650_000, 50 * SIZE_SCALE, 350_000, 50 * SIZE_SCALE),
    }
    p_rows = []
    for token, values in p_values.items():
        bid, bid_sz, ask, ask_sz = values
        p_rows.append({
            "token": token, "recv_ns": base, "verified": 0,
            "bid": bid, "bid_sz": bid_sz, "ask": ask, "ask_sz": ask_sz,
        })
    _write_fixture_csv(
        inputs / "poly_tob.csv.gz",
        ["token", "recv_ns", "verified", "bid", "bid_sz", "ask", "ask_sz"],
        p_rows,
    )

    blocks = []
    end = base + 60 * NS_PER_SECOND
    for ticker in k_values:
        blocks.append({
            "venue": "kalshi", "market": ticker, "start_ns": base,
            "end_ns": end, "reason_ended": "end_of_tape",
        })
    for token in p_values:
        blocks.append({
            "venue": "polymarket", "market": token, "start_ns": base,
            "end_ns": end, "reason_ended": "end_of_tape",
        })
    _write_fixture_csv(
        inputs / "blocks.csv",
        ["venue", "market", "start_ns", "end_ns", "reason_ended"], blocks,
    )

    eligible = []
    for pair in pair_rows:
        for offset in range(0, 6):
            index = (base + offset * grid_ns) // grid_ns
            eligible.append({"venue": "kalshi", "market": pair["kalshi_ticker"], "grid_index": index})
            eligible.append({"venue": "polymarket", "market": pair["poly_yes_token_id"], "grid_index": index})
    _write_fixture_csv(
        inputs / "eligible_grid.csv", ["venue", "market", "grid_index"], eligible,
    )

    objects = {"kalshi": {}, "polymarket": {}}
    for pair in pair_rows:
        objects["kalshi"][pair["kalshi_ticker"]] = {
            "status": 200,
            "body": {"market": {"event_ticker": pair["kalshi_ticker"].rsplit("-", 1)[0]}},
        }
        objects["polymarket"][pair["poly_condition_id"]] = {
            "status": 200,
            "body": [{
                "conditionId": pair["poly_condition_id"],
                "clobTokenIds": json.dumps([
                    pair["poly_yes_token_id"], pair["poly_no_token_id"]
                ]),
                "feesEnabled": True,
                "feeSchedule": {"rate": 0.04},
            }],
        }
    object_path = inputs / "market_objects_selftest.json.gz"
    with gzip.open(object_path, "wt", encoding="utf-8") as handle:
        json.dump({"objects": objects}, handle)
    return inputs, out, pairs_path


def run_selftest() -> None:
    with tempfile.TemporaryDirectory(prefix="gaps_selftest_") as directory:
        inputs, out, pairs_path = _build_selftest_fixture(Path(directory))
        result = run_analysis(
            inputs, out, pairs_path,
            inputs / "market_objects_selftest.json.gz",
            tiers=("2", "3"), bootstrap_b=100, seed=20260902,
        )
        assert result["coverage"]["all"]["grid"] == 15
        assert result["coverage"]["all"]["all"] == 15
        assert result["coverage"]["all"]["eligible"] == 15
        assert result["signals_eligible"] == 5
        with gzip.open(out / "signals.csv.gz", "rt", encoding="utf-8", newline="") as handle:
            signal_rows = list(csv.DictReader(handle))
        assert len(signal_rows) == 5
        assert {row["pair_id"] for row in signal_rows} == {"A"}
        assert all(row["best_dir"] == "KP" for row in signal_rows)
        with (out / "teardown_signals.json").open("r", encoding="utf-8") as handle:
            teardown = json.load(handle)
        assert [row["role"] for row in teardown] == [
            "largest_cf_gap", "median_cf_gap", "random_1", "random_2", "random_3",
            "largest_loss_D1s",
        ]
        assert len({(row.get("pair_id"), row.get("g_ns")) for row in teardown[:5]}) == 5
        report = (out / "gaps_report.md").read_text(encoding="utf-8")
        lowered = report.lower()
        assert not [word for word in FORBIDDEN_REPORT_WORDS if word in lowered]
        required_headings = [
            "EXPLORATORY 0.", "EXPLORATORY 1.", "EXPLORATORY 2.",
            "EXPLORATORY 3.", "EXPLORATORY 4.", "EXPLORATORY 5.",
            "EXPLORATORY 6.", "EXPLORATORY 7.", "EXPLORATORY 8.",
            "EXPLORATORY 9.", "EXPLORATORY appendix:",
        ]
        assert all(heading in report for heading in required_headings)
        with (out / "per_pair.csv").open("r", encoding="utf-8", newline="") as handle:
            per_pair = {row["pair_id"]: row for row in csv.DictReader(handle)}
        assert per_pair["C"]["signals_eligible"] == "0"
        assert per_pair["C"]["max_cf_gap"] == ""
    print("selftest: PASS")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", default="outputs/analysis")
    parser.add_argument("--out", default=None)
    parser.add_argument("--pairs", default="pairs.csv")
    parser.add_argument("--market-objects", default=None)
    parser.add_argument("--tiers", default="2,3")
    parser.add_argument("--bootstrap-b", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=20260902)
    parser.add_argument("--selftest", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.selftest:
        run_selftest()
        return 0
    tiers = tuple(value.strip() for value in args.tiers.split(",") if value.strip())
    if not tiers:
        raise SystemExit("--tiers must contain at least one tier")
    if args.bootstrap_b < 1:
        raise SystemExit("--bootstrap-b must be positive")
    out = args.inputs if args.out is None else args.out
    run_analysis(
        args.inputs, out, args.pairs, args.market_objects,
        tiers=tiers, bootstrap_b=args.bootstrap_b, seed=args.seed,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
