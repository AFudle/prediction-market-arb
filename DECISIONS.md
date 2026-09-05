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
changed now; the list is frozen and both are options for a second pass for a future pass (prereg change-log, same date).

## 2026-09-04: Kalshi without a key, batch REST polling

No Kalshi account is possible for me (not a US resident), so no key and no
WebSocket. Probing the public API on 4 September: the batch endpoints answer
without credentials, top of book for all 300 legs in one call and full depth
for 100 per call, and 120 calls in 180 s drew no 429. The capture now polls
top of book every 2 s and depth every 6 s instead of one market a minute
(prereg amendment 2). Trades are pulled per ticker only when a sweep shows
the volume or last price moved, plus a full sweep every 30 minutes: the
exchange-wide trades feed runs at over 100 trades a second, of which our
tickers get about three in five minutes, so polling it whole is pointless
and polling every ticker every minute is 5 calls a second for nothing. The
2 s and 6 s numbers are the slowest cadence that keeps the whole run near
one call a second; I have no idea where the unauthenticated limit sits, and
a run that finds it should back off, not speed up.

Kill criterion 3, the terms. Kalshi's Data Terms of Use restrict displayed
data to personal, non-commercial use and ask for written consent before it
goes into a software program or an archived dataset (the extract is in
`data/raw/docs/`). I decided on 4 September that this personal, unpaid
research capture goes ahead. That is my call, recorded here, not an argument
that the clause does not apply.

The capture runs on the full draft of 300 pairs. The tier review has not
happened; it happens before I look at any price series, on the pair texts
alone, and the tapes of the pairs it drops are never used (amendment 2(e)).

## 2026-09-05: the tier review goes to two blind model reviewers, not to me

The prereg had me reviewing the 300 draft pairs by hand before any price is
seen. I am not going to do that in the time I have, and the rule never needed
a human; it needs a reviewer who has not seen prices. Two separate models,
GPT-5.6 and Gemini 3.1 Pro, each get the pair texts alone, in batches, and
assign tiers under the frozen rubric with the payoff table amendment 1(i)
asks for. Two raters with a conservative merge is a stronger design than one
person: a pair is Tier 1 only if both say so, and their agreement rate goes in
the results, which one reviewer could never provide. The reviewer outputs are
kept verbatim under `data/review/` and the write-up states plainly who
assigned the tiers. Amendment 3 records this before the review runs.

## 2026-09-05: zero Tier 1 pairs; the draft omitted Kalshi's secondary rules

The blind review came back with no Tier 1 pair out of 300, from both reviewers,
so kill criterion 1 fires as a feasibility failure and that is the confirmatory
result. Before accepting the reading "identical-resolution pairs do not exist",
I checked what the reviewers had been given: the draft step only stored Kalshi's
one-line primary rules and never the secondary rules text that 206 of the 300
markets carry. Judging a one-line summary against a full Polymarket rulebook
will find "Kalshi does not say" almost every time. Codex's red-team of the
conclusion made the same objection unprompted. I ran the review again with the
secondary rules added, as an exploratory check only, and logged it as amendment
4. Zero Tier 1 again from both reviewers with the full rules, 295 of 300 tiers agreeing, so the zero was not the draft's fault. The confirmatory verdict does not move either way; what
the re-review settles is whether the zero was my draft's fault or the markets'.

## 2026-09-05: the exploratory gap tables report a counterfactual, not P&L

With the confirmatory endpoint dead, the question was what to compute on the 291
Tier 2 and Tier 3 pairs so that the project ends with a result rather than a
capture. I drafted the analysis (10 s decision grid from 1(l), displayed after-fee
edge from the 2 s Kalshi sweeps and the Polymarket stream, cluster bootstrap,
presence at adjacent polls) and sent the plan to Codex as an isolated critic before
building. Three of its objections survive and change the design: the quantity is not
P&L for pairs that settle differently, so it is named a common-outcome counterfactual
gap and never P&L; the Polymarket NO leg is priced from the captured NO-token book
instead of being inferred from the YES bid, since the NO book was recorded anyway;
and nothing is summed over decision times, because a standing quote would be counted
at every grid point. Two objections I did not take: dropping the 10 s grid for
sweep-time evaluation (1(l) fixes the grid and the sweep-time series is reported
alongside as the adjacency table), and suppressing the bootstrap when clusters are
few (1(p) already says to print the count and label it; suppression would be a
selective omission). Amendment 5 records the resulting rules before any number
existed. The build is split: I wrote the tape replay and the teardown, Codex wrote
the gap tables from a written spec with its own tests, and I integrate and run both.

## 2026-09-05: post-hoc additions after the gap tables, all descriptive

1. `07_depth_vs_sweep.py`. The change-row agreement in `gaps_report.md` (64.8 %)
   over-weights flickering tickers; a comparison sampled at the decision grid gives
   99.7 %. Both figures are reported in `results.md` 6.1. Neither changes any table:
   the Kalshi state in every gap number is the sweep, as amendment 5(b) fixes.
2. Codex's tests for `05_gaps.py` are `test_gaps.py`. Their real-format fixture (the
   04 outputs of the 3 September smoke tape) is derived Kalshi data and sits under
   `data/raw/capture_fixture05/`, which `.gitignore` already excludes with the tapes;
   the test prints SKIP when the fixture is absent, so a replicator without the
   tapes still gets a green run from the other six tests and the public self-test.
3. `.gitignore` now also excludes the large derived series under `outputs/analysis/`
   (top-of-book series, blocks, eligible grid, grid points): they are rebuilt by 04
   and 05 from the tapes and carry Kalshi quotes row by row. The small result files
   (`gaps_report.md`, `per_pair.csv`, `runs.csv`, `bootstrap.json`, `signals.csv.gz`,
   `teardown_signals.json`, `teardown.md`, `depth_vs_sweep.md`, `meta.json`) stay.
4. `results.md` was red-teamed out of family before delivery (Gemini 3.1 Pro; Codex
   was over its usage limit until the evening). What survived is in the text; the
   disagreements that did not resolve are listed at the end of `results.md`.
