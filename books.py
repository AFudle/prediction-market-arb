"""
Order book reconstruction for both venues, shared by 02_qa_capture.py and the
later replay. Kalshi books hold bids only (asks are implied, see the
orderbook_responses doc page); Polymarket books hold one token's bids and asks.
Prices and sizes are integers in fixed point so nothing is ever a float.
"""

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

# Kalshi quotes 4 decimals ("0.4200"), Polymarket ticks are 0.01 or 0.001; micro
# units cover both with room. Kalshi count_fp has 2 decimals, Polymarket sizes
# have been seen with 2 and with 6 ("219.217767" in the docs), so micro again.
PRICE_SCALE = 1_000_000
SIZE_SCALE = 1_000_000
ONE_DOLLAR = PRICE_SCALE

# Serialisation order the CLOB uses before sha1-ing a book. Found by matching the
# hash on the probe book (data/raw/probe_20260903): compact JSON of the REST
# /book object with "hash" blanked, keys in this order. The WS book frame lacks
# min_order_size and neg_risk, so those are carried over from the last REST snapshot.
POLY_HASH_KEYS = ("market", "asset_id", "timestamp", "hash", "bids", "asks",
                  "min_order_size", "tick_size", "neg_risk", "last_trade_price")


def to_units(text: str, scale: int) -> int:
    # Exact conversion; a value that does not sit on the scale is a data error,
    # not something to round away.
    try:
        d = Decimal(str(text))
    except InvalidOperation as exc:
        raise ValueError(f"not a decimal: {text!r}") from exc
    scaled = d * scale
    if scaled != scaled.to_integral_value():
        raise ValueError(f"{text!r} does not fit scale {scale}")
    return int(scaled)


def units_to_str(value: int, scale: int) -> str:
    return str(Decimal(value) / scale)


def cost_dollars(price_units: int, size_units: int) -> Decimal:
    # price * size, exact, back to dollars
    return Decimal(price_units * size_units) / (PRICE_SCALE * SIZE_SCALE)


@dataclass
class KalshiBook:
    ticker: str
    yes_bids: dict = field(default_factory=dict)
    no_bids: dict = field(default_factory=dict)
    seq: int = 0
    sid: int = 0
    verified: bool = False
    ts_ms: int = 0

    def apply_levels(self, yes_levels: list, no_levels: list) -> None:
        # Both the REST orderbook_fp and the WS orderbook_snapshot give
        # [price_dollars, count_fp] pairs, bids only, ascending by price.
        self.yes_bids = {to_units(p, PRICE_SCALE): to_units(c, SIZE_SCALE)
                         for p, c in yes_levels if to_units(c, SIZE_SCALE) > 0}
        self.no_bids = {to_units(p, PRICE_SCALE): to_units(c, SIZE_SCALE)
                        for p, c in no_levels if to_units(c, SIZE_SCALE) > 0}

    def apply_snapshot(self, msg: dict, seq: int, sid: int) -> str:
        # The optional keys are absent when a side is empty (orderbook-updates doc).
        try:
            self.apply_levels(msg.get("yes_dollars_fp", []), msg.get("no_dollars_fp", []))
        except (ValueError, TypeError) as exc:
            self.verified = False
            return f"bad_snapshot:{exc}"
        self.seq, self.sid, self.verified = seq, sid, True
        return ""

    def apply_rest(self, body: dict) -> str:
        ob = body.get("orderbook_fp") or {}
        try:
            self.apply_levels(ob.get("yes_dollars") or [], ob.get("no_dollars") or [])
        except (ValueError, TypeError) as exc:
            self.verified = False
            return f"bad_rest_book:{exc}"
        self.verified = True
        return ""

    def apply_delta(self, msg: dict, seq: int) -> str:
        # Amendment 1(b): any seq discontinuity invalidates the book until the
        # next snapshot. The seq counts per sid, so the caller passes the raw seq.
        if seq != self.seq + 1:
            reason = f"seq_gap:{self.seq}->{seq}"
            # Move seq on so one gap is reported once, not for every later delta.
            self.seq, self.verified = seq, False
            return reason
        self.seq = seq
        if not self.verified:
            return "unverified"
        try:
            price = to_units(msg["price_dollars"], PRICE_SCALE)
            delta = to_units(msg["delta_fp"], SIZE_SCALE)
        except (KeyError, ValueError, TypeError) as exc:
            self.verified = False
            return f"bad_delta:{exc}"
        side = self.yes_bids if msg.get("side") == "yes" else self.no_bids if msg.get("side") == "no" else None
        if side is None:
            self.verified = False
            return "bad_side"
        new_size = side.get(price, 0) + delta
        if new_size < 0:
            self.verified = False
            return f"negative_level:{msg['price_dollars']}"
        if new_size == 0:
            side.pop(price, None)
        else:
            side[price] = new_size
        if "ts_ms" in msg:
            self.ts_ms = int(msg["ts_ms"])
        return ""


@dataclass
class PolyBook:
    token: str
    bids: dict = field(default_factory=dict)
    asks: dict = field(default_factory=dict)
    tick: int = 10_000
    verified: bool = False
    ts_ms: int = 0
    market: str = ""
    hash: str = ""
    last_trade_price: str = ""
    min_order_size: str = ""
    neg_risk: object = None

    def apply_book(self, payload: dict) -> str:
        # Both the WS "book" event and the REST /book snapshot carry the whole
        # book; bids ascend and asks descend, best level last in each (probe).
        try:
            bids = {to_units(lv["price"], PRICE_SCALE): to_units(lv["size"], SIZE_SCALE)
                    for lv in payload.get("bids", [])}
            asks = {to_units(lv["price"], PRICE_SCALE): to_units(lv["size"], SIZE_SCALE)
                    for lv in payload.get("asks", [])}
        except (KeyError, ValueError, TypeError) as exc:
            self.verified = False
            return f"bad_book:{exc}"
        self.bids = {p: s for p, s in bids.items() if s > 0}
        self.asks = {p: s for p, s in asks.items() if s > 0}
        if payload.get("tick_size"):
            self.tick = to_units(payload["tick_size"], PRICE_SCALE)
        self.market = payload.get("market", self.market)
        self.hash = payload.get("hash") or ""
        self.ts_ms = int(payload.get("timestamp") or self.ts_ms or 0)
        # Static fields are only on the REST shape; keep whatever we have.
        for key in ("last_trade_price", "min_order_size"):
            if payload.get(key) is not None:
                setattr(self, key, str(payload[key]))
        if payload.get("neg_risk") is not None:
            self.neg_risk = payload["neg_risk"]
        self.verified = True
        return ""

    def apply_price_change(self, change: dict, ts_ms: int) -> str:
        # A price_change sets a level to an absolute size (0 removes it). QA per
        # amendment 1(c): schema, asset id, non-negative size, tick conformity,
        # then the best_bid/best_ask the venue attaches must agree with ours.
        if change.get("asset_id") != self.token:
            return "wrong_asset"
        try:
            price = to_units(change["price"], PRICE_SCALE)
            size = to_units(change["size"], SIZE_SCALE)
        except (KeyError, ValueError, TypeError) as exc:
            self.verified = False
            return f"bad_change:{exc}"
        if size < 0 or price <= 0 or price >= ONE_DOLLAR or price % self.tick != 0:
            self.verified = False
            return "bad_level"
        side = {"BUY": self.bids, "SELL": self.asks}.get(change.get("side"))
        if side is None:
            self.verified = False
            return "bad_side"
        if size == 0:
            side.pop(price, None)
        else:
            side[price] = size
        self.ts_ms = ts_ms or self.ts_ms
        self.hash = change.get("hash") or self.hash
        return self.check_top(change)

    def check_top(self, change: dict) -> str:
        if not self.verified:
            return "unverified"
        for key, ours in (("best_bid", best_bid_units(self)), ("best_ask", best_ask_units(self))):
            if change.get(key) in (None, ""):
                continue
            try:
                theirs = to_units(change[key], PRICE_SCALE)
            except ValueError:
                continue
            # The venue sends "0" for an empty side in my reading; treat 0 and None alike.
            if (ours or 0) != theirs:
                self.verified = False
                return f"top_mismatch:{key}"
        return ""

    def compute_hash(self) -> str:
        # Returns "" when a needed static field is missing (no REST snapshot yet).
        if self.min_order_size == "" or self.neg_risk is None or self.last_trade_price == "":
            return ""
        obj = {
            "market": self.market, "asset_id": self.token, "timestamp": str(self.ts_ms),
            "hash": "",
            "bids": [{"price": units_to_str(p, PRICE_SCALE), "size": units_to_str(s, SIZE_SCALE)}
                     for p, s in sorted(self.bids.items())],
            "asks": [{"price": units_to_str(p, PRICE_SCALE), "size": units_to_str(s, SIZE_SCALE)}
                     for p, s in sorted(self.asks.items(), reverse=True)],
            "min_order_size": self.min_order_size, "tick_size": units_to_str(self.tick, PRICE_SCALE),
            "neg_risk": self.neg_risk, "last_trade_price": self.last_trade_price,
        }
        text = json.dumps({k: obj[k] for k in POLY_HASH_KEYS}, separators=(",", ":"))
        return hashlib.sha1(text.encode("utf-8")).hexdigest()


def merge_snapshot(book: PolyBook, snapshot: dict, buffered: list) -> str:
    # Amendment 1(c): stream events that arrived while the REST request was in
    # flight are buffered; after the cutover only those newer than the snapshot
    # are re-applied. `buffered` is a list of (change_dict, ts_ms). A change
    # stamped in the same millisecond as the snapshot could be on either side
    # of it, so the ordering is not recoverable and the book stays invalid
    # until the next clean book event, as 1(c) says.
    reason = book.apply_book(snapshot)
    if reason:
        return reason
    if any(ts_ms == book.ts_ms for _, ts_ms in buffered):
        book.verified = False
        return "ambiguous_cutover"
    for change, ts_ms in buffered:
        if ts_ms < book.ts_ms:
            continue
        reason = book.apply_price_change(change, ts_ms)
        if reason:
            return f"replay_after_cutover:{reason}"
    return ""


def best_bid_units(book: PolyBook) -> int | None:
    return max(book.bids) if book.bids else None


def best_ask_units(book: PolyBook) -> int | None:
    return min(book.asks) if book.asks else None


def best_yes_bid(book) -> int | None:
    if isinstance(book, KalshiBook):
        return max(book.yes_bids) if book.yes_bids else None
    return best_bid_units(book)


def best_no_bid(book) -> int | None:
    # On a single Polymarket token book the NO bid is the complement of the ask.
    if isinstance(book, KalshiBook):
        return max(book.no_bids) if book.no_bids else None
    ask = best_ask_units(book)
    return None if ask is None else ONE_DOLLAR - ask


def best_yes_ask(book) -> int | None:
    # Kalshi: 1 minus the best NO bid (orderbook_responses doc).
    if isinstance(book, KalshiBook):
        bid = best_no_bid(book)
        return None if bid is None else ONE_DOLLAR - bid
    return best_ask_units(book)


def best_no_ask(book) -> int | None:
    if isinstance(book, KalshiBook):
        bid = best_yes_bid(book)
        return None if bid is None else ONE_DOLLAR - bid
    bid = best_bid_units(book)
    return None if bid is None else ONE_DOLLAR - bid


def size_at(book, side: str, kind: str) -> int:
    # Displayed size at the best level; kind is "bid" or "ask".
    levels = ask_levels(book, side) if kind == "ask" else bid_levels(book, side)
    return levels[0][1] if levels else 0


def ask_levels(book, side: str) -> list:
    # Asks for `side`, best (lowest) first. Kalshi asks are implied from the
    # other side's bids, same size at 1 - price; a Polymarket YES-token book has
    # real asks and its NO asks are implied from its bids.
    if isinstance(book, KalshiBook):
        bids = book.no_bids if side == "yes" else book.yes_bids
        return sorted(((ONE_DOLLAR - p, s) for p, s in bids.items()))
    if side == "yes":
        return sorted(book.asks.items())
    return sorted(((ONE_DOLLAR - p, s) for p, s in book.bids.items()))


def bid_levels(book, side: str) -> list:
    # Bids for `side`, best (highest) first.
    if isinstance(book, KalshiBook):
        bids = book.yes_bids if side == "yes" else book.no_bids
        return sorted(bids.items(), reverse=True)
    if side == "yes":
        return sorted(book.bids.items(), reverse=True)
    return sorted(((ONE_DOLLAR - p, s) for p, s in book.asks.items()), reverse=True)


def walk_asks(book, side: str, limit_price: int, qty: int, fraction: int = 1) -> tuple:
    # Displayed-depth walk (amendment 1(m)): buy up to qty contracts of `side`
    # at or below limit_price, taking size / fraction at each level (fraction 2
    # is fill assumption (b)). Returns (filled_units, cost_dollars).
    filled, cost = 0, Decimal(0)
    for price, size in ask_levels(book, side):
        if price > limit_price or filled >= qty:
            break
        take = min(size // fraction, qty - filled)
        filled += take
        cost += cost_dollars(price, take)
    return filled, cost


def walk_bids(book, side: str, limit_price: int, qty: int, fraction: int = 1) -> tuple:
    # Sell up to qty contracts of `side` into bids at or above limit_price.
    # Returns (filled_units, proceeds_dollars).
    filled, proceeds = 0, Decimal(0)
    for price, size in bid_levels(book, side):
        if price < limit_price or filled >= qty:
            break
        take = min(size // fraction, qty - filled)
        filled += take
        proceeds += cost_dollars(price, take)
    return filled, proceeds


def is_crossed(book) -> bool:
    # Amendment 1(g): best YES bid + best NO bid <= $1.00 on Kalshi. On a
    # Polymarket token book the same thing is bid < ask.
    yes_bid, no_bid = best_yes_bid(book), best_no_bid(book)
    if yes_bid is None or no_bid is None:
        return False
    return yes_bid + no_bid > ONE_DOLLAR
