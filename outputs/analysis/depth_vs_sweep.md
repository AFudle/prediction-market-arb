# Kalshi sweep vs depth, sampled at the decision grid (post-hoc check, descriptive)

Grid times x tickers with a valid sweep state (at most 10 s old) and a depth state: 2,308,503 over 291 tickers and 7,941 grid times.

| comparison | n | agree | share |
|---|---:|---:|---:|
| best YES bid and ask, prices | 2,308,503 | 2,301,153 | 0.9968 |
| prices and both best sizes | 2,308,503 | 2,284,771 | 0.9897 |
| prices, points where both show a bid | 1,423,599 | 1,416,348 | 0.9949 |
| prices, points where the sweep shows >= $50 at the best on both sides | 250,260 | 249,880 | 0.9985 |
| prices and sizes, sweep >= $50 both sides | 250,260 | 245,526 | 0.9811 |

Per-ticker price agreement: median 1.000, lower quartile 0.999, tickers below 0.5: 0 of 291.

Disagreements, sweep minus depth in cents (bid, ask), most common:

- bid -1.0, ask +0.0: 1,260
- bid +1.0, ask +0.0: 1,070
- bid +0.0, ask +1.0: 520
- bid +0.0, ask -1.0: 384
- bid -2.0, ask +0.0: 307
- bid +0.0, ask +2.0: 150
- bid -1.0, ask -1.0: 124
- bid +2.0, ask +0.0: 119

Where prices agree and both show a bid, sweep best-bid size over depth best-bid size: equal 0.995, sweep larger 0.003, sweep smaller 0.003; median ratio when unequal 1.001.

The change-row comparison in gaps_report.md section 0 is the other view; this one weights every grid time equally. Neither says which endpoint is right when they differ.
