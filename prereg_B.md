# Preregistration B: cross-venue prediction-market dislocations, Kalshi vs Polymarket

Written 2026-09-03, before any Kalshi or Polymarket market data is analysed. The only venue
traffic so far is the documentation in `data/raw/docs/` and one unauthenticated request to a
single Kalshi order book to confirm the endpoint answers without a key (nothing from it was
kept). This file is committed before `00_pairs_draft.py` runs. Deviations go in the change-log
at the bottom with a date and a reason, never by editing the text above it.

## Claim card

Two venues quote the same binary events. When the best YES ask on one venue plus the best NO
ask on the other is below one dollar after both takers' fees, a riskless dollar is on the
table until either book moves. This project measures how often that happens on identical
resolution pairs, how much of it survives a realistic delay between seeing the state and
getting filled, and what a bettor with leg risk could have kept. It is a reconstruction from
captured order books. Nothing was executed, and every number is described as replayed or
simulated, never as arbitrage earned.

## Data

Phase 0 is a live capture of both venues on the pair list, target 24 hours, run by
`01_capture.py`:

- Polymarket: `wss://ws-subscriptions-clob.polymarket.com/ws/market`, `book` and
  `price_change` events for every token in the pair list; a REST `/book` snapshot per token
  every 60 s to re-sync.
- Kalshi: `orderbook_delta` over the WebSocket if Anas provides an API key (the handshake
  needs one, see `VENUE_CITATIONS.md`); otherwise, and in parallel regardless,
  `GET /markets/{ticker}/orderbook` every 60 s per market and `GET /markets/trades` every 60 s.
- Every message is stored as received with a local receive timestamp in nanoseconds, gzip
  JSONL, one file per venue per hour. Reconnects and gaps are logged. The raw files never
  leave this machine.

`02_qa_capture.py` splits the capture into contiguous blocks at any gap longer than 5 s on
either venue, asserts that the Kalshi YES and NO books never cross each other, that every
Polymarket delta applies to a known level, and reports coverage per pair. Only blocks where
both venues are live enter the analysis.

Retrospective fallback (if the capture cannot run or covers fewer than 12 hours): Kalshi
trades and 1-minute candlesticks (live or `/historical/` routed by `GET /historical/cutoff`)
against Polymarket price history. That data has no book depth, so it can show trade-print
coincidences only; it is labelled retrospective and is never counted as executable.

Fees: Kalshi taker `round up(0.07 x C x P x (1-P))` per fill, rounded up to the cent;
Polymarket taker `C x feeRate x p x (1-p)` with the market's own `feeRate`. Makers pay
nothing on either venue. Both legs of a dislocation are taker legs.

## Pair construction and tiers

`00_pairs_draft.py` lists open markets on both venues and proposes candidate pairs by title
and resolution text similarity. The output `pairs_draft.csv` is reviewed by Anas against a
rubric before any book data is analysed. He does not see any price when reviewing. Tiers:

- Tier 1, identical resolution: same event, same resolution source or one whose outcome is
  logically forced by the other's, same resolution deadline to within one day, YES on one
  venue means YES on the other. Only Tier 1 enters the primary endpoint.
- Tier 2, near-identical: same event, different resolution source or deadline, so the two
  contracts can settle differently in edge cases. Reported descriptively.
- Tier 3, related: one contract implies the other (a strict subset or superset). Reported
  descriptively as a bound, not as an arbitrage.

Two-sided liquidity: a pair counts as liquid in a block if both venues show a bid and an ask
on YES with at least $50 of displayed depth at the best level for at least half of the block.

## Definitions

Book state at time t on venue V: best YES ask a_V(t), best NO ask n_V(t) (on Kalshi these are
one minus the best NO bid and one minus the best YES bid), with displayed sizes. Edge with
YES bought on venue A and NO on venue B:

    e_AB(t) = 1 - a_A(t) - n_B(t) - f_A(a_A, q) - f_B(n_B, q),    q = min(displayed sizes)

per contract, and e(t) is the larger of e_AB and e_BA. A dislocation episode starts at the
first t with e(t) > 0 and ends at the first later t at which e has been at or below zero for
one full second. Episodes are the unit of analysis.

Replay rule with delay D in {0, 250 ms, 1 s, 5 s}: at the episode start t0 the replayer sends
two immediate-or-cancel limit orders at the prices seen at t0, for size q(t0). Each leg fills
at t0 + D if and only if that venue's ask at t0 + D is at or below the limit, for
min(q(t0), size at t0 + D). If exactly one leg fills, the filled leg is sold at its venue's bid
one second later, paying taker fees again. Episode P&L is the sum over legs after fees. This
gives real loss states.

Fill assumptions, reported side by side: (a) the displayed size at the best level is available
in full; (b) half of it; (c) as (a) but the episode is skipped if either venue's book was
re-synced from a snapshot within the previous 5 s (stale-book guard). Primary is (a).

Local jitter: receive timestamps are on this machine's clock. Differences between venue
timestamps and receive timestamps measure the path to this machine, not market latency, and
are reported under that name only.

## Hypotheses (fixed now)

| | Statement | Pre-stated expectation | Falsifier |
|---|---|---|---|
| B1 | On Tier 1 pairs, mean episode P&L at D = 1 s under fill (a) is positive | positive but less than half of the D = 0 value | one-sided sign-flip permutation p >= 0.05 |
| B2 | Capturable P&L decays with delay: total P&L at D = 5 s is below half the D = 0 total | ratio in [0, 0.5] | ratio >= 0.5 with bootstrap interval excluding 0.5 |
| B3 | Dislocations are short: median episode duration under 5 s | median in [0.5, 5] s | median >= 5 s |
| B4 | Leg risk matters: with fill (a) at D = 1 s, at least 10 % of episodes end with one leg filled | share in [0.1, 0.5] | share < 0.1 |
| B5 | Per-pair edges are concentrated: after BH at 10 % on per-pair permutation tests, fewer than half of the Tier 1 pairs show a positive mean at D = 1 s | share in [0, 0.5] | share >= 0.5 |

B1 is the primary endpoint. A null on B1 with a clear positive at D = 0 is the result
"the edge exists on screen and dies inside a second", and it is written up as such.

## Statistics

- Primary test for B1: one-sided sign-flip permutation test on episode P&L (10,000
  permutations, seed 20260902). Episodes are exchangeable under the null of no edge.
- Interval for totals and ratios: block bootstrap with episodes as units, blocks of
  consecutive episodes within a pair (block length 3), B = 10,000, 95 % percentile.
- Per-pair tests: the same permutation test per pair, Benjamini-Hochberg at 10 % across
  pairs. Secondary, reported as a count.
- Position sizing: fractional Kelly on the empirical distribution of episode outcomes
  including the loss states, with the bankroll capped at the displayed size; reported as a
  curve of growth rate against fraction, not as a recommendation.
- The bootstrap, BH and Kelly functions are hand-written and checked in `tests.py` against
  `statsmodels.stats.multitest.multipletests` and `numpy.percentile` on fixed inputs with
  ties and block edges.

## Kill criteria (real)

1. Fewer than 30 Tier 1 pairs with two-sided liquidity in the capture. Stop, report, wait.
2. Capture QA: the union of live blocks covers less than 12 hours, or more than 20 % of
   Polymarket deltas fail to apply. Fall back to the retrospective design and say so.
3. Terms: if Anas reads the Polymarket terms or the Kalshi API terms and either forbids this
   use, the capture does not run and the project stops at the pair list.

## Teardown

Three episodes are walked through by hand in `results.md`: the largest by P&L at D = 0, the
one with the largest loss at D = 1 s, and a median one. Each shows both books at t0, at
t0 + D and at the unwind, with the fee arithmetic.

## What would change my mind

If B1 holds at D = 5 s with fill (b), the dislocations are not a latency artefact and the
next question is why the books do not converge. If B1 fails even at D = 0 after fees, the
displayed edge is smaller than the fee wedge and the project reports the fee wedge as the
finding.

## Change-log

- 2026-09-03. File created before any pair or price data is analysed. Tier definitions and
  the liquidity threshold ($50 at the best level for half of a block) are mine; Anas may
  amend them at the pair review, and any amendment is logged here with the date.

- 2026-09-03, amendment 1, same day, still before any data. I sent the draft above to an
  independent reviewer (a second model, not shown my reasoning) and asked for the strongest
  flaws. Most of what came back was right, so the design below replaces the sections
  "Definitions", "Hypotheses", "Statistics" and parts of "Data" and "Kill criteria". The
  original text stays above for the record. Where I rejected a point I say why.

  Data and QA.
  a. The sub-second replay needs a continuous Kalshi book. If the capture runs on the 60 s
     REST poll only (no key), the delay curve is not computed at all: the study then reports
     displayed after-fee edge at the poll times and nothing about executability. No
     last-snapshot carry-forward at finer resolution, ever.
  b. Kalshi WebSocket: any `seq` discontinuity invalidates that market's book from the last
     verified message until the next `orderbook_snapshot`. Time gaps alone were not enough.
  c. Polymarket: `price_change` may add a level or set one to zero; the QA checks schema,
     asset id, non-negative size and tick conformity, and compares against the `hash` field
     when one is present. REST snapshots are merged by buffering stream events during the
     request and applying those newer than the snapshot; if the ordering cannot be
     recovered the book is invalid until the next clean `book` event.
  d. Any interval from the last verified state to a successful re-sync is excluded, not only
     the 5 s after it. Fill assumption (c) above is therefore dropped; every signal uses a
     verified book on both venues or does not exist.
  e. Trade polling keeps the cursor, deduplicates on trade id, uses `min_ts`, pages to the
     end, and stores block trades with their flag.
  f. Fees. Kalshi: the general 2022 formula with the per-fill rounding the current docs
     state ($0.000001), cent rounding as a sensitivity, not the primary. At capture start the
     market object of every Kalshi market in the pair list is stored and any fee fields in
     it are recorded; if a market carries its own fee parameters those are used and the
     difference is reported. Polymarket: the market's own `feeRate` from the market object,
     stored at capture start. All cash flows are computed in integer units (cents on Kalshi,
     the CLOB's price and size decimals on Polymarket).
  g. Kalshi book invariant: best YES bid + best NO bid <= $1.00. A violation is a crossed
     book and the market is flagged for that interval.
  h. The first 2 hours of the capture are a pilot used only to check the capture and the
     QA. Nothing from them enters the confirmatory analysis.

  Pairs.
  i. Tier 1 now requires a per-pair payoff table: every resolution state of each contract
     written down with the rule source, the observation window, the timezone and the
     cancellation treatment, and the two columns must agree in every state. "Within one
     day" is gone; a different deadline is Tier 2. The rubric and thresholds are frozen by
     this commit. Anything Anas changes at the pair review makes the affected pair
     exploratory rather than confirmatory.
  j. Liquidity is decided at decision time: a pair is eligible at t if in the 60 s before t
     both venues showed a bid and an ask on YES with at least $50 at the best level. The
     whole-capture liquidity share is used for the feasibility (kill) count only.
  k. The claim card's "riskless dollar" is withdrawn. What is measured is a displayed
     cross-venue price inconsistency after fees; settlement timing, capital lock-up and
     venue risk are outside the measurement and are listed as such in results.md.

  Units and replay.
  l. The unit of analysis is a decision time, not an episode: a fixed grid every 10 s on the
     local clock from the end of the pilot to the end of the capture. At each decision time
     the state is the last verified book on each venue. A signal is a decision time with
     positive after-fee edge for some direction and some eligible pair. Total P&L per signal
     is q (1 - a - n) - F_A(q) - F_B(q) with fees for all q contracts; the edge per dollar
     deployed is that divided by q (a + n) + F_A + F_B. Episodes (maximal runs of positive
     edge in the event stream) are kept for the descriptive duration statistic only, with
     the raw run length reported and no cooldown.
  m. Fill replay is a displayed-depth bound, and is called that. At arrival each leg walks
     the visible levels of the arrival book up to its limit price for up to q contracts.
     Assumption (a): full displayed size at each level; (b): half of the displayed size at
     each level. Nothing beyond the displayed book fills.
  n. Delay scenarios: symmetric D in {0, 250 ms, 1 s, 5 s} on both legs, plus two adverse
     scenarios at D = 1 s where one venue's leg arrives a further 1 s late (each venue in
     turn). D = 0 is an arithmetic check of the displayed edge and is not evidence of
     executability.
  o. Unwind of a one-legged fill: 1 s after the leg's arrival, sell by walking that venue's
     displayed bids. Any remainder is valued two ways, both reported: at the lowest
     displayed bid level minus one tick (optimistic) and at zero (pessimistic). The
     pessimistic value is the primary.

  Hypotheses (replacing the table).
  B1 (primary). Mean edge per dollar deployed at D = 1 s under fill (a), unwind pessimistic,
     Tier 1 pairs, has a one-sided 95 % lower confidence bound above zero. Whether it is
     also above 1 cent per dollar is reported as the economic threshold. Falsifier: the
     lower bound is at or below zero. A positive point estimate with a bound below zero is
     reported as inconclusive, not as a failure of the edge.
  B2 (confirmatory). Per signal, paired difference d = P&L(5 s) - 0.5 P&L(0). Supported if
     the 95 % upper bound of the mean of d is below zero; falsified if the lower bound is
     above zero; otherwise inconclusive.
  B1 and B2 form the confirmatory family, Holm at 5 %. B3 (episode durations, with
  right-censored runs at gaps or capture boundaries reported separately), B4 (share of
  one-legged outcomes with its bootstrap interval), and B5 (distribution of per-pair means
  and how many have a positive lower bound after BH at 10 %) are exploratory.

  Inference.
  p. The sign-flip permutation test is withdrawn: signals are selected on positive displayed
     edge and are not sign-symmetric under any null I can state. Intervals come from a
     cluster bootstrap, clusters = event family x hour, where an event family is the set of
     pairs on the same underlying event; B = 10,000, percentile. The number of clusters is
     reported and if it is below 20 the bounds are labelled unreliable.
  q. Kelly sizing is exploratory only: the policy is fitted on the first half of the
     post-pilot capture and evaluated on the second half, with capital committed until
     resolution and no reuse.
  r. Teardown adds three signals drawn at random with seed 20260902 to the three selected
     ones, and every reconstruction failure is listed.

  Kill criteria (replacing).
  1. The capture window is one scheduled 24 h run. Fewer than 30 Tier 1 pairs eligible at
     any decision time in that window is a feasibility failure and is the result. One
     further 24 h run is allowed only if the first failed for capture faults (kill 2), never
     for too few pairs.
  2. Verified coverage below 12 h on either venue, or more than 20 % of Polymarket events
     failing QA: fall back to the retrospective design and say so.
  3. Terms, unchanged.

  Rejected: the reviewer wanted venue-specific measured latency distributions. I have no
  way to measure them without sending orders, so the delay grid with adverse scenarios
  stands and is labelled as an assumption.

- 2026-09-03, deviation, logged after `00_pairs_draft.py` ran and before the list is
  reviewed. "Pair construction" says candidates come from title and resolution text
  similarity. The script scored titles only (Kalshi `title` plus `yes_sub_title` against
  Polymarket `question` plus `groupItemTitle`: half Jaccard on informative tokens, half
  difflib ratio on the normalised strings, blocking on two shared tokens, greedy one-to-one
  matching in descending score, cap 300). `rules_primary` and `description` are carried in
  the CSV for the reviewer but do not enter the score. Reason: the two venues' resolution
  texts differ in length and format so much that a similarity on them ranks below noise in
  the probe. The list is frozen as it came out. The composition (SURPRISES.md, same date) is
  known before tiering; no change to the method is made on that basis. If Anas wants a
  second pass (resolution text in the score, blocking on close date, a higher cap, or a
  maximum-weight matching in place of the greedy one), it is a separate, labelled cohort or
  a dated amendment here, not a replacement of this list.
