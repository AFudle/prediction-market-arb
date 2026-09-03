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
