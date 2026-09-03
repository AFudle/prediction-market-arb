"""
Pulls the retrospective series for the pairs in pairs.csv: Kalshi trades and
1-minute candlesticks (routed to /historical/ when the window is before the
cutoff) and Polymarket CLOB price history per token. Writes raw gzip JSON under
data/raw/retro/ with a RETRIEVAL_LOG.md line per file. Not run during development.
"""

import argparse
import csv
import datetime as dt
import gzip
import json
import pathlib
import sys
import time

import requests

KALSHI_BASE = "https://api.elections.kalshi.com/trade-api/v2"
CLOB_BASE = "https://clob.polymarket.com"
RETRO_DIR = pathlib.Path("data/raw/retro")
LOG_PATH = pathlib.Path("data/raw/RETRIEVAL_LOG.md")
PAIRS_PATH = pathlib.Path("pairs.csv")
TRADES_LIMIT = 1000
# The candlesticks page does not state a maximum span per request; three days
# of minutes (4320 rows) is a guess kept small enough to be safe.
CANDLE_CHUNK_S = 3 * 24 * 3600
REQUEST_GAP_S = 0.2
MAX_TRIES = 5
TIMEOUT_S = 60


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def log_retrieval(line: str) -> None:
    with LOG_PATH.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"- {line}\n")


def get_json(url: str, params: dict) -> dict | list:
    for attempt in range(MAX_TRIES):
        try:
            r = requests.get(url, params=params, timeout=TIMEOUT_S)
            if r.status_code == 200:
                time.sleep(REQUEST_GAP_S)
                return r.json()
            status = r.status_code
        except requests.RequestException as exc:
            status = f"error {exc}"
        wait = 2.0 * 2 ** attempt
        print(f"  {url} -> {status}, waiting {wait:.0f}s")
        time.sleep(wait)
    sys.exit(f"gave up on {url} after {MAX_TRIES} tries")


def save(name: str, endpoint: str, params: dict, body: object) -> None:
    RETRO_DIR.mkdir(parents=True, exist_ok=True)
    path = RETRO_DIR / f"{name}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="\n") as f:
        json.dump({"retrieved_utc": utc_now(), "endpoint": endpoint, "params": params, "body": body}, f)
    log_retrieval(f"{utc_now()} GET {endpoint} params={params} -> {path.as_posix()}")


def read_pairs(path: pathlib.Path) -> list:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def historical_cutoff() -> int:
    # historical_data doc: markets that settled before the cutoff live behind
    # /historical/. I am not certain of the field name, so the whole body is kept.
    body = get_json(f"{KALSHI_BASE}/historical/cutoff", {})
    save("kalshi_historical_cutoff", f"{KALSHI_BASE}/historical/cutoff", {}, body)
    for key in ("cutoff_ts", "cutoff", "cutoff_time"):
        if key in body:
            value = body[key]
            if isinstance(value, str) and not value.isdigit():
                return int(dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
            return int(value)
    print("warning: no cutoff field recognised, routing everything to the live endpoints")
    return 0


def kalshi_trades(ticker: str, start_ts: int, end_ts: int, cutoff: int) -> None:
    # Full pagination on cursor; is_block_trade left unset so block trades come
    # through with their flag (amendment 1(e)).
    historical = end_ts < cutoff
    url = f"{KALSHI_BASE}/historical/trades" if historical else f"{KALSHI_BASE}/markets/trades"
    pages, cursor = [], ""
    while True:
        params = {"ticker": ticker, "min_ts": start_ts, "max_ts": end_ts, "limit": TRADES_LIMIT}
        if cursor:
            params["cursor"] = cursor
        body = get_json(url, params)
        pages.append(body)
        cursor = body.get("cursor") or ""
        if not cursor or not body.get("trades"):
            break
    n = sum(len(p.get("trades", [])) for p in pages)
    save(f"kalshi_trades_{ticker}_{start_ts}_{end_ts}", url,
         {"ticker": ticker, "min_ts": start_ts, "max_ts": end_ts, "limit": TRADES_LIMIT, "pages": len(pages)}, pages)
    print(f"  {ticker}: {n} trades in {len(pages)} pages ({'historical' if historical else 'live'})")


def kalshi_candles(ticker: str, start_ts: int, end_ts: int, cutoff: int) -> None:
    series = ticker.split("-")[0]
    historical = end_ts < cutoff
    url = (f"{KALSHI_BASE}/historical/markets/{ticker}/candlesticks" if historical
           else f"{KALSHI_BASE}/series/{series}/markets/{ticker}/candlesticks")
    chunks, t0 = [], start_ts
    while t0 < end_ts:
        t1 = min(t0 + CANDLE_CHUNK_S, end_ts)
        params = {"start_ts": t0, "end_ts": t1, "period_interval": 1}
        chunks.append({"params": params, "body": get_json(url, params)})
        t0 = t1
    n = sum(len(c["body"].get("candlesticks", [])) for c in chunks)
    save(f"kalshi_candles1m_{ticker}_{start_ts}_{end_ts}", url,
         {"start_ts": start_ts, "end_ts": end_ts, "period_interval": 1, "chunks": len(chunks)}, chunks)
    print(f"  {ticker}: {n} candles in {len(chunks)} chunks")


def poly_history(token: str, label: str) -> None:
    params = {"market": token, "interval": "max", "fidelity": 1}
    body = get_json(f"{CLOB_BASE}/prices-history", params)
    save(f"poly_prices_{label}_{token[:16]}", f"{CLOB_BASE}/prices-history", params, body)
    print(f"  {label} {token[:16]}: {len(body.get('history', []))} points")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--pairs", default=str(PAIRS_PATH))
    p.add_argument("--start", required=True, help="UTC ISO date/time, start of the Kalshi window")
    p.add_argument("--end", required=True, help="UTC ISO date/time, end of the Kalshi window")
    p.add_argument("--skip-poly", action="store_true")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    to_ts = lambda s: int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())
    start_ts, end_ts = to_ts(args.start), to_ts(args.end)
    pairs = read_pairs(pathlib.Path(args.pairs))
    cutoff = historical_cutoff()
    print(f"{len(pairs)} pairs, window {start_ts}..{end_ts}, historical cutoff {cutoff}")
    for row in pairs:
        kalshi_trades(row["kalshi_ticker"], start_ts, end_ts, cutoff)
        kalshi_candles(row["kalshi_ticker"], start_ts, end_ts, cutoff)
    if not args.skip_poly:
        for row in pairs:
            poly_history(row["poly_yes_token_id"], "yes")
            poly_history(row["poly_no_token_id"], "no")
    print("done")


if __name__ == "__main__":
    main()
