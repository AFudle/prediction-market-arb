# Results: cross-venue prediction-market dislocations, Kalshi vs Polymarket

Written 2026-09-05 from the outputs of `02_qa_capture.py`, `04_grid_series.py`, `05_gaps.py`,
`06_teardown.py` and `07_depth_vs_sweep.py` on the 24-hour capture of 4 to 5 September 2026. The
rules that produced every number are in `prereg_B.md`; where a rule was changed the change-log entry
is cited by amendment and letter. Nothing was traded. No number below is arbitrage, P&L or an
executable opportunity, and the sections that are exploratory say so in their headings.

## 1. The result

**The confirmatory question could not be asked.** Kill criterion 1 (amendment 1, kill 1) needs 30
Tier 1 pairs, pairs whose two contracts resolve identically, eligible under the liquidity rule at
some decision time. A blind two-rater review of all 300 candidate pairs (amendment 3) assigned Tier 1
to none of them. The pre-specified feasibility stop therefore fired before any price was read, and
that is the result of the study: on 3 September 2026 the two venues listed no pair of contracts, out
of the 300 most title-similar candidates, that a reviewer could certify as settling identically in
every resolution state.

Two facts qualify how far that generalises, and both are reported in full below:

- The pairs the draft produced were not a random sample of the venues. They were the 300 closest
  title matches, which are mostly multi-candidate political markets that close in 2027 or later.
- Even had every near-identical pair been Tier 1, the liquidity rule would have failed the same
  criterion on its own: at most 6 of the 300 pairs showed two-sided $50 depth on both venues at any
  one decision time, and only 24 ever did.

Everything after section 5 is exploratory and descriptive. The after-fee gaps reported there are
common-outcome counterfactuals on contracts that do not settle identically (amendment 5(a)); they
measure how far the two venues' displayed quotes sat apart after fees, not what anyone could have
earned. In one sentence: of 4,106 liquid decision times on near-identical pairs, 92 showed a
positive after-fee gap, all of them in two pairs, in one direction, with a displayed gap of about
half a cent per dollar of cost, on contracts that do not settle the same way.

## 2. What ran, in order

| Date (2026, UTC) | Step | Record |
|---|---|---|
| 3 Sep | Preregistration written and committed before any market data; independent review and amendment 1 the same day | `prereg_B.md`, `review_prereg_B_2026-09-03.md` |
| 3 Sep | Pair draft: 117,443 Kalshi single markets against 93,212 Polymarket markets, 300 candidates by title similarity, list frozen | `00_pairs_draft.py`, `pairs_draft.csv`, deviation entry in the change-log |
| 4 Sep | No Kalshi key possible; public batch REST probed and the capture redesigned as a 2 s top-of-book poll plus 6 s depth poll | amendment 2, `DECISIONS.md` |
| 4 Sep 00:19 to 5 Sep 00:22 | 24-hour capture of all 300 draft pairs (600 Polymarket tokens, 300 Kalshi tickers), run `20260904T001901Z`, exit 0, no worker errors, no HTTP 429 | `01_capture.py`, `CAPTURE_RUNBOOK.md`, `BUGS.md` |
| 5 Sep | Blind tier review by two model reviewers on the pair texts alone, conservative merge | amendment 3, `data/review/`, `pairs.csv` |
| 5 Sep | Exploratory re-review with Kalshi's secondary rules added, after the draft fault was found | amendment 4, `pairs_exploratory_full_rules.csv` |
| 5 Sep | QA of the tapes, kill criteria, liquidity counts | `02_qa_capture.py`, `outputs/qa_report.txt` |
| 5 Sep | Exploratory gap analysis fixed in writing before any gap number existed, then computed | amendment 5, `04_grid_series.py`, `05_gaps.py`, `06_teardown.py`, `outputs/analysis/` |
| 5 Sep | Post-hoc descriptive check of the Kalshi sweep against the depth poll | `07_depth_vs_sweep.py`, `outputs/analysis/depth_vs_sweep.md`, `DECISIONS.md` |

The first two hours of the capture (to 02:19:01 UTC) are the pilot (amendment 1(h)) and enter no
table. The decision grid (amendment 1(l)) is every 10 s from the pilot end to the end of the tape:
7,941 decision times.

## 3. The tier review

Reviewers: OpenAI GPT-5.6 through the Codex CLI and Google Gemini 3.1 Pro through the Antigravity
CLI, each given all 300 pairs in batches of 30. Each packet held the rubric, the pair id, the Kalshi
title, close time and primary rules, and the Polymarket question, end date and description. No
price, size, volume, similarity score or tape reached either reviewer. Outputs are stored verbatim
under `data/review/`. The merged tier is the more conservative of the two (order 1 < 2 < 3 < 0).

| | GPT-5.6 | Gemini 3.1 Pro | Merged |
|---|---|---|---|
| Tier 1, identical resolution | 0 | 0 | 0 |
| Tier 2, near-identical | 277 | 292 | 277 |
| Tier 3, related (subset or superset) | 14 | 0 | 14 |
| Tier 0, not the same event or not comparable | 9 | 8 | 9 |

Exact tier agreement 285 of 300 (95.0 %). Agreement on Tier 1 versus not: 300 of 300. The
reviewers' recurring reasons for withholding Tier 1 were a resolution deadline stated on one venue
only, a different resolution source, joint winners and tie-breaks, interim office holders, and
cancellation handling.

### 3.1 A design fault in the draft, and the check on it

The frozen draft carried only Kalshi's `rules_primary` (about 104 characters on average) against
Polymarket's full description (about 875 characters). Kalshi markets also publish a
`rules_secondary` text, non-empty for 206 of the 300 markets and about 414 characters on average,
which the draft script at commit `4c3d69c` never collected. "Kalshi does not state a source or
cutoff" could therefore have described the packet rather than the market. An isolated red-team of the
conclusion (Codex, not shown the reasoning) raised the same objection.

The re-review (amendment 4, exploratory) gave both reviewers the same packets with
`rules_secondary` added from the captured market objects, same rubric, same blindness, same merge:
again 0 Tier 1 from both, exact agreement 295 of 300, Tier 1 versus not 300 of 300, merged 287 Tier 2,
4 Tier 3, 9 Tier 0. Of the confirmatory tiers, 274 of 277 Tier 2 stayed Tier 2, 13 of 14 Tier 3 moved to
Tier 2, all 9 Tier 0 stayed. GPT-5.6 still marked the deadline as different in 190 of 300 pairs and
the resolution source as different in 149. The zero survives the fuller text, so it is a property of
the two venues' rulebooks on these pairs, not of the omission. The confirmatory verdict was reached
on the amendment 3 packets and does not move either way; the re-review is the check on whether the
draft fault produced it. `pairs.csv` (amendment 3 tiers) is the cohort for every table below; the
re-review tiers are not used for any price.

## 4. Kill criteria

**Kill 1 (feasibility): fired.** Tier 1 pairs eligible at one or more decision times: 0 of 0. The
criterion is evaluated on the merged Tier 1 set and needs 30. The study stops here as a
feasibility failure, which amendment 1 names as the result in this case; a second 24-hour run is
allowed only for capture faults, never for too few pairs, so none is planned.

**Kill 2 (capture QA): passed.** 153 of 300 pairs have at least 12 verified hours on both venues
after the pilot; the mean share of Polymarket events failing QA is 0.0109 against a threshold of
0.20. The retrospective fallback (`03_retro_pull.py`) was therefore not run.

**Kill 3 (terms): decided on 4 September** and recorded in `DECISIONS.md`. Kalshi's Data Terms of
Use restrict displayed data to personal non-commercial use and ask for written consent before it
enters a software program or an archived dataset. The decision to run this personal, unpaid
research capture was taken knowingly; it is recorded as a decision, not as an argument that
the clause does not apply. In keeping with it the raw tapes stay on the capture machine and are not
in the repository.

## 5. The capture and its QA

Kalshi, public REST without a key (amendment 2): 42,971 two-second `/markets` sweeps of all 300
tickers, 42,970 of them returning HTTP 200 with every ticker requested, and 43,082 depth calls; no
WebSocket frames, so all Kalshi blocks are REST-only. Polymarket, CLOB WebSocket plus periodic REST
`/book` for all 600 tokens: 12.2 million lines. Tapes 2.3 GB (Kalshi) and 1.2 GB (Polymarket)
gzipped.

Gaps, all left in the tapes for the QA to handle (`BUGS.md`, 5 September):

- 28 Polymarket WebSocket drops, each reconnected in 1.0 to 1.2 s, clustered around 10:05 to 10:08,
  11:xx and 23:xx UTC across several sockets at once (the venue recycling connections).
- One network stall at 13:54:34 to 13:54:36 UTC that hit every leg (all requests failed with no HTTP
  reply after about 55 s); the Kalshi top-of-book series has two poll gaps above 30 s there (max
  57.9 s), which end the REST blocks (amendment 2(c)).
- One Kalshi trades page HTTP 500 at 20:54 UTC; the trades cursor was not advanced.
- Two isolated Polymarket `/book` failures (00:30 and 11:01 to 11:02 UTC) with the WebSocket up.
- 10 of the 600 Polymarket tokens returned 404 from `/book` for the whole run: their markets resolved
  between the freeze on 3 September and the run, so those pairs have Kalshi data only and cannot be
  eligible.

Verified blocks and why they ended (`outputs/qa_report.txt`):

| Venue | Reason a block ended | Count |
|---|---|---|
| Kalshi | end of tape | 300 |
| Kalshi | poll gap | 600 |
| Polymarket | hash mismatch | 91,964 |
| Polymarket | top-of-book mismatch, best ask | 19,943 |
| Polymarket | top-of-book mismatch, best bid | 2,440 |
| Polymarket | snapshot mismatch | 1,856 |
| Polymarket | disconnect | 1,711 |
| Polymarket | new book event | 1,158 |
| Polymarket | end of tape | 292 |

Only 1.1 % of Polymarket events fail to apply, yet the median verified coverage is 15.8 h on YES
tokens and 12.7 h on NO tokens against 22.0 h on every Kalshi ticker. The difference is
fragmentation: each hash mismatch ends the block and the next REST snapshot starts a new one, and the
stretch between is lost (`SURPRISES.md`). The hash recipe on `price_change` frames is the first thing
to look at before any repeat capture.

### 5.1 Two-sided liquidity (amendment 1(j))

A pair is eligible at a decision time if, through the 60 s before it, both venues showed a bid and an
ask on YES with at least $50 at the best level. Amendment 1(j) says "in the 60 s before t"; the QA
implements the stricter reading, held throughout those 60 s, and that reading was recorded in
`DECISIONS.md` on 4 September, before the capture. The looser reading (shown at some instant in the
window) would admit more pairs and is not computed. The QA evaluates the rule on the two YES books
alone; the gap analysis in section 6 additionally requires the Polymarket NO book to be in a verified
block, which lowers the counts a little (6.1).

| Set | Pairs | Eligible at one or more decision times | Most eligible at a single decision time |
|---|---|---|---|
| Tier 1 (kill 1) | 0 | 0 | 0 |
| Tier 2 (descriptive) | 277 | 20 | 6 |
| Tier 3 (descriptive) | 14 | 3 | 1 |
| All 300 | 300 | 24 | 6 |

Kalshi is the thin side: 59 of 300 tickers ever showed $50 on both sides of YES at the best level,
against 177 of 600 Polymarket tokens. Kill criterion 1 would have failed on liquidity alone even
if every Tier 2 pair had been Tier 1.

## 6. EXPLORATORY: displayed after-fee gaps on near-identical pairs

Everything in this section follows amendment 5, written after the QA report and before any gap
number existed. The quantity is the **common-outcome counterfactual after-fee gap** ("cf gap"): for a
pair whose contracts do not settle identically, what the displayed best asks would leave per unit
after both takers' fees *if* both contracts settled the same way. YES on one venue plus NO on the other
can in fact pay $0, $1 or $2 per unit on these pairs, so the cf gap is not P&L, not arbitrage and not
an executable opportunity. Fees: Kalshi 0.07 × C × P × (1 − P) per fill, rounded up to $0.000001
(primary) and to the cent (sensitivity); Polymarket C × rate × p × (1 − p) with each market's own
rate. The Polymarket NO leg is priced from the captured NO-token book, not inferred from the YES
book. No quantity is summed over decision times, because the same displayed quote stands at every
grid point until it changes.

State rules at a decision time g (amendment 5(b)): Kalshi state = the last valid 2 s sweep at or
before g, at most 10 s old, inside a verified block; Polymarket state per token = the last book state
at or before g inside a verified block and seeded inside it; a pair enters only with all three states.
Size q = the smaller of the two displayed best-ask sizes; the cf gap in dollars is per q units, and
per dollar it is divided by the cost of both legs including fees. Tier 2 pairs are reported in the
better of the two directions at each decision time (5(d)); Tier 3 pairs in both directions and never
pooled (6.7). The word "signal" below is the analysis's label for a decision time whose best-direction
cf gap is positive; it is not a trading signal and implies no execution. Run id `20260904T001901Z`;
decision times from 02:19:10 UTC on 4 September to 00:22:30 UTC on 5 September.

### 6.1 Coverage and checks

Pair × decision-time points, and how many carry each state:

| Set | Points | Kalshi state | Polymarket YES state | Polymarket NO state | All three states | Eligible (1(j)) |
|---|---:|---:|---:|---:|---:|---:|
| Tier 2 (277 pairs) | 2,199,657 | 2,196,796 | 1,500,711 | 1,250,228 | 1,118,608 | 4,106 |
| Tier 3 (14 pairs) | 111,174 | 111,034 | 53,113 | 39,290 | 32,209 | 110 |
| Both (291 pairs) | 2,310,831 | 2,307,830 | 1,553,824 | 1,289,518 | 1,150,817 | 4,216 |

- **Dropped for want of a NO state** (amendment 5(c)): 401,242 points had a Kalshi and a YES state
  but no verified NO-token state, and enter no table. This is the largest single loss of coverage
  and follows from the shorter verified coverage of NO tokens (section 5).
- **Tier 2 pairs with all three states at some decision time:** 274 of 277. Eligible at some
  decision time: 20. Most Tier 2 pairs eligible at one decision time, with all states: 4 (the QA's
  6 in 5.1 counts the two YES books only).
- **Kalshi sweep validity** (amendment 2(c)): 42,971 sweeps, 14 invalid (slow; among them one
  non-200 return and one partial return). An invalid sweep is a hole: no Kalshi state until the next
  valid one.
- **Staleness of the Kalshi state** at decision times (n = 2,307,830): mean 1.00 s, median 0.99 s,
  90th percentile 1.81 s, maximum 9.34 s, against the 10 s rule.
- **Mirror check** on the Polymarket NO-token book against 1 − YES (amendment 5(c)): prices agree
  at 1,004,711 of 1,004,841 checked points (99.987 %), sizes at 1,004,641 (99.980 %). The NO leg is
  nevertheless always priced from the NO book.
- **Sweep versus depth on Kalshi.** `gaps_report.md` compares the `/markets` sweep, the only Kalshi
  state used, with the 6 s depth poll at the depth series' change rows: 21,545 of 33,257 agree on the
  best YES bid and ask (64.8 %). That sampling weights the moments the depth top moved and is
  dominated by a handful of flickering tickers. Sampled at the decision grid instead
  (`07_depth_vs_sweep.py`, post-hoc, descriptive), the two endpoints agree on both prices at
  2,301,153 of 2,308,503 ticker-times (99.68 %), on prices and both best sizes at 98.97 %, and at
  the points where the sweep shows $50 on both sides at 99.85 % (prices) and 98.11 % (prices and
  sizes); the per-ticker median is 1.000 and no ticker is below 0.5. Disagreements are one or two
  cents on one side. Neither view says which endpoint is right when they differ; every number in this
  section uses the sweep, as 5(b) fixes.
- **Fee rates.** Polymarket rates from the captured market objects agree with the frozen pair list
  for every pair (0 mismatches, 0 fallbacks to the CSV). Every Kalshi ticker resolved to its event
  family for clustering (0 fallbacks).

### 6.2 Tier 2, eligible decision times (the 1(l) set)

| | |
|---|---:|
| Eligible Tier 2 decision times (pair × time) | 4,106 |
| Pairs contributing them | 20 |
| Positive best-direction cf gap ("signals") | 92 |
| Share | 0.0224 |
| Distinct pairs with a signal | 2 |

All 92 signals are in one direction: YES bought on Polymarket, NO bought on Kalshi. 65 belong to
P029 (Surrey mayoral election, Brenda Locke) and 27 to P202 (Brazilian presidential election, Flávio
Bolsonaro). Distributions over the 92 signals, Kalshi fee rounded to $0.000001 (primary) and to the
cent (sensitivity):

| Statistic | cf gap per dollar of cost, micro | cent | cf gap in dollars at q, micro | cent |
|---|---:|---:|---:|---:|
| mean | 0.004176 | 0.004158 | 1.4695 | 1.4628 |
| median | 0.0054 | 0.005372 | 1.8821 | 1.8723 |
| 90th percentile | 0.0054 | 0.005399 | 1.9358 | 1.9353 |
| maximum | 0.0054 | 0.005399 | 1.9895 | 1.9883 |

The median, 90th percentile and maximum per dollar coincide because the P029 signals all stand at the
same pair of quotes (Polymarket YES ask 0.32, Kalshi NO ask 0.65: gross 3 cents per unit, 0.54 cents
per dollar of cost after fees); the P202 signals are smaller and pull the mean down. The largest cf
gap in dollars, $1.99, is at q = 370 units, a cost of $368 including fees.

Taking the better direction at each decision time cannot manufacture a positive gap out of two
negative ones: the two directions' gross gaps sum to minus the two venues' YES-to-NO spreads, so
unless a book is crossed at most one direction is positive at any time. Fixing the orientation per
pair in advance would have selected the same 92 points, since all 92 are in the same direction.

### 6.3 The fee wedge

Of the eligible Tier 2 pair-direction observations, 773 show a positive gross gap (best asks summing
to under $1 before fees). Fees turn 681 of them (88.1 %) to zero or below; the 92 that survive are
the signals above. The gross gap per unit on those 773: mean 1.34 cents, median 1 cent, 90th
percentile 2.8 cents, maximum 3 cents. Kalshi's 0.07 × P × (1 − P) alone costs 1.4 to 1.75 cents per
unit at prices between 0.35 and 0.65, so a 1-cent displayed gap cannot survive it.

### 6.4 Cluster bootstrap (amendment 1(p), 5(f))

Clusters are event family × UTC hour; B = 10,000; seed 20260902. The eligible Tier 2 set has 118
clusters, so the intervals carry the label "defined" (20 or more clusters). Percentile intervals,
2.5 to 97.5:

| Quantity | Estimate | Interval |
|---|---:|---|
| Share of eligible decision times with a positive cf gap | 0.0224 | [0.0062, 0.0465] |
| Mean cf gap per dollar over the positive points | 0.004176 | [0.002087, 0.005275] |
| Mean best-direction cf gap in dollars at q, all eligible points | −20.33 | [−30.94, −12.76] |

The third row is negative because at most eligible points the best direction still loses after
fees; the mean is over all 4,106 points. Although 118 clusters are enough for the label, only 10 of
them hold a positive point (six Surrey-mayor hours, four Brazil-president hours), so the share
interval measures which hours of those two pairs the resample draws, not variation across pairs. A
resample that draws none of the 10 has no positive points and no per-dollar mean; that happened in 1
of the 10,000 resamples, which is dropped from the second row (`valid_resamples` 9,999 in
`outputs/analysis/bootstrap.json`, alongside the per-cluster counts).

### 6.5 Presence at adjacent 2 s polls (amendment 2(b), 5(g))

A run is a maximal sequence of consecutive valid sweeps over which the pair's best-direction cf gap
stayed positive. A run is uncensored only if a quote change ended it; it is censored if an invalid
sweep (hole), the end of a Polymarket verified block or the end of the tape cut it off, in which case
its length is a lower bound.

| Set of runs | Runs | ≥2 polls | ≥3 | ≥5 | median polls | p90 polls | median span (s) | p90 span (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| All Tier 2 points with all states, uncensored | 173 | 171 | 170 | 168 | 149 | 626.8 | 296.9 | 1,255.4 |
| All Tier 2 points with all states, censored | 4,324 | 4,151 | 3,995 | 3,807 | 42 | 214.0 | 82.2 | 428.7 |
| Eligible at the first poll, uncensored | 0 | 0 | 0 | 0 | | | | |
| Eligible at the first poll, censored | 13 | 13 | 12 | 11 | 19 | 77.4 | 35.6 | 153.4 |

Censoring reasons over all 4,497 runs: Polymarket block end 4,209, quote change 173, hole 115. 55
pairs have at least one run. A Polymarket block end is a QA event (almost always a hash mismatch on
the stream, section 5), not a change in the displayed quotes, so the censoring is conservative: it
truncates runs whose quotes may have stood unchanged. Every run that began at an eligible decision
time was censored, all by a Polymarket block end, so the observed lengths are lower bounds (median
35.6 s) and nothing more is claimed from them. The gap was observed at k adjacent valid poll snapshots (2 s
apart); its continuity between snapshots is unknown. This is not the pre-registered B3 statistic,
which needed a continuous book and a replay.

### 6.6 Per pair

Pairs with eligible decision times, ordered by signals (`outputs/analysis/per_pair.csv` has all 291;
the last column is the largest best-direction cf gap over every point with all states, not only the
eligible ones):

| Pair | Kalshi ticker | Polymarket question | Eligible decision times | Signals | Largest cf gap, $ at q, any point |
|---|---|---|---:|---:|---:|
| P029 | KXSURREYMAYOR-26OCT17-BLOC | Will Brenda Locke win the 2026 Surrey mayoral election? | 198 | 65 | 2.73 |
| P202 | KXBRPRES-26-FBOL | Will Flávio Bolsonaro win the 2026 Brazilian presidential election? | 192 | 27 | 0.60 |
| P009 | KXRNGOV-26OCT04-ALLY | (most eligible decision times of any pair) | 1,588 | 0 | |
| 17 further pairs | | | 2,128 in total | 0 | |

The table lists only pairs with eligible decision times. The largest cf gap at any point in any Tier 2
pair is $116.92, on P036 (`KXBRPRES-26-ACUR`, Brazilian presidential election), which never had an
eligible decision time: a wide displayed price on a book too thin to pass the $50 rule, reported in
Appendix A and in `per_pair.csv`. No multiple-testing correction is applied: no confirmatory family
remains. This table is not the pre-registered B5 test.

### 6.7 Tier 3, bound only

The 14 Tier 3 pairs (one contract a subset or superset of the other) are reported in both directions
separately, the orientation is not resolved, and none of these points enters any pooled figure above.

| Direction | Decision times with a computable gap | Positive cf gap | Eligible and positive | Largest cf gap, $ at q |
|---|---:|---:|---:|---:|
| YES on Kalshi, NO on Polymarket | 26,503 | 24 | 0 | 0.06 |
| YES on Polymarket, NO on Kalshi | 25,742 | 373 | 0 | 0.54 |

### 6.8 Appendix A: quote observations without the liquidity filter

These are **quote observations at any displayed size**, not a tradable set (amendment 5(e)): every
Tier 2 point with all three states, whether or not the 1(j) liquidity rule held.

| | micro | cent |
|---|---:|---:|
| Points with all states | 1,118,608 | |
| Positive best-direction cf gap | 91,469 (0.0818) | |
| cf gap per dollar: mean / median / p90 / max | 0.0104 / 0.0083 / 0.0209 / 0.0624 | 0.0099 / 0.0081 / 0.0205 / 0.0620 |
| cf gap in dollars at q: mean / median / p90 / max | 1.45 / 0.27 / 1.42 / 116.92 | 1.44 / 0.26 / 1.41 / 116.92 |
| Pair-direction observations with gross gap > 0 | 165,242 | |
| of which zero or below after fees | 73,773 (0.4465) | |
| Gross gap per unit: mean / median / p90 / max (cents) | 1.26 / 1 / 3 / 8 | |
| Clusters (bootstrap "defined") | 863 | |
| Share positive, interval | 0.0818 [0.0713, 0.0928] | |
| Mean cf gap per dollar over positives, interval | 0.0104 [0.0093, 0.0116] | |
| Mean best-direction cf gap in dollars, all points, interval | −2.50 [−2.86, −2.17] | |

The contrast with 6.2 is the point of the appendix: without the liquidity filter 8 % of displayed
quote pairs sit apart after fees, and fees remove 45 % rather than 88 % of the gross-positive
observations, because the thin books that fail the $50 rule are where the stale quotes are.

## 7. EXPLORATORY: teardown

Amendment 5(h). Roles: largest cf gap, median cf gap, and three signals drawn at random with seed
20260902; the pre-registered "largest loss at D = 1 s" does not exist because no replay exists for a
polled Kalshi book (amendment 2(b)). For each, `06_teardown.py` rebuilds both venues' books at t0 from
the raw tapes (Kalshi: the sweep and the last depth poll; Polymarket: the last snapshot plus the stream
to t0), recomputes the fee arithmetic line by line independently of `05_gaps.py`, and reads the next
valid sweep. Full walk-through: `outputs/analysis/teardown.md`. Reconstruction failures: 0 of 5.

All five selections fall on P029 (Tier 2), direction YES on Polymarket at 0.32 and NO on Kalshi at
0.65, and at the same displayed books: Kalshi YES 0.35 bid × 934.38 / 0.36 ask × 717.15 (the depth
poll agrees, so the NO ask is 0.65 × 934.38), Polymarket YES 0.31 bid × 191.18 / 0.32 ask × 370.41,
NO ask 0.69 × 191.18 (mirror check passes). Only the Polymarket ask size, and hence q, moved between
the five decision times. Kalshi fee at q = 370.41: 0.07 × 370.41 × 0.65 × 0.35 = $5.898780 (rounded
up to $0.000001); Polymarket fee at rate 0.04: 370.41 × 0.04 × 0.32 × 0.68 = $3.224049.

| Role | t0 (4 Sep, UTC) | q | Cost incl. fees | cf gap, 05 | cf gap, 06 recomputed | cent rounding | Next valid sweep | Quotes present at both polls |
|---|---|---:|---:|---:|---:|---:|---|---|
| largest | 12:21:20 | 370.41 | $368.42 | $1.989471 | $1.989471 | $1.988251 | +0.8 s | yes |
| median | 12:03:00 | 350.41 | $348.53 | $1.882051 | $1.882051 | $1.872331 | +0.8 s | yes |
| random 1 | 08:10:30 | 279.06 | $277.56 | $1.498830 | $1.498830 | $1.492861 | +0.8 s | yes |
| random 2 | 15:37:00 | 360.41 | $358.47 | $1.935761 | $1.935761 | $1.935291 | +0.8 s | yes |
| random 3 | 12:03:20 | 350.41 | $348.53 | $1.882051 | $1.882051 | $1.872331 | +0.8 s | yes |

Every recomputation agrees with the recorded value. "Present at both polls" means the same quotes
appeared at t0 and at the next valid sweep 0.8 s later (amendment 2(b)); it says nothing about the
interval between, and it is not persistence. q carries Polymarket's size decimals (370.41) while
Kalshi trades whole contracts; recomputing the largest selection at q = 370 gives $1.987269 against
$1.989471, a difference of $0.0022. The fractional q is kept because amendment 5 fixed it; Kalshi
cash flows are carried at $0.000001 (primary) and at the cent (sensitivity), the cent being the unit
prereg 1(f) names. A 3-cent gross gap on a mayoral contract, 0.54 cents per dollar after fees, on
contracts whose resolution rules differ, is what the largest displayed after-fee gap of the day looks
like.

## 8. What is not computed, and why

- The delay curve, B1 and B2. They need a continuous Kalshi book to replay against; the capture has a
  polled one (amendments 1(a), 2(b)). Nothing between two polls is inferred.
- Holm correction. No confirmatory family remains.
- Fill scenarios (a) and (b), the adverse-arrival scenarios, the one-leg unwind and B4. All are
  replay quantities.
- Kelly sizing (amendment 1(q)). No outcome distribution exists to fit.
- Episode durations (B3) and per-pair tests (B5). The adjacent-poll and per-pair tables above are
  descriptive stand-ins and are labelled as such.

## 9. Limitations

- **Scope of the zero.** The 300 candidates were the closest title matches from one draft on one day,
  dominated by long-dated multi-candidate political markets; 170 of the 300 Kalshi legs close in
  2027 or later. Markets phrased differently on the two venues (most sport and crypto) never entered
  the list. The zero is a statement about these 300, and about how the two venues write rules, not
  about every pair that exists.
- **Reviewers.** Tiers were assigned by two language models under a frozen rubric, not by a person.
  Their agreement (285 of 300 exact, 300 of 300 on Tier 1 versus not, and 295 of 300 on the fuller
  packets) is reported so the reader can weigh that; a human review of a sample would strengthen it.
- **Strictness of Tier 1.** Tier 1 means identical in every resolution state, so a low-probability
  difference (an interim office holder, a cancellation clause, a tie-break) disqualifies a pair by
  construction. That is the pre-registered definition, and it is stricter than "these two contracts
  will almost surely pay the same". A study with a looser tier would find candidates among the 277
  Tier 2 pairs; it would also carry the settlement-divergence risk that this study's kill rule exists
  to exclude, and it would be a different, unregistered study.
- **Units.** q is the smaller displayed size and carries Polymarket's decimals; Kalshi trades whole
  contracts. The effect on the largest cf gap is $0.0022 (section 7).
- **What the cf gap is not.** Settlement timing, capital lock-up until resolution, venue and
  counterparty risk and the possibility that the two contracts settle differently are all outside the
  measurement (amendment 1(k), 5(a)).
- **Clocks and continuity.** Timestamps are this machine's receive times; differences against venue
  timestamps measure the path to this machine. Kalshi is polled every 2 s, so presence at adjacent
  polls says nothing about the interval between them.
- **Coverage.** The Polymarket NO books' verified coverage removes 401,242 of the points that had a
  Kalshi and a YES state (6.1), and every eligible run ends at a Polymarket block boundary (6.5).
  A repeat capture must fix the hash check before any presence statistic means more than a bound.
- **One window.** One 24-hour run, Thursday 4 September into Friday 5 September 2026, with the gaps in
  section 5. A different day gives different pairs and different counts.
- **Fees.** Kalshi market objects carry no fee fields, so the general 0.07 formula is applied to every
  Kalshi leg; both roundings are reported. Polymarket rates are the market objects' own.
- **Cohort.** `pairs.csv` (amendment 3 tiers) is the cohort for every table; the amendment 4 re-review
  is used only for the check in 3.1.
- **Terms.** The capture ran under a recorded decision about Kalshi's data terms (section 4). The raw
  tapes are not distributed.

## 10. Replication

`README.md` gives the step-by-step: draft the pairs, review the tiers blind, capture, QA, then
`04_grid_series.py`, `05_gaps.py`, `06_teardown.py` and `07_depth_vs_sweep.py` in that order. The
pre-specified gates and the procedure replicate; the pair list, eligibility counts and every
exploratory number will differ on another day. `python tests.py`, `python test_gaps.py` and
`python 05_gaps.py --selftest` must pass before any number is quoted. The large derived series under
`outputs/analysis/` are rebuilt from the tapes and are not in the repository; the tables and reports
cited above are.

## 11. Red-team notes

Before delivery this document and `prereg_B.md` were given to a reviewer from another model family
(Google Gemini 3.1 Pro, 5 September 2026) with instructions to find the strongest flaws and to
steelman the reading that the zero is an artefact. OpenAI Codex was over its usage limit at the time.
The review is stored outside the repository. What changed because of it:

- Section 1 said the gaps were "worth" half a cent per dollar; it now says "displayed gap". Section 7
  said "largest signal"; it now says "largest displayed after-fee gap", and section 6 defines "signal"
  as a label for a positive value, not a trading signal.
- Section 5.1 now states that the QA reads amendment 1(j)'s "in the 60 s before t" as held throughout
  the 60 s, and points to the 4 September decision entry that recorded that reading.
- Section 6.6 now names the $116.92 point (P036, no eligible decision time) so the table's $2.73 is
  not read as the largest gap on any pair.
- Section 6.5 now says that a Polymarket block end is a QA event rather than a quote change, so the
  run lengths are conservative lower bounds.
- Section 7 and section 9 now disclose the fractional q and its $0.0022 effect on the largest gap.
- Section 6.4 now reports how many clusters hold positive points and the one dropped resample.
- Section 9 gained the "Strictness of Tier 1" limitation.

Objections not accepted, with the reason:

- *Taking the better direction at each decision time biases the gaps upward and is the single most
  important fix.* The two directions' gross gaps sum to minus the two venues' spreads, so at most one
  can be positive at a time; all 92 positive points are in one direction, so a fixed orientation gives
  the same set. The choice was pre-specified in amendment 5(d).
- *Censoring at hash mismatches "completely invalidates" the run statistics.* It makes them loose
  lower bounds, which is how they are labelled; nothing else is drawn from them.
- *The bootstrap mean over positives is undefined for resamples that draw no positive cluster, so the
  interval is mechanically broken.* Such resamples are dropped and counted; there was one in 10,000.
- *Sampling the sweep and the depth poll at the grid conflates staleness with disagreement.* It does,
  and 6.1 says neither view decides which endpoint is right; the check is that the sweep, the only
  Kalshi state used, is not systematically off the depth poll.
- *The zero Tier 1 is an artefact of title-matching and strict model reviewers.* The scope point is
  accepted and stated in sections 1 and 9: the zero is about these 300 pairs and about how the two
  venues write rules, and sport and crypto never entered the list. The strictness point is the
  definition of Tier 1 (identical in every state) and is now a named limitation; relaxing it would be a
  different study with a settlement-divergence risk this one was designed to exclude.
