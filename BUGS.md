# Bugs

## 2026-09-03: probe script assumed the first listed Kalshi market was tradable

`probe_books.py` (scratch, not in the repo) took `markets[0]` from the Kalshi
listing to probe the orderbook endpoint and crashed with IndexError. All 1000
markets on the first page were multivariate combos (`mve_collection_ticker`
set, `mve_selected_legs` listing the real markets). Fixed by probing the first
leg's `market_ticker` instead; `00_pairs_draft.py` drops combos entirely.

## 2026-09-03: wrong hand-computed expected fee in tests.py

I wrote 0.015547 as the expected micro-rounded fee for 1 contract at $0.333.
0.07 x 0.333 x 0.667 = 0.01554777, so the ceiling is 0.015548. The test value
was wrong, the code was right; fixed the test.

## 2026-09-03: WebSocket smoke test never sent a PING

The 20 s Polymarket smoke test only checked the ping timer after a frame
arrived, and the token was quiet, so no PING went out and no PONG was seen.
`01_capture.py` runs the ping on its own task so it does not depend on
incoming traffic. The PONG path is therefore untested against the live server.

## 2026-09-03: decision-grid bookkeeping in 02_qa_capture.py kept only 5 s of Kalshi deltas

The first version kept delta timestamps for `5 * NS_PER_HOUR // 3600`, five
seconds, when deciding whether the book moved while a REST request was in
flight. A slow REST call would then compare against a stale book and report a
false mismatch. Changed to 120 s.

## 2026-09-03: fixes after the independent review of the capture and QA code

Ten defects, none of which had touched data because the 24 h capture has not
run. Each is fixed in the same commit as this entry.

1. The QA liquidity rule was read from the wrong clause. `02_qa_capture.py`
   required $50 at the best YES ask and the best NO ask at the grid point,
   with no holding period. Amendment 1(j) says a YES bid and a YES ask worth
   $50 at the best level on both venues through the 60 s before t. The tracker
   now records when the current run of verified, liquid states began and a
   grid point counts only if that run is at least 60 s old; eligibility is
   then joined across venues per pair and the report gives the kill 1 counts
   (pairs eligible at any decision time, most pairs eligible at one time).
2. A disconnect meta line ended the blocks of every market, not only the
   markets on the socket that dropped. The capture now writes the token list
   on each Polymarket connect line and the QA step scopes the disconnect to it.
3. `kalshi_trades_once` advanced its high-water mark even when a page came
   back non-200, so the missing trades would never have been fetched. The
   state now moves only after the whole window paginated cleanly.
4. A worker that raised anything but a connection error ended its leg for
   good with nothing in the log. Every leg now runs under `supervised()`, which
   writes a `worker_error` meta line and restarts it after the backoff.
5. Gzip files were only flushed on rotation, so a hard kill could lose up to
   an hour, and the QA step crashed on a file without its trailer although the
   runbook said trailing lines were skipped. Files flush every 5 s and the QA
   reader reports a truncated file and keeps what it read.
6. `books.merge_snapshot` dropped buffered events whose millisecond equals the
   snapshot's, treating them as already in the snapshot. Amendment 1(c) calls
   that ordering ambiguous, so the merge now returns `ambiguous_cutover` and
   leaves the book unverified until the next clean book event.
7. The decision grid had no pilot exclusion (1(h)). The capture writes a
   `capture_start` meta line and the QA step skips two hours from it.
8. The Kalshi historical cutoff has two fields, `trades_created_ts` for
   trades and `market_settled_ts` for markets and candlesticks; the retro
   pull used one for both and never split a window that straddles the
   cutoff. Fixed in `03_retro_pull.py`.
9. `01_capture.py` and `02_qa_capture.py` fell back to `pairs_draft.csv`
   when `pairs.csv` was missing, so the real run could have captured the
   unreviewed draft. Both now stop and say so; `--pairs pairs_draft.csv` is
   the smoke test.
10. Every record now carries the run id and a per-venue sequence number so a
    restart or an out-of-order write shows in the tape rather than in a guess.

## 2026-09-03: the first pairs draft run ate 12 GB and was killed

`00_pairs_draft.py` held every listed market object in memory. Kalshi lists
more than 150k open multivariate combos before anything else and 117k single
markets after them, at around 4.5 kB each, so the process passed 12 GB after
18 minutes and was killed. The Polymarket loop would then have stopped with
"gave up" at offset 2,100, because Gamma returns 422 past about 2,000. Fixed:
`mve_filter=exclude` on the Kalshi request, `/markets/keyset` with
`after_cursor` on Gamma, raw pages streamed to `*.jsonl.gz` as they arrive,
and only the matching fields kept in memory.
