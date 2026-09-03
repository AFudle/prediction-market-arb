1. **The primary replay is impossible with the fallback Kalshi feed.** A 60-second REST snapshot cannot identify episode starts, sub-minute durations, or fills at 250 ms, 1 s, or 5 s. Carrying the last Kalshi snapshot forward manufactures apparent dislocations and precision. Require Kalshi WebSocket continuity for the primary analysis; otherwise abandon executable-arbitrage claims.

2. **The edge formula is dimensionally wrong.** `e_AB` is called “per contract,” but `f_A(a,q)` and `f_B(n,q)` are fees for all `q` contracts. Either calculate total P&L,
   `q(1-a-n)-F_A(q)-F_B(q)`, or divide total fees by `q`. This error becomes especially material because Kalshi fees are nonlinear after rounding.

3. **The Kalshi fee specification is knowingly unverified and likely misrounded.** The plan uses a 2022 general schedule and rounds every fill to a cent, while the cited current documentation says fee-model output is rounded to $0.000001 and only some account balances align to cents. Series-specific schedules may differ. Exact contemporaneous market fee parameters, account type, aggregation unit, and rounding order must be frozen before analysis. “Conservative” misspecification does not validate a profitability test.

4. **“Filled if the ask at `t0+D` is below the limit” is not a faithful IOC replay.** It ignores queue depletion between observation and arrival, feed latency, matching-engine priority, hidden/in-flight orders, and the ordering of simultaneous market-data events. Conversely, it understates execution when an IOC would sweep several levels up to its limit. Replay the complete depth at arrival, level by level, and label the result “displayed-depth upper bound,” not a fill simulation.

5. **The two legs do not share a defensible clock or delay.** Local receipt time is a valid information clock, but equal `D` for both venues is not: routing, acknowledgement, and matching latency differ. Nor are the legs atomic. Use separately measured or prespecified venue-specific latency distributions and test adverse ordering of the two submissions.

6. **The unwind rule invents liquidity.** Selling the entire filled quantity at the best bid one second later ignores displayed bid size, depth walking, missing bids, order latency, and price changes during execution. It can sharply understate leg-risk losses. The unwind must consume contemporaneous depth after an additional latency; unfilled residuals need a prespecified mark or liquidation horizon.

7. **Polymarket delta QA is wrong.** A legitimate `price_change` can introduce a previously absent level or delete a level by setting its size to zero. “Every delta applies to a known level” will reject valid events. Validate schema, asset ID, nonnegative size, tick conformity, and—where available—book hashes instead.

8. **Periodic Polymarket snapshots do not automatically “re-sync” a live stream.** A REST request races with WebSocket events: applying events received during the request on the wrong side of the snapshot can corrupt the book. Buffer events while fetching, establish a defensible snapshot cutover, validate the resulting book/hash, and discard intervals where ordering cannot be recovered. Reconnects require a fresh snapshot before reuse.

9. **Kalshi sequence handling is missing from the preregistered QA.** The cited feed provides `seq`, yet the plan only splits on wall-clock gaps over five seconds. Lost messages can occur without a five-second silence. Any sequence discontinuity must invalidate the book until a new snapshot; time gaps alone are insufficient.

10. **The book-staleness guard is backwards and post hoc in effect.** Skipping only the five seconds after a resync does not protect the potentially stale interval before that resync. It also conditions results on a future repair event. Exclude the entire interval from the last verified state/sequence through successful resynchronization.

11. **The pair definition is tunable and does not establish identical payoff.** “Logically forced,” “same event,” deadline “within one day,” and differing resolution wording leave substantial discretion. A one-day difference alone can produce different outcomes. Freeze an outcome-state truth table for each pair, exact observation windows, cancellation rules, source hierarchy, timezone, and edge cases. Independent blinded adjudicators should resolve disagreements before price capture.

12. **The change-log does not prevent preregistration drift.** The author explicitly permits amendments to tier definitions and liquidity thresholds during pair review. Logging a data-dependent change does not make it preregistered. Hash and freeze the rubric, thresholds, code, and pair decisions before capturing any price data; amended analyses must be labeled exploratory.

13. **Liquidity eligibility leaks future information.** A pair is declared liquid using whether it maintains depth for half of the completed block. That future path can determine whether an earlier episode enters the sample. Define eligibility from a pre-episode training window, or include every valid episode and treat contemporaneous capacity as part of its outcome.

14. **Episode boundaries are ambiguous and can merge distinct opportunities.** It is unspecified how direction changes, brief positive recrossings, partial fills, overlapping episodes, pair closures, or data gaps are handled. The one-second hysteresis also makes duration partly an artifact of the definition. Freeze a state machine and report raw positive-run duration separately from the imposed cooldown.

15. **B1’s sign-flip test is invalid.** Episode P&Ls are neither independent nor generally symmetric about zero. They cluster by pair and time, share market-wide shocks, and are selected because screen edge was positive. “Episodes are exchangeable” does not justify sign flips; exchangeability and sign symmetry are different assumptions.

16. **No credible permutation scheme is supplied.** Cross-venue labels cannot simply be permuted when venues have different fees, ticks, liquidity, latency, and market populations. Episode signs cannot be permuted after selection on positive quoted edge. A randomization test needs a genuine assignment mechanism or a null transformation demonstrably invariant for the full selection-and-replay pipeline.

17. **The bootstrap does not match the dependence structure.** Arbitrary blocks of three consecutive episodes within a pair do not capture long episodes, clustered bursts, overlapping pairs tied to the same event, or market-wide shocks. Resample coarse time clusters and event families, with pairs nested or multiway clustered. With few independent event families, asymptotics remain weak.

18. **The target estimand is unstable and exposure-weighted without saying so.** “Mean episode P&L” gives a one-second flicker and a long opportunity equal weight, while “total P&L” depends on capture length, duplicate episodes, capital reuse, and overlapping positions. Prespecify whether the estimand is per signal, per contract, per dollar-time, or portfolio return under explicit capital constraints.

19. **B1’s falsifier confuses effect size with significance.** A positive mean with `p ≥ .05` does not falsify positive expected P&L; it may only show low power. Conversely, rejecting a point null does not establish economically meaningful profitability. Test against a prespecified minimum viable edge with a confidence bound.

20. **B2’s logic is malformed.** “Below half” is not falsified only when the ratio is at least 0.5 *and* its interval excludes 0.5; inconclusive data would count as support. Ratios are also unstable when D=0 total is near zero, and paired P&Ls across delays are highly dependent. Test the paired difference `P&L_5s − 0.5·P&L_0` with an appropriate clustered interval.

21. **B3 and B4 lack inferential falsifiers.** Point estimates crossing 5 seconds or 10% ignore uncertainty. B3 duration is censored by gaps and capture boundaries; B4 depends heavily on the invented fill model. Prespecify confidence-bound decision rules and censoring treatment.

22. **B5 is mostly a power statement, not concentration.** “Fewer than half significant after BH” can hold when every pair has the same positive effect but samples are small. BH controls false discovery rate, not the proportion of truly profitable pairs. Model the distribution of pair effects hierarchically and estimate its dispersion and positive-mass proportion.

23. **Multiplicity is otherwise ignored.** Five hypotheses, four delays, three fill assumptions, two directions, multiple tiers, ratios, durations, leg-risk rates, and selected examples create many researcher degrees of freedom. Calling B1 primary helps, but all confirmatory secondary claims need a fixed family and correction or explicit exploratory status.

24. **D=0 profitability is nearly tautological.** Episodes are selected precisely when the calculated after-fee displayed edge is positive. A positive replay at zero delay mostly checks arithmetic; it is not empirical evidence that executable arbitrage exists.

25. **The Kelly analysis is in-sample and economically incoherent.** The same outcomes estimate and evaluate the strategy; episodes overlap, settlement ties up capital, contracts share outcomes, and displayed size is not a bankroll cap. Remove it or evaluate a frozen policy out of sample with settlement-time capital accounting.

26. **The “largest,” “largest loss,” and “median” walkthroughs are outcome-selected.** They are acceptable diagnostics but not representative evidence. Add randomly selected episodes using a committed seed and show all reconstruction failures.

27. **The kill rule conditions the study on realized liquidity and pair count.** Stopping when fewer than 30 liquid pairs appear changes the target population and encourages repeated captures until conditions look favorable. Fix one capture window and report feasibility failure as the result, or preregister one independently scheduled extension.

28. **The claim “riskless dollar” is too strong even for perfect fills.** Resolution-rule divergence, venue default/cancellation treatment, settlement timing, capital lock-up, withdrawal risk, and fees can prevent a guaranteed dollar payoff. The study can measure complementary displayed claims, not establish risklessness without a complete payoff-equivalence audit.

29. **The within-Kalshi crossing assertion needs an exact invariant.** Because Kalshi returns bid-only complementary books, valid consistency is based on the relationship between the highest YES and NO bids, with tick and fee treatment specified. An unexplained “books never cross each other” assertion risks either rejecting genuine crossed states or missing conversion mistakes.

30. **Trade polling is underspecified.** `/markets/trades` is paginated, defaults to 100 records, and includes block trades. Polling once per minute without cursor persistence, deduplication, full pagination, timestamp boundaries, and block-trade treatment can lose or duplicate prints.

### Materially different design

1. Restrict the confirmatory study to a smaller set of payoff-identical pairs adjudicated before capture by two blinded reviewers using explicit state-by-state payoff tables. No “within one day” equivalence.

2. Require continuous WebSocket order books on both venues. Use Kalshi snapshots plus verified `seq` continuity; use Polymarket snapshot/buffer/cutover logic and hash checks where supported. Any unverifiable interval is excluded. No REST-polling substitute for executable claims.

3. Freeze current per-market fee schedules, tick sizes, size units, rounding, and account assumptions before capture. Compute integer-unit cash flows exactly.

4. Define signals at scheduled, exogenous decision times—for example, once every 30 seconds—rather than selecting episode onsets. At each time, use only messages already received locally. This removes onset selection, overlapping episodes, and much episode-boundary discretion.

5. Estimate only a **displayed-depth execution bound**. At prespecified venue-specific arrival times, walk all visible levels up to the submitted limits. Apply a conservative queue haircut fixed in advance. Liquidate orphan legs through visible depth after a prespecified additional latency; mark residual inventory at a harsh fixed rule.

6. Use a frozen latency grid or independently measured latency distributions. Report optimistic, reference, and adverse scenarios as separate estimands, not alternative researcher choices.

7. Define one primary outcome: portfolio cash P&L per exogenous decision time under a fixed capital limit, permitting no overlapping reuse of committed capital and carrying positions through settlement where both legs fill.

8. Split by calendar time. Use an initial pilot solely to validate capture and freeze nuisance parameters; test once on a later untouched window. Estimate uncertainty by resampling coarse time blocks and event families, or report randomization-free cluster-robust intervals if the number of independent clusters is adequate.

9. Primary claim: the lower confidence bound on mean P&L exceeds a prespecified economically meaningful threshold after all fees and conservative execution assumptions. Everything else—duration, pair heterogeneity, delay curves, and Kelly sizing—is exploratory.

10. Publish capture completeness, sequence failures, resync intervals, every excluded decision time, pair payoff tables, and exact integer fee/execution calculations.