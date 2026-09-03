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
