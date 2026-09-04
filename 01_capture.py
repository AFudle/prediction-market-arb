"""
Captures both venues' order books for the pairs in pairs.csv (amendment 1):
Polymarket market-channel WebSocket plus REST /book snapshots, Kalshi
orderbook_delta WebSocket (only with API key env vars) plus the public REST
batch polls (amendment 2: top of book for every ticker every 2 s, full depth
every 6 s, trades on volume change). Every message is written as received, one
gzip JSON line per message, one file per venue per UTC hour under
data/raw/capture/<venue>/.
"""

import argparse
import asyncio
import base64
import csv
import datetime as dt
import gzip
import json
import os
import pathlib
import random
import time
from dataclasses import dataclass

import requests
import websockets

KALSHI_REST = "https://api.elections.kalshi.com/trade-api/v2"
KALSHI_WS = "wss://external-api-ws.kalshi.com/trade-api/ws/v2"
KALSHI_WS_PATH = "/trade-api/ws/v2"
POLY_CLOB = "https://clob.polymarket.com"
POLY_WS = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
GAMMA = "https://gamma-api.polymarket.com"

CAPTURE_DIR = pathlib.Path("data/raw/capture")
LOG_PATH = CAPTURE_DIR / "capture_log.txt"
TRADES_STATE_PATH = CAPTURE_DIR / "trades_state.json"

BOOK_POLL_S = 60
TRADES_LIMIT = 1000
# Kalshi without a key (amendment 2). The public REST API answers batch calls
# without credentials: /markets?tickers= returns top of book with sizes for
# every ticker in one call, /markets/orderbooks?tickers=&tickers=... returns
# full depth for up to 100 tickers per call (the comma form is rejected past
# one ticker). The per-market poll is gone; the two sweeps below replace it.
# Trades are pulled per ticker only when a top-of-book sweep shows the volume
# or last price moved, plus a full sweep every TRADES_SWEEP_S as a safety net,
# because the exchange-wide trades feed runs at 100+ trades/s and our tickers
# see a handful an hour. Probed 4 Sep 2026: 120 calls in 180 s, no 429.
TOB_POLL_S = 2
DEPTH_POLL_S = 6
MARKETS_PER_CALL = 300
ORDERBOOKS_PER_CALL = 100
TRADES_DRAIN_S = 5
TRADES_SWEEP_S = 1800
# Polymarket docs ask for a text PING every 10 s; a quiet token can go minutes
# without a frame, so staleness is judged on the PONG replies, not on data.
PING_INTERVAL_S = 10
STALE_S = 40
# The market channel is documented with no cap on assets per connection; 100
# per socket keeps a single reconnect from blanking every pair at once.
POLY_TOKENS_PER_CONN = 100
# Kalshi documents 20 reads/s for an authenticated Basic tier and nothing for
# unauthenticated calls, so the default sits well below that (rate_limits page).
DEFAULT_KALSHI_RPS = 5.0
DEFAULT_POLY_RPS = 5.0
BACKOFF_MAX_S = 120
TIMEOUT_S = 30
SEED = 20260902

rng = random.Random(SEED)
OPEN_FILES: dict = {}
# Every line carries the run id and a per-venue counter so the QA step can
# check that a file is complete and in the order the process saw things.
RUN_ID = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
REC_SEQ: dict = {}
# gzip buffers a whole block; a sync flush every few seconds bounds what a hard
# kill can lose to that interval.
FLUSH_EVERY_S = 5
LAST_FLUSH: dict = {}


def utc_stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def log(msg: str) -> None:
    CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
    line = f"{utc_stamp()} {msg}"
    print(line, flush=True)
    with LOG_PATH.open("a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")


def write_line(venue: str, record: dict) -> None:
    # One gzip file per venue per UTC hour, rotated on the hour of receipt.
    recv_ns = time.time_ns()
    record["recv_ns"] = recv_ns
    record["mono_ns"] = time.monotonic_ns()
    record["venue"] = venue
    record["run"] = RUN_ID
    record["rec"] = REC_SEQ[venue] = REC_SEQ.get(venue, 0) + 1
    hour = dt.datetime.fromtimestamp(recv_ns / 1e9, dt.timezone.utc).strftime("%Y%m%d_%H")
    handle = OPEN_FILES.get(venue)
    if handle is None or handle[0] != hour:
        if handle is not None:
            handle[1].close()
        path = CAPTURE_DIR / venue / f"{hour}.jsonl.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = (hour, gzip.open(path, "at", encoding="utf-8", newline="\n"))
        OPEN_FILES[venue] = handle
    handle[1].write(json.dumps(record, separators=(",", ":")) + "\n")
    now = time.monotonic()
    if now - LAST_FLUSH.get(venue, 0.0) >= FLUSH_EVERY_S:
        handle[1].flush()
        LAST_FLUSH[venue] = now


def close_files() -> None:
    for _, f in OPEN_FILES.values():
        f.close()
    OPEN_FILES.clear()


@dataclass
class Pacer:
    min_gap_s: float
    next_at: float = 0.0
    backoff_s: float = 0.0


async def paced_get(pacer: Pacer, url: str, params, headers: dict | None = None) -> tuple:
    # Returns (sent_ns, status, body). params is a dict or a list of pairs (the
    # batch orderbooks call repeats the tickers key). A 429 doubles the wait up
    # to BACKOFF_MAX_S with a little jitter; the caller logs and moves on rather
    # than retrying, because the next sweep is seconds away anyway.
    now = time.monotonic()
    if pacer.next_at > now:
        await asyncio.sleep(pacer.next_at - now)
    pacer.next_at = time.monotonic() + pacer.min_gap_s + pacer.backoff_s
    sent_ns = time.time_ns()
    try:
        r = await asyncio.to_thread(requests.get, url, params=params, headers=headers, timeout=TIMEOUT_S)
    except requests.RequestException as exc:
        return sent_ns, 0, {"error": str(exc)}
    if r.status_code == 429:
        pacer.backoff_s = min(BACKOFF_MAX_S, max(1.0, pacer.backoff_s * 2)) * (1 + rng.random() * 0.2)
        log(f"429 from {url}; backoff now {pacer.backoff_s:.1f}s")
    elif pacer.backoff_s:
        pacer.backoff_s = max(0.0, pacer.backoff_s / 2 - 0.5)
    try:
        body = r.json()
    except ValueError:
        body = {"text": r.text[:2000]}
    return sent_ns, r.status_code, body


def read_pairs(path: pathlib.Path) -> list:
    # Amendment 2(e): the run captures every row of the frozen draft; the tier
    # review happens before analysis and only the QA step needs it. A file
    # with tiers filled is still honoured when given.
    if not path.exists():
        raise SystemExit(f"{path} not found; pass --pairs pairs_draft.csv for the frozen draft")
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    tier = [r for r in rows if r.get("tier", "").strip()]
    if not tier:
        log(f"no tier filled in {path}; capturing every row (amendment 2(e), tiers come at the review)")
        return rows
    return tier


async def store_market_objects(rows: list, kalshi_pacer: Pacer, poly_pacer: Pacer) -> None:
    # Amendment 1(i): every market object once at start, in its raw form.
    start = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    objects = {"kalshi": {}, "polymarket": {}}
    for row in rows:
        ticker = row["kalshi_ticker"]
        _, status, body = await paced_get(kalshi_pacer, f"{KALSHI_REST}/markets/{ticker}", {})
        objects["kalshi"][ticker] = {"status": status, "body": body}
        cid = row["poly_condition_id"]
        _, status, body = await paced_get(poly_pacer, f"{GAMMA}/markets", {"condition_ids": cid})
        objects["polymarket"][cid] = {"status": status, "body": body}
    path = CAPTURE_DIR / f"market_objects_{start}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="\n") as f:
        json.dump({"retrieved_utc": utc_stamp(), "objects": objects}, f)
    log(f"stored {len(rows)} market objects per venue to {path.as_posix()}")


def kalshi_ws_headers() -> dict | None:
    # RSA-PSS SHA256 over timestamp_ms + "GET" + path, base64, per the Kalshi
    # websocket-connection page. Returns None with a printed reason when the leg
    # cannot run; no key is ever created here.
    key_id = os.environ.get("KALSHI_KEY_ID")
    key_path = os.environ.get("KALSHI_PRIVATE_KEY_PATH")
    if not key_id or not key_path:
        log("Kalshi WS leg disabled: KALSHI_KEY_ID / KALSHI_PRIVATE_KEY_PATH not set")
        return None
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError:
        log("Kalshi WS leg disabled: the cryptography package is not installed")
        return None
    try:
        key = serialization.load_pem_private_key(pathlib.Path(key_path).read_bytes(), password=None)
    except (OSError, ValueError) as exc:
        log(f"Kalshi WS leg disabled: cannot load private key ({exc})")
        return None
    ts = str(int(time.time() * 1000))
    message = (ts + "GET" + KALSHI_WS_PATH).encode("utf-8")
    sig = key.sign(message, padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                                       salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode("ascii")}


async def backoff_sleep(attempt: int, what: str) -> None:
    wait = min(BACKOFF_MAX_S, 2.0 ** attempt) * (1 + rng.random() * 0.2)
    log(f"{what}: reconnecting in {wait:.1f}s")
    await asyncio.sleep(wait)


async def ping_loop(ws) -> None:
    while True:
        await asyncio.sleep(PING_INTERVAL_S)
        await ws.send("PING")


async def poly_ws_conn(tokens: list, conn_id: int, stop: asyncio.Event) -> None:
    attempt = 0
    while not stop.is_set():
        try:
            async with websockets.connect(POLY_WS, ping_interval=None, max_size=None) as ws:
                await ws.send(json.dumps({"assets_ids": tokens, "type": "market"}))
                # The token list is on the record so a disconnect on this socket
                # only ends the blocks of these tokens in the QA step.
                write_line("polymarket", {"kind": "meta", "event": "connect", "conn": conn_id,
                                          "tokens": len(tokens), "token_ids": tokens})
                log(f"polymarket ws {conn_id}: connected, {len(tokens)} tokens")
                attempt = 0
                pinger = asyncio.create_task(ping_loop(ws))
                try:
                    await poly_ws_read(ws, conn_id, stop)
                finally:
                    pinger.cancel()
        except (OSError, websockets.WebSocketException, asyncio.TimeoutError) as exc:
            write_line("polymarket", {"kind": "meta", "event": "disconnect", "conn": conn_id, "detail": str(exc)})
            log(f"polymarket ws {conn_id}: {type(exc).__name__}: {exc}")
        if not stop.is_set():
            await backoff_sleep(attempt, f"polymarket ws {conn_id}")
            attempt += 1


async def poly_ws_read(ws, conn_id: int, stop: asyncio.Event) -> None:
    # Every frame is stored verbatim; parsing happens in 02_qa_capture.py.
    last_frame = time.monotonic()
    while not stop.is_set():
        try:
            frame = await asyncio.wait_for(ws.recv(), timeout=STALE_S)
        except asyncio.TimeoutError:
            raise asyncio.TimeoutError(f"no frame for {STALE_S}s (last {time.monotonic() - last_frame:.0f}s ago)")
        last_frame = time.monotonic()
        if frame == "PONG":
            continue
        write_line("polymarket", {"kind": "ws", "conn": conn_id, "raw": frame if isinstance(frame, str) else frame.decode()})


async def poly_book_loop(tokens: list, pacer: Pacer, stop: asyncio.Event) -> None:
    # One REST /book per token per cycle; the cycle stretches past 60 s when the
    # pace would not fit the token count.
    period = max(BOOK_POLL_S, len(tokens) * pacer.min_gap_s)
    while not stop.is_set():
        cycle_start = time.monotonic()
        for token in tokens:
            if stop.is_set():
                return
            sent_ns, status, body = await paced_get(pacer, f"{POLY_CLOB}/book", {"token_id": token})
            write_line("polymarket", {"kind": "rest_book", "token": token, "sent_ns": sent_ns,
                                      "http_status": status, "body": body})
            if status != 200:
                log(f"polymarket /book {token[:12]}: status {status}")
        await asyncio.sleep(max(0.0, period - (time.monotonic() - cycle_start)))


async def kalshi_ws_loop(tickers: list, stop: asyncio.Event) -> None:
    attempt = 0
    while not stop.is_set():
        headers = kalshi_ws_headers()
        if headers is None:
            return
        try:
            async with websockets.connect(KALSHI_WS, additional_headers=headers, max_size=None) as ws:
                sub = {"id": 1, "cmd": "subscribe", "params": {"channels": ["orderbook_delta"], "market_tickers": tickers}}
                await ws.send(json.dumps(sub))
                write_line("kalshi", {"kind": "meta", "event": "connect", "tickers": len(tickers)})
                log(f"kalshi ws: connected, {len(tickers)} tickers")
                attempt = 0
                await kalshi_ws_read(ws, stop)
        except (OSError, websockets.WebSocketException, asyncio.TimeoutError) as exc:
            write_line("kalshi", {"kind": "meta", "event": "disconnect", "detail": str(exc)})
            log(f"kalshi ws: {type(exc).__name__}: {exc}")
        if not stop.is_set():
            await backoff_sleep(attempt, "kalshi ws")
            attempt += 1


async def kalshi_ws_read(ws, stop: asyncio.Event) -> None:
    # seq runs per sid across every market on the subscription. A gap means
    # lost updates for all of them, so the cleanest recovery is a fresh
    # connection, which sends new snapshots (amendment 1(b)).
    seqs: dict = {}
    while not stop.is_set():
        frame = await asyncio.wait_for(ws.recv(), timeout=STALE_S)
        text = frame if isinstance(frame, str) else frame.decode()
        write_line("kalshi", {"kind": "ws", "raw": text})
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            log("kalshi ws: unparseable frame")
            continue
        kind = msg.get("type")
        if kind == "error":
            log(f"kalshi ws error: {msg.get('msg')}")
        elif kind in ("orderbook_snapshot", "orderbook_delta") and "sid" in msg:
            sid, seq = msg["sid"], msg.get("seq")
            expected = seqs.get(sid)
            if kind == "orderbook_delta" and expected is not None and seq != expected + 1:
                log(f"kalshi ws: seq gap on sid {sid}: {expected} -> {seq}; reconnecting for snapshots")
                raise websockets.ConnectionClosedError(None, None)
            seqs[sid] = seq


async def kalshi_tob_loop(tickers: list, pacer: Pacer, stop: asyncio.Event, pending: set) -> None:
    # Top of book with sizes for every ticker, MARKETS_PER_CALL per request,
    # every TOB_POLL_S. The response is stored whole as one rest_markets line;
    # the QA step splits it per ticker. A ticker whose volume_fp or
    # last_price_dollars moved since the previous sweep goes on the trades
    # queue. Missing tickers (closed, delisted, or a short reply) are logged
    # once per sweep so the tape shows the coverage of each sweep.
    last_seen: dict = {}
    while not stop.is_set():
        cycle_start = time.monotonic()
        for i in range(0, len(tickers), MARKETS_PER_CALL):
            if stop.is_set():
                return
            chunk = tickers[i:i + MARKETS_PER_CALL]
            sent_ns, status, body = await paced_get(pacer, f"{KALSHI_REST}/markets",
                                                    {"tickers": ",".join(chunk), "limit": 1000})
            markets = body.get("markets", []) if status == 200 else []
            write_line("kalshi", {"kind": "rest_markets", "sent_ns": sent_ns, "http_status": status,
                                  "requested": len(chunk), "returned": len(markets), "body": body})
            if status != 200:
                log(f"kalshi /markets batch: status {status}")
                continue
            if len(markets) != len(chunk):
                log(f"kalshi /markets batch: {len(markets)} of {len(chunk)} tickers returned")
            for m in markets:
                key = (m.get("volume_fp"), m.get("last_price_dollars"))
                prev = last_seen.get(m.get("ticker"))
                if prev is not None and prev != key:
                    pending.add(m["ticker"])
                last_seen[m.get("ticker")] = key
        await asyncio.sleep(max(0.0, TOB_POLL_S - (time.monotonic() - cycle_start)))


async def kalshi_depth_loop(tickers: list, pacer: Pacer, stop: asyncio.Event) -> None:
    # Full depth for every ticker, ORDERBOOKS_PER_CALL per request (the
    # endpoint rejects more), every DEPTH_POLL_S. One rest_orderbooks line per
    # request; each entry of body["orderbooks"] has the ticker and the same
    # orderbook_fp shape as the single-market endpoint, so the QA step feeds
    # them to KalshiBook.apply_rest one by one.
    while not stop.is_set():
        cycle_start = time.monotonic()
        for i in range(0, len(tickers), ORDERBOOKS_PER_CALL):
            if stop.is_set():
                return
            chunk = tickers[i:i + ORDERBOOKS_PER_CALL]
            sent_ns, status, body = await paced_get(pacer, f"{KALSHI_REST}/markets/orderbooks",
                                                    [("tickers", t) for t in chunk])
            books = body.get("orderbooks", []) if status == 200 else []
            write_line("kalshi", {"kind": "rest_orderbooks", "sent_ns": sent_ns, "http_status": status,
                                  "requested": len(chunk), "returned": len(books), "body": body})
            if status != 200:
                log(f"kalshi /markets/orderbooks batch: status {status}")
            elif len(books) != len(chunk):
                log(f"kalshi /markets/orderbooks batch: {len(books)} of {len(chunk)} tickers returned")
        await asyncio.sleep(max(0.0, DEPTH_POLL_S - (time.monotonic() - cycle_start)))


def load_trades_state() -> dict:
    if TRADES_STATE_PATH.exists():
        return json.loads(TRADES_STATE_PATH.read_text(encoding="utf-8"))
    return {}


def save_trades_state(state: dict) -> None:
    TRADES_STATE_PATH.write_text(json.dumps(state), encoding="utf-8", newline="\n")


def parse_created(text: str) -> int:
    return int(dt.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())


async def kalshi_trades_once(ticker: str, pacer: Pacer, state: dict) -> None:
    # Amendment 1(e): min_ts from the last seen trade, every page read,
    # duplicates dropped on trade_id, block trades kept and flagged. min_ts is
    # set one second early because I do not know whether it is inclusive. The
    # state only moves on when every page came back 200: a failed page in the
    # middle is re-read next cycle instead of being skipped past.
    st = state.setdefault(ticker, {"last_ts": 0, "seen": {}})
    seen = dict(st["seen"])
    cursor, pages, max_ts = "", 0, st["last_ts"]
    while True:
        params = {"ticker": ticker, "limit": TRADES_LIMIT}
        if st["last_ts"]:
            params["min_ts"] = st["last_ts"] - 1
        if cursor:
            params["cursor"] = cursor
        sent_ns, status, body = await paced_get(pacer, f"{KALSHI_REST}/markets/trades", params)
        pages += 1
        trades = body.get("trades", []) if status == 200 else []
        fresh = [t for t in trades if t.get("trade_id") not in seen]
        write_line("kalshi", {"kind": "rest_trades", "market": ticker, "sent_ns": sent_ns, "http_status": status,
                              "params": params, "body": body, "new_trade_ids": [t.get("trade_id") for t in fresh]})
        if status != 200:
            log(f"kalshi trades {ticker}: status {status} on page {pages}; state not advanced")
            return
        for t in fresh:
            seen[t["trade_id"]] = parse_created(t["created_time"])
            max_ts = max(max_ts, seen[t["trade_id"]])
        cursor = body.get("cursor") or ""
        if not cursor or not trades:
            break
    # Only trades at or after the next min_ts can come back, so only their ids are kept.
    st["last_ts"] = max_ts
    st["seen"] = {i: ts for i, ts in seen.items() if ts >= max_ts - 1}


async def kalshi_trades_loop(tickers: list, pacer: Pacer, stop: asyncio.Event, pending: set) -> None:
    # A full sweep at start and every TRADES_SWEEP_S; between sweeps only the
    # tickers the top-of-book loop queued are read, every TRADES_DRAIN_S.
    state = load_trades_state()
    last_sweep = float("-inf")
    while not stop.is_set():
        cycle_start = time.monotonic()
        if cycle_start - last_sweep >= TRADES_SWEEP_S:
            batch, last_sweep = list(tickers), cycle_start
            pending.clear()
        else:
            batch = sorted(pending)
            pending.clear()
        for ticker in batch:
            if stop.is_set():
                break
            await kalshi_trades_once(ticker, pacer, state)
        if batch:
            save_trades_state(state)
        await asyncio.sleep(max(0.0, TRADES_DRAIN_S - (time.monotonic() - cycle_start)))


async def supervised(name: str, venue: str, factory, stop: asyncio.Event) -> None:
    # A leg that dies on an unexpected exception is logged and restarted after
    # a backoff, instead of staying silently dead for the rest of the run.
    attempt = 0
    while not stop.is_set():
        try:
            await factory()
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            write_line(venue, {"kind": "meta", "event": "worker_error", "worker": name, "detail": repr(exc)})
            log(f"{name}: {type(exc).__name__}: {exc}; restarting")
            await backoff_sleep(attempt, name)
            attempt += 1


async def run(args: argparse.Namespace) -> None:
    pairs_path = pathlib.Path(args.pairs or "pairs.csv")
    rows = read_pairs(pairs_path)
    tickers = sorted({r["kalshi_ticker"] for r in rows})
    tokens = sorted({r["poly_yes_token_id"] for r in rows} | {r["poly_no_token_id"] for r in rows})
    log(f"capture start: run {RUN_ID}, {pairs_path}, {len(rows)} pairs, {len(tickers)} kalshi tickers, "
        f"{len(tokens)} polymarket tokens, {args.hours} h")
    # Amendment 1(h): the QA step reads this record to find the end of the 2 h pilot.
    for venue in ("kalshi", "polymarket"):
        write_line(venue, {"kind": "meta", "event": "capture_start", "pairs_file": str(pairs_path),
                           "pairs": len(rows), "hours": args.hours})
    kalshi_pacer, poly_pacer = Pacer(1.0 / args.kalshi_rps), Pacer(1.0 / args.poly_rps)
    await store_market_objects(rows, kalshi_pacer, poly_pacer)
    stop = asyncio.Event()
    pending: set = set()   # tickers whose trades the top-of-book sweep flagged
    legs = [("polymarket books", "polymarket", lambda: poly_book_loop(tokens, poly_pacer, stop)),
            ("kalshi top of book", "kalshi", lambda: kalshi_tob_loop(tickers, kalshi_pacer, stop, pending)),
            ("kalshi depth", "kalshi", lambda: kalshi_depth_loop(tickers, kalshi_pacer, stop)),
            ("kalshi trades", "kalshi", lambda: kalshi_trades_loop(tickers, kalshi_pacer, stop, pending)),
            ("kalshi ws", "kalshi", lambda: kalshi_ws_loop(tickers, stop))]
    for i in range(0, len(tokens), POLY_TOKENS_PER_CONN):
        chunk, conn_id = tokens[i:i + POLY_TOKENS_PER_CONN], i // POLY_TOKENS_PER_CONN
        legs.append((f"polymarket ws {conn_id}", "polymarket",
                     lambda c=chunk, k=conn_id: poly_ws_conn(c, k, stop)))
    tasks = [asyncio.create_task(supervised(name, venue, factory, stop)) for name, venue, factory in legs]
    try:
        await asyncio.wait_for(stop.wait(), timeout=args.hours * 3600 if args.hours else None)
    except asyncio.TimeoutError:
        log(f"reached --hours {args.hours}, stopping")
    finally:
        stop.set()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=float, default=0, help="stop after this many hours (0 = until Ctrl+C)")
    p.add_argument("--pairs", default="", help="pairs csv (default pairs.csv; name pairs_draft.csv for a smoke test)")
    p.add_argument("--kalshi-rps", type=float, default=DEFAULT_KALSHI_RPS)
    p.add_argument("--poly-rps", type=float, default=DEFAULT_POLY_RPS)
    return p.parse_args()


def main() -> None:
    args = parse_args()
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        log("stopped by Ctrl+C")
    finally:
        close_files()
        log("capture files closed")


if __name__ == "__main__":
    main()
