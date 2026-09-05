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
- Kalshi: `orderbook_delta` over the WebSocket if an API key is provided (the handshake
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
and resolution text similarity. The output `pairs_draft.csv` is reviewed against a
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
3. Terms: if the Polymarket terms or the Kalshi API terms and either forbids this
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
  the liquidity threshold ($50 at the best level for half of a block) are pre-specified; the author may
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
     this commit. Any manual change at the pair review makes the affected pair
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
  known before tiering; no change to the method is made on that basis. To request a
  second pass (resolution text in the score, blocking on close date, a higher cap, or a
  maximum-weight matching in place of the greedy one), it is a separate, labelled cohort or
  a dated amendment here, not a replacement of this list.

- 2026-09-04, amendment 2, before any capture. I have no Kalshi key and cannot get one: I
  am not a US resident, so I cannot open the account the key hangs off. On 4 September I
  probed the public REST API without credentials against the 300 legs of the draft list.
  `GET /markets?tickers=` returns top of book with sizes for all 300 in one call (about
  0.4 s). `GET /markets/orderbooks?tickers=A&tickers=B` returns full depth for up to 100
  tickers per call (the comma form is rejected past one ticker). `GET /markets/trades`
  per ticker works. The WebSocket answers HTTP 401 without a key. 120 batch calls in 180 s
  drew no 429; the limit for unauthenticated calls is not documented, only the
  authenticated tiers are. The demo environment is a separate exchange with its own prices
  and is of no use here.
  a. Kalshi capture is the batch poll, replacing the 60 s per-market poll in the runbook:
     top of book every 2 s (one call), full depth every 6 s (three calls), trades per
     ticker when a top-of-book sweep shows volume or last price moved, plus a full trades
     sweep every 30 minutes. Each response is stored whole with send and receive times,
     the number of tickers requested and returned, and the HTTP status.
  b. Rule 1(a) stands and is sharpened. With a polled Kalshi book the delay curve is not
     computed. The study reports the displayed after-fee edge at the Kalshi poll times:
     the 2 s top-of-book series for the best level, the 6 s depth series for size beyond
     it. Nothing between two polls is inferred. A gap seen at two consecutive polls is
     reported as "present at both polls", never as "persisted", because the quote can
     trade away and come back inside the interval. The count of gaps present at 2, 3 and
     5 consecutive polls is reported alongside as a sensitivity. No executability claim.
  c. Missing data. A poll with a status other than 200, or returning fewer tickers than
     requested, is a hole for the tickers it misses. On a REST-only tape two depth
     snapshots up to 30 s apart are one block; further apart is a gap that ends the
     block (`REST_MAX_GAP_NS`, was 150 s for the 60 s poll). Polls whose round trip
     exceeds 5 s stay on the tape flagged and are excluded from the edge series.
  d. Throttling. On a 429 the pacer backs off as before and nothing is reinterpreted:
     slower data is slower data. If the depth sweep falls below one per 30 s for more
     than 30 minutes in total, kill criterion 2 (coverage) applies as written.
  e. Duration and list. One 24 h run, as kill criterion 1 says; nothing is added after
     the tape is seen. The capture runs on every row of the frozen draft of 300, not on a
     tiered `pairs.csv`, because the tier review has not happened yet. The review happens
     before any price series is looked at, on the pair texts alone, and the tapes of the
     pairs it drops are not used.
  f. Kill criterion 3 (terms). Decided 4 September, logged in DECISIONS.md.
  An independent review (a second model, not shown my reasoning) of the batch design
  objected most to reading "present at consecutive polls" as "executable"; (b) is the
  answer. It also asked for the missing-data and throttling rules in (c) and (d) to be
  fixed before capture rather than after.

### 2026-09-05, amendment 3, after the capture and before the tier review

Written before any tier is assigned and before any price series is looked at.

  a. Reviewer. The tier review is not done by the author. Two independent language-model
     reviewers, OpenAI GPT-5.6 through the Codex CLI and Google Gemini 3.1 Pro through the
     Antigravity CLI, each review all 300 pairs of the frozen draft in batches of 30. Each
     sees only the pair id, the Kalshi title, close time and primary rules, and the
     Polymarket question, end date and description. No price, size, volume, liquidity,
     similarity score or tape reaches them, and the author has not compared the texts against
     prices either.
  b. Rubric. Unchanged: the tier definitions above and 1(i). Each reviewer writes the
     payoff table 1(i) requires, every resolution state with the outcome on each venue,
     and only a pair whose columns agree in every state with the same deadline in the
     rules can be Tier 1. Tier 0 marks a pair that is not the same event or whose rules
     cannot be compared; it is excluded from everything.
  c. Merge. The final tier is the more conservative of the two, in the order 1 < 2 < 3 < 0,
     so a pair is Tier 1 only when both reviewers say so. The reviewer outputs are stored
     verbatim under `data/review/` and the agreement rate between them, exact tier and
     Tier 1 against not, is reported with the results.
  d. Missing. A pair absent from a reviewer's output after one rerun of its batch is Tier 0.
  e. Nothing else changes. Kill criterion 1 is evaluated on the merged Tier 1 set. Any hand
     edit to a tier after the merge makes that pair exploratory, as 1(i) says; none is
     planned.

### 2026-09-05, amendment 4, written after the confirmatory tier review, exploratory only

Written after the amendment 3 review had returned its tiers and before the QA report was
read. It changes nothing confirmatory.

  a. What the review found. Both reviewers assigned Tier 1 to none of the 300 pairs
     (exact tier agreement 285 of 300, Tier 1 against not 300 of 300; merged 277 Tier 2,
     14 Tier 3, 9 Tier 0). Kill criterion 1 is therefore a feasibility failure on the
     merged Tier 1 set before liquidity is even counted. That stands as the confirmatory
     result and is not revisited.
  b. What was wrong with the packets. The frozen draft carried only Kalshi's
     `rules_primary` (about 104 characters on average) against Polymarket's full
     description (about 875 characters). Kalshi markets also publish a `rules_secondary`
     text, non-empty for 206 of the 300 markets and about 414 characters on average, which
     `00_pairs_draft.py` never collected. The reviewers' most common reason for Tier 2,
     that Kalshi does not state a source, cutoff or tie rule, may therefore describe the
     packet rather than the market. Codex's red-team of the conclusion raised the same
     point independently.
  c. Exploratory re-review. The same two reviewers, the same rubric and fields, plus
     `kalshi_rules_secondary` taken from the captured market objects (rules text only; no
     price field is read). Same blindness, same batches of 30, same conservative merge, one
     rerun for a missing batch, missing after that is Tier 0. Outputs verbatim under
     `data/review/exploratory_full_rules/`, merged tiers in
     `pairs_exploratory_full_rules.csv`. `pairs.csv` is not touched.
  d. Result of the re-review. With the full Kalshi rules both reviewers again assigned Tier 1 to none of the 300 pairs: exact tier agreement 295 of 300, Tier 1 against not 300 of 300, merged 287 Tier 2, 4 Tier 3, 9 Tier 0. Of the confirmatory tiers, 274 of 277 Tier 2 stayed Tier 2, 13 of 14 Tier 3 moved to Tier 2, all 9 Tier 0 stayed. Codex still marked the deadline different in 190 of 300 pairs and the resolution source different in 149; the states that break agreement are joint winners, cutoffs, interim office holders and cancellation handling. The zero survives the fuller text, so it is a property of the two venues' rulebooks, not of the draft's omission.
  e. Status. Anything computed on `pairs_exploratory_full_rules.csv` is exploratory and is
     labelled so wherever it appears. The write-up states the primary endpoint was
     infeasible under the pre-registered review packet, names the missing field as a
     design fault of the draft step, and reports the re-review as the check on whether that
     fault, rather than the markets, produced the zero.

### 2026-09-05, amendment 5, written after the QA report and before any gap number was computed, exploratory only

Written after `outputs/qa_report.txt` was read and before `05_gaps.py` ran. It fixes the
form of the descriptive analysis of Tier 2 and Tier 3 pairs that "reported descriptively"
in the tier section left open. Nothing confirmatory remains; everything below is exploratory
and is labelled so wherever it appears.

  a. What is measured. For a Tier 2 or Tier 3 pair the two contracts do not settle
     identically, so YES on one venue plus NO on the other can pay $0, $1 or $2 per unit.
     The quantity reported is therefore the common-outcome counterfactual after-fee gap
     ("cf gap"): what the displayed quotes would leave after fees if both contracts settled
     the same way. It is not P&L, not arbitrage and not an executable opportunity, and the
     write-up says so wherever it appears. The original 1(l) P&L formula applies unchanged
     to the arithmetic; only its name and its reading change. Codex's isolated critique of
     the analysis plan raised this estimand point and I accept it.
  b. States at a decision time. The decision grid of 1(l) stands (10 s, from pilot end to
     capture end). Kalshi state at g = the last 2 s `/markets` sweep received at or before g,
     required to be valid (HTTP 200, all requested markets returned, round trip <= 5 s per
     2(c)), at most 10 s old, and inside a verified block of that ticker from the QA;
     invalid sweeps are holes and no state is carried across them. Polymarket state for
     each token = the last book state at or before g inside a verified block of that token,
     seeded inside the same block. A pair enters the tables only when its Kalshi ticker,
     its YES token and its NO token all have a state. The distribution of the Kalshi state
     age at the decision time is reported.
  c. The NO leg on Polymarket is priced from the captured NO-token book, not inferred from
     the YES book; the share of decision times at which the two agree is reported as a
     check. Kalshi has one book, so its NO ask is the complement of its YES bid by
     construction. Kalshi market objects carry no fee fields; the general 0.07 formula
     applies to every Kalshi leg (micro rounding primary, cent as sensitivity, 1(f)).
     Polymarket fees use each market's own rate from the market object.
  d. Tier 2: both directions are computed, the larger cf gap is the pair's value at g, and a
     signal is an eligible (1(j)) decision time with a positive cf gap. Tier 3: the two
     directions are reported separately as a bound, no direction is chosen, and Tier 3 is
     excluded from every pooled count, distribution and interval, because only the
     orientation that buys YES on the superset market has a $1 floor and that orientation
     was not resolved per pair. Decision times without the liquidity rule ("any displayed
     size") appear only in an appendix as quote observations, not as signals.
  e. No quantity is summed over decision times: the same displayed quote stands at every
     grid point until it changes, so a sum would count it repeatedly. Distributions (n,
     mean, median, p90, max) are reported instead.
  f. Intervals follow 1(p) (cluster = event family x UTC hour, B = 10,000, percentile, seed
     20260902) for three statistics on Tier 2: share of eligible decision times that are
     signals, mean cf gap per dollar over eligible signals, mean best-direction cf gap over
     eligible decision times. With fewer than 2 clusters the interval is undefined; with 2 to
     19 it is printed and labelled unstable; the cluster count and a per-cluster table are
     always printed. No multiple-testing correction: no confirmatory family remains.
  g. Presence at adjacent polls (2(b)). On the 2 s sweep series, a run is a maximal sequence
     of consecutive valid sweeps with a positive cf gap; a run cut by a hole, a block end or
     the end of the tape is right-censored. Counts of runs present at 2, 3 and 5 or more
     adjacent valid polls are reported with the sentence "observed at k adjacent valid poll
     snapshots (2 s apart); continuity between snapshots is unknown". This is not the B3
     statistic, and the per-pair table is not the B5 test.
  h. Teardown. The three hand-walked signals become: largest cf gap, median cf gap, and no
     largest loss at D = 1 s (no replay exists for a polled book); the three random signals
     keep seed 20260902. Both venues' books at t0 (Kalshi: last depth poll and the sweep;
     Polymarket: last REST snapshot plus the stream to t0), the next valid sweep, and the fee
     arithmetic line by line, for each.
  i. Not computed, and stated in results.md: the delay curve and B1/B2 (2(b)), Holm, fill and
     adverse-arrival scenarios, one-leg unwind, B4, Kelly (1(q)).
  j. Code. `04_grid_series.py` replays the tapes once through the unchanged QA module and
     writes the top-of-book series; `05_gaps.py` computes the above from those files;
     `06_teardown.py` walks the selected signals from the raw tapes. `pairs.csv` (the
     confirmatory tiers of amendment 3) is the cohort for every table; the exploratory
     full-rules tiers of amendment 4 are not used for prices.
