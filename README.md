# prediction-market-arb: Kalshi vs Polymarket cross-venue dislocations

A pre-registered order-book study of whether displayed quotes on Kalshi and Polymarket
for contracts on the same question ever left an after-fee gap that could have been taken
at displayed size. The confirmatory question died at the first gate: a blind two-rater
review of the 300 candidate pairs found none whose two contracts resolve identically, so
the pre-specified feasibility stop fired before any price was read. The 24-hour capture
that ran anyway is QA-tested and reported descriptively: two-sided liquidity was rare
(at most 6 of 300 pairs at any one decision time), and the after-fee gaps on the 277
near-identical pairs are reported as a counterfactual, never as P&L. `results.md` has
the write-up; `prereg_B.md` has the rules that produced it, with every amendment dated.

Nothing was traded. Nothing here is a trading recommendation.

## Files

| File | What it is |
|---|---|
| `prereg_B.md` | The preregistration: claim card, definitions, hypotheses, statistics, kill criteria, teardown, and a dated change-log (amendments 1 to 5). Read this first; every table is fixed by it. |
| `review_prereg_B_2026-09-03.md` | Independent review of the preregistration before any data, and amendment 1 that followed. |
| `results.md` | The write-up. Leads with the feasibility stop, then what ran, then the exploratory gap tables with their labels, then limitations and what was not computed. |
| `DECISIONS.md`, `BUGS.md`, `SURPRISES.md` | Running logs: why choices were made, what broke, what was unexpected. |
| `CAPTURE_RUNBOOK.md` | How to run, watch and stop the 24-hour capture. |
| `00_pairs_draft.py` | Pulls both venues' market listings and proposes 300 candidate pairs by title similarity. Output: `pairs_draft.csv`. |
| `01_capture.py` | The async collector: Kalshi public REST (2 s top-of-book sweeps of all 300 tickers, 6 s depth batches, trades) and Polymarket CLOB WebSocket plus periodic REST `/book` snapshots for all 600 tokens. Needs no API key. |
| `02_qa_capture.py` | Rebuilds every book from the tapes, checks it (hash, top-of-book, snapshot agreement), cuts verified blocks, evaluates the kill criteria and the 1(j) liquidity rule. Output: `outputs/qa_report.txt`, `qa_summary.csv`, `qa_blocks.csv`. |
| `03_retro_pull.py` | Retrospective series pull (Kalshi trades and candles, Polymarket price history). Written, not run. |
| `04_grid_series.py` | Replays the tapes once through the unchanged QA module and writes the top-of-book series, sweep list, verified blocks and eligible grid points to `outputs/analysis/`. |
| `05_gaps.py` | The exploratory gap tables (amendment 5): common-outcome counterfactual after-fee gap per pair and decision time, presence at adjacent polls, cluster bootstrap, teardown selections, `gaps_report.md`. |
| `06_teardown.py` | Walks the selected signals by hand from the raw tapes: both venues' books at the decision time, the next valid sweep, fee arithmetic line by line. Output: `outputs/analysis/teardown.md`. |
| `07_depth_vs_sweep.py` | Post-hoc descriptive check: Kalshi's 2 s `/markets` sweep against its 6 s depth poll, sampled at the decision grid. Output: `outputs/analysis/depth_vs_sweep.md`. |
| `books.py`, `fees.py` | Order-book reconstruction for both venues and the two fee formulas, in integer micro-units and `Decimal`. |
| `tests.py`, `test_gaps.py` | Unit tests: books, fee tables and QA batch handling (`python tests.py`); fee arithmetic, state gating, run counting, cluster bootstrap and report rules of 05 (`python test_gaps.py`). |
| `pairs_draft.csv` | The 300 candidates as drafted on 3 September 2026 (frozen; this is what the capture ran on). |
| `pairs.csv` | The same 300 pairs with the merged blind-review tier (amendment 3): 0 Tier 1, 277 Tier 2, 14 Tier 3, 9 Tier 0. The cohort for every table. |
| `pairs_exploratory_full_rules.csv` | Exploratory re-review with both rules fields (amendment 4). Also 0 Tier 1. Not used for prices. |
| `data/review/` | Both reviewers' outputs verbatim, the packets they saw, the parsed lines, and a README with the agreement numbers. |
| `data/raw/docs/`, `data/raw/probe_20260903/` | Venue documentation and fee schedules as retrieved on 3 September 2026, and the one-page API probes. |
| `install_capture_task.ps1` | Registers the Windows scheduled task that ran the capture. |

Not in git (see `.gitignore`): the raw tapes under `data/raw/capture/` (2.3 GB Kalshi, 1.2 GB
Polymarket, gzipped JSON lines, one file per venue per UTC hour, plus the market objects), the
smoke tape, the 05 test fixture built from it (`data/raw/capture_fixture05/`), the two market
listings the draft was built from, and the large derived quote series under `outputs/analysis/`.
They stay on the capture machine because of Kalshi's data terms (`data/raw/docs/VENUE_CITATIONS.md`);
the small result tables and reports under `outputs/analysis/` are committed.

## Replicating the study

Python 3.14 with `pip install -r requirements.txt`. No accounts and no API keys are needed:
the capture uses Kalshi's public endpoints and Polymarket's public CLOB. Read `prereg_B.md`
before running anything, and if you change a rule, add a dated amendment to its change-log
before the number that depends on it exists. That discipline is the point of the project.

1. **Draft the pairs.**
   `python 00_pairs_draft.py`
   pulls both listings into `data/raw/<venue>_markets_<date>.jsonl.gz` and writes
   `pairs_draft.csv`. The draft that ran on 3 September (script at commit `4c3d69c`) scored
   titles only and omitted Kalshi's `rules_secondary` field; both are fixed now, so a fresh run
   gives a different, better list. The frozen list this study used is the committed
   `pairs_draft.csv`.
2. **Blind tier review.** Build one packet per 30 pairs in the `data/review/task_NN.md` format
   (rubric, pair id, both titles, close dates, both rules texts; no prices or sizes), send each
   to two reviewers from different model families who see nothing else, parse the tier lines,
   merge to the more conservative tier, and write `pairs.csv`. `data/review/README.md` gives the
   procedure and the agreement statistics of the run that produced this repo's `pairs.csv`.
   Kill criterion 1 needs 30 eligible Tier 1 pairs, so if the review returns no Tier 1 the study
   stops here as a feasibility failure, which is what happened.
3. **Capture.** `CAPTURE_RUNBOOK.md`. A ten-minute smoke test first:
   `python 01_capture.py --pairs pairs_draft.csv --hours 0.1`
   then the real run, either directly with `--hours 24` or through the scheduled task from
   `install_capture_task.ps1`. The first two hours are the pilot (1(h)); nothing after the pilot
   may be looked at before the QA. Tapes land in `data/raw/capture/`.
4. **QA and kill criteria.**
   `python 02_qa_capture.py`
   writes `outputs/qa_report.txt` (kill criteria, eligibility counts, block-end reasons) and the
   block and summary CSVs. Read `BUGS.md` alongside it: every capture gap is listed there.
5. **Top-of-book series.**
   `python 04_grid_series.py`
   replays both tapes through the QA module (about an hour) and writes `outputs/analysis/`.
6. **Gap tables.**
   `python 05_gaps.py --market-objects data/raw/capture/market_objects_<run>.json.gz`
   writes `gaps_report.md`, `per_pair.csv`, `runs.csv`, `bootstrap.json`, `signals.csv.gz`,
   `grid_points.csv.gz` and `teardown_signals.json` in `outputs/analysis/`. `--selftest` runs its
   built-in checks, including the hand-computed fee example.
7. **Teardown.**
   `python 06_teardown.py`
   writes `outputs/analysis/teardown.md` from the raw tapes. Then
   `python 07_depth_vs_sweep.py`
   writes the grid-sampled sweep-versus-depth check to `outputs/analysis/depth_vs_sweep.md`.
8. **Tests.** `python tests.py`, `python test_gaps.py` and `python 05_gaps.py --selftest` should all
   pass before any number is quoted.
9. **Write-up.** Follow the shape of `results.md`: the confirmatory result first, then the
   exploratory tables with their labels, then every exclusion and everything not computed.

To replicate on a different day, expect the pair list, the eligibility counts and every
exploratory number to differ; the procedure and the pre-specified gates are what replicate.
