# Decisions

## 2026-09-03: fixed-point integers for prices and sizes

I store every price and size as an integer number of millionths in `books.py`
rather than floats or Decimals. Kalshi quotes four decimals in `price_dollars`
and two in `count_fp`; Polymarket sizes in the docs have up to six. Micro units
hold all of those exactly, dictionary keys compare exactly, and the crossed
book check (best YES bid + best NO bid <= 1.00) becomes integer arithmetic.
Any value that does not sit on the scale raises rather than being rounded,
because a price like "0.4000001" would mean I misread the format, not that the
venue changed tick size. Dollar costs go back through Decimal so fee arithmetic
never touches a float.

## 2026-09-03: the Polymarket hash is a secondary check, top-of-book is primary

I reproduced the book hash on the probe data (sha1 over compact JSON of the
REST object with the hash blanked, in the key order recorded in
`books.POLY_HASH_KEYS`). But the hash covers `last_trade_price`,
`min_order_size` and `neg_risk`, and the WebSocket book frame does not carry
the last two, so until a REST snapshot has been merged the hash cannot be
computed, and a trade that changes `last_trade_price` between two price
changes could make a correct book fail the compare. So `02_qa_capture.py`
treats the `best_bid`/`best_ask` the venue attaches to every `price_change` as
the mandatory check, and only counts a hash mismatch after the recipe has
matched at least once on that stream. The REST snapshot compare every 60 s is
the arbiter that decides whether a block is excluded back to the last verified
state, as amendment 1(d) asks.

## 2026-09-03: Kalshi seq continuity is checked per subscription, not per market

The orderbook_delta channel numbers messages per `sid`, which covers every
market on the subscription. A gap therefore means some unknown market lost an
update, so the QA step ends the block on every market on that sid, not only
the one the next message names. The capture script forces a reconnect on a gap
because a fresh connection sends new snapshots for everything; I considered
`update_subscription` with `get_snapshot` but a reconnect is one code path and
the docs list it as equivalent. Because `books.KalshiBook` counts its own seq
per book (that is what the unit tests exercise), the QA script feeds each book
its own next number after doing the sid-level check itself.

## 2026-09-03: unauthenticated Kalshi REST pace of 5 requests per second

The rate limits page only gives numbers for authenticated tiers (Basic: 200
read tokens per second at 10 per request, so 20 reads/s). Nothing is documented
for calls without a key and there is no Retry-After on a 429. I set the default
to 5/s and let the poll cycle stretch beyond 60 s when the market count needs
it, rather than bursting. With 300 draft pairs that means Kalshi orderbook
snapshots every two minutes, which is still fine for a 60 s comparison
cadence on the pairs that matter once tiers are assigned.

## 2026-09-03: greedy one-to-one matching for the draft pairs

Ranking every Kalshi market against every Polymarket question by similarity
and taking the top 300 would fill the file with one popular event family (many
strikes of the same "will X reach Y" question). Greedy one-to-one matching in
descending similarity gives each market one partner, so the draft covers more
events; the reviewer can add second candidates by hand. Similarity is half
Jaccard on informative tokens, half difflib ratio on the normalised strings,
with blocking on at least two shared tokens to keep the run under a minute.

## 2026-09-03: raw tapes stay off git

`data/raw/capture/`, `data/raw/retro/` and the full listings are ignored by git.
The Kalshi data terms say the data is for personal use and not for
redistribution, and the tapes will be gigabytes anyway. Probe files (one page
each) are committed so the response shapes are on record with the code.

## 2026-09-03: eligible liquidity means $50 displayed at the best ask on both sides

Amendment 1(l) talks about eligible liquidity without a number I could point
to in code, so the QA summary uses this reading: at a decision-grid point the
market is eligible when the displayed size at the best YES ask and at the best
NO ask are each worth at least $50 at that price. The constant sits at the top
of `02_qa_capture.py` and the share is reported per pair so the threshold can
be changed before the pilot without touching the tapes.

## 2026-09-03: pair eligibility follows amendment 1(j), superseding the entry above

The "$50 at the best ask on both sides" reading above was mine, not the
prereg's. Amendment 1(j) fixes the rule: in the 60 s before a decision time
both venues showed a YES bid and a YES ask worth at least $50 at the best
level. `02_qa_capture.py` now implements that and reports the kill 1 numbers
from it. I read "in the 60 s before t" as held throughout those 60 s, which is
the stricter of the two readings; if the intended reading is "at some point in
the 60 s", the constant `LIQ_WINDOW_NS` and one comparison change, the tapes
do not. Flagged as an open question.

## 2026-09-03: a leg restarts on an unexpected error rather than ending

The capture is unattended for 24 h. A bug in one leg (a KeyError on an
unexpected frame, say) used to end that leg silently and leave the other legs
running, which would look like a healthy run with a hole in one venue. Now the
leg is restarted after the backoff and the error is on the tape as a
`worker_error` meta line, so the QA step can see the gap and the log says why.

## 2026-09-03: one capture directory per run

The QA step takes the pilot start from the first `capture_start` line on the
tape, so a smoke test must not share `data/raw/capture/` with the real run.
The runbook says to move the smoke tapes aside before the scheduled run; I
preferred that to a per-run subdirectory because the trades state file and the
market objects file are also per directory and a restart of the real run must
find them.

## 2026-09-03: the draft matching, after the run

Two corrections to the greedy-matching entry above. The run was not under a
minute: listing took 22 minutes for both venues and the matching about 15
minutes over 117,443 by 93,212 markets, because the blocking on two shared
tokens still admits large blocks for common words like "win" and "2026". And
an independent review pointed out that greedy matching in score order does not
maximise total match quality: an early edge can take a market that two better
pairs needed. A maximum-weight bipartite matching would fix that. Neither is
changed now; the list is frozen and both are options for a second pass if
Anas wants one (prereg change-log, same date).
