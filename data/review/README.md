# Blind tier review (prereg B, amendment 3)

Reviewers: OpenAI GPT-5.6 via Codex CLI (`codex_NN.md`) and Google Gemini 3.1 Pro via Antigravity CLI (`gemini_NN.md`).
Each saw only `task_NN.md`: the rubric plus pair id, Kalshi title, close time and primary rules,
Polymarket question, end date and description. No prices, sizes, volumes, similarity scores or tapes.
Files here are the reviewer outputs verbatim; `reviews_parsed.jsonl` is the parsed line per pair;
`pairs.csv` in the repo root carries the merged tier (more conservative of the two, order 1 < 2 < 3 < 0;
a pair missing from a reviewer counts as Tier 0).

Pairs reviewed: codex 300, gemini 300, both 300 of 300.
Exact tier agreement: 285 of 300 (95.0%).
Tier 1 versus not agreement: 300 of 300 (100.0%).
Tier distribution: {"codex": {"0": 9, "2": 277, "3": 14}, "gemini": {"0": 8, "2": 292}, "merged": {"0": 9, "2": 277, "3": 14}}
