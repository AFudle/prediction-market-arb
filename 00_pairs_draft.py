"""
Lists open markets on Kalshi and Polymarket, stores the raw listings, and
proposes candidate pairs by title similarity. Writes data/raw/kalshi_markets_<date>.json.gz,
data/raw/polymarket_markets_<date>.json.gz, a RETRIEVAL_LOG.md line each and
pairs_draft.csv (no prices). Nothing else is fetched.
"""

import csv
import datetime as dt
import difflib
import gzip
import json
import pathlib
import re
import sys
import time
from collections import Counter, defaultdict

import requests

KALSHI_BASE = "https://api.elections.kalshi.com/trade-api/v2"
GAMMA_BASE = "https://gamma-api.polymarket.com"
KALSHI_PAGE = 1000
# Gamma returned 100 rows for limit=500 in the probe, so 100 is the real page size.
GAMMA_PAGE = 100
PAGE_PAUSE_S = 0.3
MAX_TRIES = 5
BACKOFF_BASE_S = 2.0
TIMEOUT_S = 60
TOP_N = 300
# Candidate blocking: a Polymarket question and a Kalshi title must share at
# least this many informative tokens before the expensive ratio is computed.
MIN_SHARED_TOKENS = 2
MAX_BLOCK_CANDIDATES = 25
STOPWORDS = {"will", "the", "a", "an", "of", "in", "on", "at", "to", "be", "by", "for", "and",
             "or", "is", "this", "that", "it", "with", "from", "as", "do", "does", "than", "vs"}
SEED = 20260902

RAW_DIR = pathlib.Path("data/raw")
LOG_PATH = RAW_DIR / "RETRIEVAL_LOG.md"
OUT_CSV = pathlib.Path("pairs_draft.csv")
COLUMNS = ["pair_id", "kalshi_ticker", "kalshi_title", "kalshi_close_time", "kalshi_rules_primary",
           "poly_condition_id", "poly_yes_token_id", "poly_no_token_id", "poly_question",
           "poly_end_date", "poly_description", "poly_fee_rate", "similarity", "tier", "notes"]


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def log_retrieval(line: str) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    new = not LOG_PATH.exists()
    with LOG_PATH.open("a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("# Retrieval log\n\n")
        f.write(f"- {line}\n")


def get_with_backoff(url: str, params: dict) -> requests.Response:
    # Kalshi says 429s carry no Retry-After (rate_limits page); Polymarket gives
    # no numbers at all. Exponential backoff, five tries, then stop cleanly.
    for attempt in range(MAX_TRIES):
        try:
            r = requests.get(url, params=params, timeout=TIMEOUT_S)
        except requests.RequestException as exc:
            print(f"  request failed ({exc}); retrying")
            r = None
        if r is not None and r.status_code == 200:
            return r
        status = r.status_code if r is not None else "no response"
        wait = BACKOFF_BASE_S * 2 ** attempt
        print(f"  {url} -> {status}, waiting {wait:.0f}s (try {attempt + 1}/{MAX_TRIES})")
        time.sleep(wait)
    sys.exit(f"gave up on {url} after {MAX_TRIES} tries; the venue is refusing or rate-limiting, run again later")


def list_kalshi() -> list:
    pages, cursor, params = [], "", {"status": "open", "limit": KALSHI_PAGE}
    while True:
        if cursor:
            params["cursor"] = cursor
        body = get_with_backoff(f"{KALSHI_BASE}/markets", params).json()
        pages.append(body)
        n = len(body.get("markets", []))
        cursor = body.get("cursor") or ""
        print(f"  kalshi page {len(pages)}: {n} markets, more={bool(cursor)}")
        if not cursor or n == 0:
            break
        time.sleep(PAGE_PAUSE_S)
    return pages


def list_polymarket() -> list:
    pages, offset = [], 0
    while True:
        params = {"active": "true", "closed": "false", "limit": GAMMA_PAGE, "offset": offset}
        body = get_with_backoff(f"{GAMMA_BASE}/markets", params).json()
        if not isinstance(body, list) or not body:
            break
        pages.append(body)
        offset += len(body)
        if len(pages) % 20 == 0:
            print(f"  polymarket: {offset} markets so far")
        time.sleep(PAGE_PAUSE_S)
    return pages


def save_listing(venue: str, pages: list, endpoint: str, params: dict, day: str) -> pathlib.Path:
    path = RAW_DIR / f"{venue}_markets_{day}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="\n") as f:
        json.dump({"retrieved_utc": utc_now(), "endpoint": endpoint, "params": params, "pages": pages}, f)
    log_retrieval(f"{utc_now()} GET {endpoint} params={params} paginated, {len(pages)} pages -> {path.as_posix()}")
    return path


def kalshi_rows(pages: list) -> list:
    # Multivariate combos (mve_collection_ticker set) are parlays over other
    # markets, not events Polymarket lists; the whole first probe page was them.
    rows = []
    for page in pages:
        for m in page.get("markets", []):
            if m.get("mve_collection_ticker") or m.get("market_type") != "binary":
                continue
            rows.append(m)
    return rows


def poly_rows(pages: list) -> list:
    rows = []
    for page in pages:
        for m in page:
            try:
                outcomes = json.loads(m.get("outcomes") or "[]")
                tokens = json.loads(m.get("clobTokenIds") or "[]")
            except json.JSONDecodeError:
                continue
            # Only Yes/No markets map onto Kalshi's yes/no without a manual outcome map.
            if outcomes != ["Yes", "No"] or len(tokens) != 2 or not m.get("enableOrderBook"):
                continue
            m["_yes_token"], m["_no_token"] = tokens
            rows.append(m)
    return rows


def normalise(text: str) -> str:
    text = (text or "").lower().replace(",", "")
    text = re.sub(r"[^a-z0-9.$%+\- ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokens_of(text: str) -> set:
    return {t.strip(".$") for t in normalise(text).split() if t not in STOPWORDS and len(t) > 1}


def kalshi_text(m: dict) -> str:
    # The title is often the event ("Will X win?") and the strike sits in the
    # yes_sub_title, so both go in.
    return f"{m.get('title', '')} {m.get('yes_sub_title', '')}"


def poly_text(m: dict) -> str:
    return f"{m.get('question', '')} {m.get('groupItemTitle', '')}"


def similarity(a: str, b: str, ta: set, tb: set) -> float:
    jaccard = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    ratio = difflib.SequenceMatcher(None, normalise(a), normalise(b)).ratio()
    return round(0.5 * jaccard + 0.5 * ratio, 4)


def propose_pairs(kalshi: list, poly: list) -> list:
    k_tokens = [tokens_of(kalshi_text(m)) for m in kalshi]
    index = defaultdict(set)
    for i, toks in enumerate(k_tokens):
        for t in toks:
            index[t].add(i)
    scored = []
    for j, pm in enumerate(poly):
        p_toks = tokens_of(poly_text(pm))
        shared = Counter()
        for t in p_toks:
            for i in index.get(t, ()):
                shared[i] += 1
        block = [i for i, c in shared.most_common(MAX_BLOCK_CANDIDATES) if c >= MIN_SHARED_TOKENS]
        for i in block:
            s = similarity(kalshi_text(kalshi[i]), poly_text(pm), k_tokens[i], p_toks)
            scored.append((s, i, j))
    return greedy_one_to_one(scored)


def greedy_one_to_one(scored: list) -> list:
    # Each market appears once so one event family with many strikes cannot
    # fill the whole list; the reviewer can still add pairs by hand.
    scored.sort(key=lambda x: (-x[0], x[1], x[2]))
    used_k, used_p, chosen = set(), set(), []
    for s, i, j in scored:
        if i in used_k or j in used_p:
            continue
        used_k.add(i)
        used_p.add(j)
        chosen.append((s, i, j))
        if len(chosen) >= TOP_N:
            break
    return chosen


def fee_rate_text(m: dict) -> str:
    if m.get("feesEnabled") is False:
        return "0"
    rate = (m.get("feeSchedule") or {}).get("rate")
    return "" if rate is None else str(rate)


def write_csv(chosen: list, kalshi: list, poly: list) -> None:
    with OUT_CSV.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        for n, (s, i, j) in enumerate(chosen, start=1):
            k, p = kalshi[i], poly[j]
            w.writerow([f"P{n:03d}", k.get("ticker"), k.get("title"), k.get("close_time"),
                        k.get("rules_primary"), p.get("conditionId"), p["_yes_token"], p["_no_token"],
                        p.get("question"), p.get("endDate"), p.get("description"), fee_rate_text(p),
                        f"{s:.4f}", "", ""])


def main() -> None:
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d")
    print("listing Kalshi open markets")
    k_pages = list_kalshi()
    save_listing("kalshi", k_pages, f"{KALSHI_BASE}/markets", {"status": "open", "limit": KALSHI_PAGE}, day)
    print("listing Polymarket active markets")
    p_pages = list_polymarket()
    save_listing("polymarket", p_pages, f"{GAMMA_BASE}/markets",
                 {"active": "true", "closed": "false", "limit": GAMMA_PAGE, "offset": "0.."}, day)
    kalshi, poly = kalshi_rows(k_pages), poly_rows(p_pages)
    n_k_all = sum(len(pg.get("markets", [])) for pg in k_pages)
    n_p_all = sum(len(pg) for pg in p_pages)
    print(f"kalshi: {n_k_all} listed, {len(kalshi)} single binary markets after dropping multivariate combos")
    print(f"polymarket: {n_p_all} listed, {len(poly)} Yes/No order-book markets")
    chosen = propose_pairs(kalshi, poly)
    write_csv(chosen, kalshi, poly)
    print(f"wrote {OUT_CSV} with {len(chosen)} candidate pairs (cap {TOP_N}); "
          f"similarity range {chosen[-1][0] if chosen else 0:.3f} to {chosen[0][0] if chosen else 0:.3f}")
    print("next: review tiers by hand into pairs.csv, no prices were written")


if __name__ == "__main__":
    main()
