# Exploratory re-review with the full Kalshi rules (prereg B, amendment 4)

EXPLORATORY. Run after the confirmatory review's outcome was known. It cannot revive the
confirmatory endpoint; kill criterion 1 stands on `../reviews_parsed.jsonl` and `pairs.csv`.

Same two reviewers, same rubric, same fields, plus `kalshi_rules_secondary` from the captured
market objects (non-empty for 206 of 300 pairs; the frozen draft omitted the field). Still no
prices, sizes, volumes, similarity scores or tapes. Merge: more conservative tier, order 1 < 2 < 3 < 0.
Output: `pairs_exploratory_full_rules.csv` in the repo root.

Pairs reviewed: codex 300, gemini 300, both 300 of 300.
Exact tier agreement: 295 of 300 (98.3%).
Tier 1 versus not agreement: 300 of 300 (100.0%).
Tier distribution: {"codex": {"0": 9, "2": 287, "3": 4}, "gemini": {"0": 8, "2": 292}, "merged": {"0": 9, "2": 287, "3": 4}}
Confirmatory tier -> full-rules tier (count): {"0->0": 9, "2->2": 274, "2->3": 3, "3->2": 13, "3->3": 1}
