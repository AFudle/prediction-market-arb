# Surprises

## 2026-09-03: Kalshi `status=open` comes back as `status: "active"`

The listing filter is `open` but every market object says `active`. The docs
describe both words; the code filters on the object field and accepts either.

## 2026-09-03: the first 1000 Kalshi markets were all multivariate combos

`GET /markets?status=open&limit=1000` led with parlay-style combos that carry
`mve_collection_ticker` and `mve_selected_legs`. None of these have a
Polymarket equivalent, and their titles look like ordinary questions, so a
title matcher that does not drop them would propose nonsense pairs.

## 2026-09-03: no fee fields on Kalshi market objects

I expected a fee rate or schedule id per market. There is none; the fee comes
from the published schedule and the 2022 filing formula. Polymarket by
contrast puts `feesEnabled` and `feeSchedule.rate` on each Gamma market.

## 2026-09-03: Gamma ignores `limit` above 100

`limit=500` returned 100 rows. Pagination in `00_pairs_draft.py` uses the
returned length, not the requested one.

## 2026-09-03: the Polymarket WebSocket book frame is thinner than the REST book

The WS `book` event lacks `min_order_size` and `neg_risk`, and the reply to a
subscribe is a JSON list of book events, not one object. The hash on the WS
frame still matches the recipe once the missing fields are carried over from
the REST snapshot, which is how I confirmed the recipe.

## 2026-09-03: asks are listed descending, best last, on both venues

Kalshi bids ascend by price and Polymarket bids ascend while asks descend, so
the best level is the last element on every side. Easy to get wrong if one
assumes the first element is the top of book.

## 2026-09-03: Polymarket `price_change` sizes are absolute, Kalshi deltas are signed

Same word "delta" in the prereg for both, different semantics on the wire.
`PolyBook.apply_price_change` sets the level; `KalshiBook.apply_delta` adds.

## 2026-09-03: Kalshi lists 150k+ multivariate combos ahead of its single markets

`GET /markets?status=open` returned page after page of KXMVECROSSCATEGORY
combos (parlays over other markets) before any ordinary market. The first
draft run held every object in memory and passed 12 GB before it was killed.
The `mve_filter=exclude` parameter is not on the cached markets doc page but
the server honours it; with it the listing is 117,421 single markets over 118
pages of 1,000. The draft now streams pages to disk and keeps eight fields.

## 2026-09-03: Gamma stops at offset 2,000

`GET /markets` with `offset` past about 2,000 answers 422 "offset too large,
use /markets/keyset". The keyset endpoint returns `{markets, next_cursor}` and
takes the cursor back as `after_cursor`; `cursor`, `next_cursor`, `after` and
`nextCursor` are all silently ignored and return page 0 again. The parameter
name is only in the OpenAPI document, saved to `data/raw/docs/`.

## 2026-09-03: the draft is 300 near-verbatim title copies, mostly long-dated

Every one of the 300 candidates scores 0.93 or above and 276 score 0.98 or
above: the venues copy each other's titles word for word for multi-candidate
political markets (French president 2027, next Romanian PM, Brazilian
governors, Canadian mayors), the Chess Olympiad, Time person of the year and
Big Brother. The cap of 300 fills up with those before any market whose title
is phrased differently on the two venues (most sport and crypto markets), and
170 of the 300 Kalshi legs close in 2027 or later. Liquidity is not used in
the draft, by design, so how many of these show $50 on both sides during the
capture is unknown; kill 1 (30 Tier 1 pairs) is at real risk from this list
alone. Raising the cap or adding a second pass keyed on close date would be a
change to the draft method and goes in the change-log only if Anas wants it.
