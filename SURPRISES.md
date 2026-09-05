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
change to the draft method and goes in the change-log only via explicit amendment.

## 2026-09-05: no pair out of 300 resolves identically, on either reading of the rules

Two blind reviewers (GPT-5.6, Gemini 3.1 Pro; amendment 3) gave Tier 1 to none of
the 300 candidates, and agreed pair by pair on Tier 1 versus not. Adding Kalshi's
`rules_secondary`, which the draft step had never collected (amendment 4,
exploratory), changed 5 tiers and produced no Tier 1 either. The recurring
breakers are joint winners and tie-breaks, a cutoff date on one venue only,
interim office holders, and cancellation handling. Same headline question, never
the same contract.

## 2026-09-05: two-sided $50 depth on both venues is the real bottleneck

Over 7,941 decision times after the pilot, 24 of 300 pairs were ever eligible under
1(j) and at most 6 at any one time. Kalshi is the thin side: 59 of 300 tickers ever
showed a bid and an ask on YES with $50 at the best level, against 177 of 600
Polymarket tokens. Kill criterion 1 would have failed on liquidity alone even if
every Tier 2 pair had been Tier 1.

## 2026-09-05: the Polymarket hash check ends a verified block about 92,000 times

Only 153 of 300 pairs reach 12 verified hours on both Polymarket tokens (median
15.8 h on YES, 12.7 h on NO, against 22.0 h on every Kalshi leg), although only
1.1 % of Polymarket events fail to apply. The gap is fragmentation: each
`hash_mismatch` ends the block and the next REST `/book` snapshot starts a new
one, so the verified hours lose the stretch in between. Worth a look at the hash
recipe on `price_change` frames before the next capture.

## 2026-09-05: the eligible after-fee gaps are two pairs, one direction, one price

Of 4,106 eligible Tier 2 decision times, 92 show a positive common-outcome
counterfactual after-fee gap. All 92 sit in two pairs (P029, Surrey mayor Brenda
Locke, 65; P202, Brazil president Flavio Bolsonaro, 27), all in the same direction
(YES on Polymarket, NO on Kalshi), and at P029 always at the same quotes: Polymarket
YES ask 0.32 against Kalshi NO ask 0.65, a gross 3 cents that fees cut to 0.54 % of
cost. Fees remove 681 of the 773 eligible rows with a positive gross gap (88 %);
without the liquidity filter they remove 45 %. What is left after fees is not a
spread across the market, it is one or two resting quotes on thin books, and the
two contracts do not even settle identically.

## 2026-09-05: a 65 % agreement figure that is a sampling artefact

`gaps_report.md` section 0 reports that Kalshi's `/markets` sweep agreed with the
6 s depth poll on the best YES bid and ask at 64.8 % of comparable depth rows. The
depth series is change-only, so that comparison is taken at the instants the depth
top moved and is dominated by a few tickers whose top flickers every few seconds
(17 tickers hold most of the rows). Sampled at the 7,941 decision times instead
(`07_depth_vs_sweep.py`), the two endpoints agree on prices at 99.7 % of 2.31 million
ticker-times and on prices and best sizes at 99.0 %; at the points where the sweep
shows $50 on both sides, 99.85 % and 98.1 %. The sweep is a faithful top of book.
The lesson is about the statistic, not the endpoint: never compare a change-only
series at its own change times.
