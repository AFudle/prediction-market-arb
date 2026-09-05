# Teardown of the selected signals (EXPLORATORY; prereg B teardown section, amendment 5(h))

Selections from `teardown_signals.json` (05_gaps.py), books rebuilt from the raw tapes by `06_teardown.py`. Prices in dollars, sizes in contracts. The two contracts of each pair do not settle identically: every gap is the counterfactual under common resolution, never P&L, and nothing was executed. Whether the gap was present at the next valid poll is stated per signal; the adjacency counts in gaps_report.md are the authority for that statistic.

## largest_cf_gap (pool: eligible): pair P029, tier 2
Kalshi `KXSURREYMAYOR-26OCT17-BLOC`; Polymarket YES `869848563093...`, NO `206015072973...`.  
Decision time t0 = 2026-09-04 12:21:20.000 UTC (grid point 1788524480000000000); eligible under 1(j): 1.  
The two contracts do not settle identically. Every dollar figure below is the counterfactual gap if they did, not P&L; nothing was executed.

### Kalshi, the 2 s sweep 05 used
Sweep received 2026-09-04 12:21:18.812 UTC, HTTP 200, 300 of 300 markets, round trip 471 ms, valid: True.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 717.15, NO bid 0.6400, NO ask 0.6500.  
Agrees with the state in teardown_signals.json (YES bid 0.3500, YES ask 0.3600): True.  

### Kalshi, last 6 s depth poll at or before t0
Received 2026-09-04 12:21:16.188 UTC, 3.8 s before t0.  
| YES bid | size | NO bid | size | implied YES ask (1 - NO bid) |
|---|---|---|---|---|
| 0.3500 | 934.38 | 0.6400 | 717.15 | 0.3600 |
| 0.3000 | 525.00 | 0.6300 | 50.00 | 0.3700 |
| 0.0300 | 48.00 | 0.6200 | 1000.00 | 0.3800 |
| 0.0200 | 200.00 | 0.5900 | 200.00 | 0.4100 |
| 0.0100 | 2105.00 | 0.0800 | 251.00 | 0.9200 |

Depth top vs sweep: YES bid 0.3500 vs 0.3500; YES ask 0.3600 vs 0.3600.  

### Polymarket YES token at t0
Seeded from REST /book reply received 2026-09-04 12:19:31.831 UTC (108.2 s before), then 24 stream events for this token up to t0.  
| YES bid | size | YES ask | size |
|---|---|---|---|
| 0.3100 | 191.18 | 0.3200 | 370.41 |
| 0.2900 | 121.25 | 0.3300 | 74.37 |
| 0.2800 | 20.00 | 0.3400 | 45.60 |
| 0.1100 | 20.00 | 0.3700 | 6.50 |
| 0.1000 | 21.00 | 0.3800 | 180.00 |

### Polymarket NO token at t0
Seeded from REST /book reply received 2026-09-04 12:20:48.537 UTC (31.5 s before), then 4 stream events for this token up to t0.  
| NO bid | size | NO ask | size |
|---|---|---|---|
| 0.6800 | 370.41 | 0.6900 | 191.18 |
| 0.6700 | 74.37 | 0.7100 | 121.25 |
| 0.6600 | 45.60 | 0.7200 | 20.00 |
| 0.6300 | 6.50 | 0.8900 | 20.00 |
| 0.6200 | 180.00 | 0.9000 | 21.00 |

Rebuilt tops: YES bid 0.3100, YES ask 0.3200, NO ask 0.6900; 05 recorded YES bid 0.3100, YES ask 0.3200, NO ask 0.6900.  
Mirror check (NO ask == 1 - YES bid) at t0: True.  

### Fee arithmetic (1(f), 1(l)) for the direction 05 chose
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 370.41 contracts
- gross = 370.41 x (1 - 0.32 - 0.65) = 370.41 x 0.03 = $11.1123
- F_Kalshi = ceil_1e-6(0.07 x 370.41 x 0.65 x 0.35) = $5.898780 (cent rounding: $5.90)
- F_Polymarket = ceil_1e-6(370.41 x 0.04 x 0.32 x 0.68) = $3.224049
- cf gap = 11.1123 - 5.898780 - 3.224049 = $1.989471 (cent rounding: $1.988251)
- cost = 370.41 x (0.32 + 0.65) + 5.898780 + 3.224049 = $368.420529; cf gap per dollar = 0.005400
- 05 recorded cf gap $1.989471; recomputed here $1.989471: agree.

### The next valid 2 s sweep after t0
Received 2026-09-04 12:21:20.845 UTC, 0.8 s after t0.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 717.15.  
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 370.41 contracts
- gross = 370.41 x (1 - 0.32 - 0.65) = 370.41 x 0.03 = $11.1123
- F_Kalshi = ceil_1e-6(0.07 x 370.41 x 0.65 x 0.35) = $5.898780 (cent rounding: $5.90)
- F_Polymarket = ceil_1e-6(370.41 x 0.04 x 0.32 x 0.68) = $3.224049
- cf gap = 11.1123 - 5.898780 - 3.224049 = $1.989471 (cent rounding: $1.988251)
- cost = 370.41 x (0.32 + 0.65) + 5.898780 + 3.224049 = $368.420529; cf gap per dollar = 0.005400
- Present at both polls (cf gap > 0 at t0 and at the next valid sweep): True. Continuity between the two polls is unknown.

### Reconstruction failures
- none

## median_cf_gap (pool: eligible): pair P029, tier 2
Kalshi `KXSURREYMAYOR-26OCT17-BLOC`; Polymarket YES `869848563093...`, NO `206015072973...`.  
Decision time t0 = 2026-09-04 12:03:00.000 UTC (grid point 1788523380000000000); eligible under 1(j): 1.  
The two contracts do not settle identically. Every dollar figure below is the counterfactual gap if they did, not P&L; nothing was executed.

### Kalshi, the 2 s sweep 05 used
Sweep received 2026-09-04 12:02:59.474 UTC, HTTP 200, 300 of 300 markets, round trip 400 ms, valid: True.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 717.15, NO bid 0.6400, NO ask 0.6500.  
Agrees with the state in teardown_signals.json (YES bid 0.3500, YES ask 0.3600): True.  

### Kalshi, last 6 s depth poll at or before t0
Received 2026-09-04 12:02:56.916 UTC, 3.1 s before t0.  
| YES bid | size | NO bid | size | implied YES ask (1 - NO bid) |
|---|---|---|---|---|
| 0.3500 | 934.38 | 0.6400 | 717.15 | 0.3600 |
| 0.3000 | 525.00 | 0.6300 | 50.00 | 0.3700 |
| 0.0300 | 48.00 | 0.6200 | 1000.00 | 0.3800 |
| 0.0200 | 200.00 | 0.5900 | 200.00 | 0.4100 |
| 0.0100 | 2105.00 | 0.0800 | 251.00 | 0.9200 |

Depth top vs sweep: YES bid 0.3500 vs 0.3500; YES ask 0.3600 vs 0.3600.  

### Polymarket YES token at t0
Seeded from REST /book reply received 2026-09-04 12:01:05.347 UTC (114.7 s before), then 20 stream events for this token up to t0.  
| YES bid | size | YES ask | size |
|---|---|---|---|
| 0.3100 | 171.18 | 0.3200 | 350.41 |
| 0.2900 | 121.25 | 0.3300 | 94.97 |
| 0.2800 | 20.00 | 0.3400 | 20.00 |
| 0.1100 | 20.00 | 0.3700 | 6.50 |
| 0.0400 | 7.99 | 0.3800 | 180.00 |

### Polymarket NO token at t0
Seeded from REST /book reply received 2026-09-04 12:02:24.002 UTC (36.0 s before), then 4 stream events for this token up to t0.  
| NO bid | size | NO ask | size |
|---|---|---|---|
| 0.6800 | 350.41 | 0.6900 | 171.18 |
| 0.6700 | 94.97 | 0.7100 | 121.25 |
| 0.6600 | 20.00 | 0.7200 | 20.00 |
| 0.6300 | 6.50 | 0.8900 | 20.00 |
| 0.6200 | 180.00 | 0.9600 | 7.99 |

Rebuilt tops: YES bid 0.3100, YES ask 0.3200, NO ask 0.6900; 05 recorded YES bid 0.3100, YES ask 0.3200, NO ask 0.6900.  
Mirror check (NO ask == 1 - YES bid) at t0: True.  

### Fee arithmetic (1(f), 1(l)) for the direction 05 chose
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 350.41 contracts
- gross = 350.41 x (1 - 0.32 - 0.65) = 350.41 x 0.03 = $10.5123
- F_Kalshi = ceil_1e-6(0.07 x 350.41 x 0.65 x 0.35) = $5.580280 (cent rounding: $5.59)
- F_Polymarket = ceil_1e-6(350.41 x 0.04 x 0.32 x 0.68) = $3.049969
- cf gap = 10.5123 - 5.580280 - 3.049969 = $1.882051 (cent rounding: $1.872331)
- cost = 350.41 x (0.32 + 0.65) + 5.580280 + 3.049969 = $348.527949; cf gap per dollar = 0.005400
- 05 recorded cf gap $1.882051; recomputed here $1.882051: agree.

### The next valid 2 s sweep after t0
Received 2026-09-04 12:03:01.519 UTC, 1.5 s after t0.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 717.15.  
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 350.41 contracts
- gross = 350.41 x (1 - 0.32 - 0.65) = 350.41 x 0.03 = $10.5123
- F_Kalshi = ceil_1e-6(0.07 x 350.41 x 0.65 x 0.35) = $5.580280 (cent rounding: $5.59)
- F_Polymarket = ceil_1e-6(350.41 x 0.04 x 0.32 x 0.68) = $3.049969
- cf gap = 10.5123 - 5.580280 - 3.049969 = $1.882051 (cent rounding: $1.872331)
- cost = 350.41 x (0.32 + 0.65) + 5.580280 + 3.049969 = $348.527949; cf gap per dollar = 0.005400
- Present at both polls (cf gap > 0 at t0 and at the next valid sweep): True. Continuity between the two polls is unknown.

### Reconstruction failures
- none

## random_1 (pool: eligible): pair P029, tier 2
Kalshi `KXSURREYMAYOR-26OCT17-BLOC`; Polymarket YES `869848563093...`, NO `206015072973...`.  
Decision time t0 = 2026-09-04 08:10:30.000 UTC (grid point 1788509430000000000); eligible under 1(j): 1.  
The two contracts do not settle identically. Every dollar figure below is the counterfactual gap if they did, not P&L; nothing was executed.

### Kalshi, the 2 s sweep 05 used
Sweep received 2026-09-04 08:10:29.671 UTC, HTTP 200, 300 of 300 markets, round trip 432 ms, valid: True.  
Displayed: YES bid 0.3500 x 2078.57, YES ask 0.3700 x 2603.77, NO bid 0.6300, NO ask 0.6500.  
Agrees with the state in teardown_signals.json (YES bid 0.3500, YES ask 0.3700): True.  

### Kalshi, last 6 s depth poll at or before t0
Received 2026-09-04 08:10:26.695 UTC, 3.3 s before t0.  
| YES bid | size | NO bid | size | implied YES ask (1 - NO bid) |
|---|---|---|---|---|
| 0.3500 | 2078.57 | 0.6300 | 2603.77 | 0.3700 |
| 0.3000 | 525.00 | 0.6200 | 1000.00 | 0.3800 |
| 0.1000 | 51.00 | 0.5900 | 200.00 | 0.4100 |
| 0.0900 | 1478.00 | 0.0800 | 251.00 | 0.9200 |
| 0.0800 | 200.00 | 0.0700 | 5000.00 | 0.9300 |

Depth top vs sweep: YES bid 0.3500 vs 0.3500; YES ask 0.3700 vs 0.3700.  

### Polymarket YES token at t0
Seeded from REST /book reply received 2026-09-04 08:08:38.473 UTC (111.5 s before), then 24 stream events for this token up to t0.  
| YES bid | size | YES ask | size |
|---|---|---|---|
| 0.3100 | 173.18 | 0.3200 | 279.06 |
| 0.2900 | 121.25 | 0.3300 | 97.37 |
| 0.2800 | 20.00 | 0.3400 | 20.00 |
| 0.1100 | 20.00 | 0.3800 | 180.00 |
| 0.0400 | 7.99 | 0.5100 | 99.10 |

### Polymarket NO token at t0
Seeded from REST /book reply received 2026-09-04 08:09:54.043 UTC (36.0 s before), then 12 stream events for this token up to t0.  
| NO bid | size | NO ask | size |
|---|---|---|---|
| 0.6800 | 279.06 | 0.6900 | 173.18 |
| 0.6700 | 97.37 | 0.7100 | 121.25 |
| 0.6600 | 20.00 | 0.7200 | 20.00 |
| 0.6200 | 180.00 | 0.8900 | 20.00 |
| 0.4900 | 99.10 | 0.9600 | 7.99 |

Rebuilt tops: YES bid 0.3100, YES ask 0.3200, NO ask 0.6900; 05 recorded YES bid 0.3100, YES ask 0.3200, NO ask 0.6900.  
Mirror check (NO ask == 1 - YES bid) at t0: True.  

### Fee arithmetic (1(f), 1(l)) for the direction 05 chose
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 279.06 contracts
- gross = 279.06 x (1 - 0.32 - 0.65) = 279.06 x 0.03 = $8.3718
- F_Kalshi = ceil_1e-6(0.07 x 279.06 x 0.65 x 0.35) = $4.444031 (cent rounding: $4.45)
- F_Polymarket = ceil_1e-6(279.06 x 0.04 x 0.32 x 0.68) = $2.428939
- cf gap = 8.3718 - 4.444031 - 2.428939 = $1.498830 (cent rounding: $1.492861)
- cost = 279.06 x (0.32 + 0.65) + 4.444031 + 2.428939 = $277.561170; cf gap per dollar = 0.005400
- 05 recorded cf gap $1.498830; recomputed here $1.498830: agree.

### The next valid 2 s sweep after t0
Received 2026-09-04 08:10:31.793 UTC, 1.8 s after t0.  
Displayed: YES bid 0.3500 x 2078.57, YES ask 0.3700 x 2603.77.  
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 279.06 contracts
- gross = 279.06 x (1 - 0.32 - 0.65) = 279.06 x 0.03 = $8.3718
- F_Kalshi = ceil_1e-6(0.07 x 279.06 x 0.65 x 0.35) = $4.444031 (cent rounding: $4.45)
- F_Polymarket = ceil_1e-6(279.06 x 0.04 x 0.32 x 0.68) = $2.428939
- cf gap = 8.3718 - 4.444031 - 2.428939 = $1.498830 (cent rounding: $1.492861)
- cost = 279.06 x (0.32 + 0.65) + 4.444031 + 2.428939 = $277.561170; cf gap per dollar = 0.005400
- Present at both polls (cf gap > 0 at t0 and at the next valid sweep): True. Continuity between the two polls is unknown.

### Reconstruction failures
- none

## random_2 (pool: eligible): pair P029, tier 2
Kalshi `KXSURREYMAYOR-26OCT17-BLOC`; Polymarket YES `869848563093...`, NO `206015072973...`.  
Decision time t0 = 2026-09-04 15:37:00.000 UTC (grid point 1788536220000000000); eligible under 1(j): 1.  
The two contracts do not settle identically. Every dollar figure below is the counterfactual gap if they did, not P&L; nothing was executed.

### Kalshi, the 2 s sweep 05 used
Sweep received 2026-09-04 15:36:59.532 UTC, HTTP 200, 300 of 300 markets, round trip 403 ms, valid: True.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 681.15, NO bid 0.6400, NO ask 0.6500.  
Agrees with the state in teardown_signals.json (YES bid 0.3500, YES ask 0.3600): True.  

### Kalshi, last 6 s depth poll at or before t0
Received 2026-09-04 15:36:55.952 UTC, 4.0 s before t0.  
| YES bid | size | NO bid | size | implied YES ask (1 - NO bid) |
|---|---|---|---|---|
| 0.3500 | 934.38 | 0.6400 | 681.15 | 0.3600 |
| 0.3000 | 525.00 | 0.6300 | 50.00 | 0.3700 |
| 0.0800 | 54.00 | 0.6200 | 1000.00 | 0.3800 |
| 0.0700 | 200.00 | 0.5900 | 200.00 | 0.4100 |
| 0.0600 | 1946.00 | 0.1300 | 46.00 | 0.8700 |

Depth top vs sweep: YES bid 0.3500 vs 0.3500; YES ask 0.3600 vs 0.3600.  

### Polymarket YES token at t0
Seeded from REST /book reply received 2026-09-04 15:34:14.155 UTC (165.8 s before), then 0 stream events for this token up to t0.  
| YES bid | size | YES ask | size |
|---|---|---|---|
| 0.3100 | 171.18 | 0.3200 | 360.41 |
| 0.2900 | 121.25 | 0.3300 | 94.37 |
| 0.2800 | 20.00 | 0.3400 | 20.00 |
| 0.1200 | 10.00 | 0.3700 | 6.50 |
| 0.1100 | 20.00 | 0.3800 | 180.00 |

### Polymarket NO token at t0
Seeded from REST /book reply received 2026-09-04 15:35:30.893 UTC (89.1 s before), then 0 stream events for this token up to t0.  
| NO bid | size | NO ask | size |
|---|---|---|---|
| 0.6800 | 360.41 | 0.6900 | 171.18 |
| 0.6700 | 94.37 | 0.7100 | 121.25 |
| 0.6600 | 20.00 | 0.7200 | 20.00 |
| 0.6300 | 6.50 | 0.8800 | 10.00 |
| 0.6200 | 180.00 | 0.8900 | 20.00 |

Rebuilt tops: YES bid 0.3100, YES ask 0.3200, NO ask 0.6900; 05 recorded YES bid 0.3100, YES ask 0.3200, NO ask 0.6900.  
Mirror check (NO ask == 1 - YES bid) at t0: True.  

### Fee arithmetic (1(f), 1(l)) for the direction 05 chose
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 360.41 contracts
- gross = 360.41 x (1 - 0.32 - 0.65) = 360.41 x 0.03 = $10.8123
- F_Kalshi = ceil_1e-6(0.07 x 360.41 x 0.65 x 0.35) = $5.739530 (cent rounding: $5.74)
- F_Polymarket = ceil_1e-6(360.41 x 0.04 x 0.32 x 0.68) = $3.137009
- cf gap = 10.8123 - 5.739530 - 3.137009 = $1.935761 (cent rounding: $1.935291)
- cost = 360.41 x (0.32 + 0.65) + 5.739530 + 3.137009 = $358.474239; cf gap per dollar = 0.005400
- 05 recorded cf gap $1.935761; recomputed here $1.935761: agree.

### The next valid 2 s sweep after t0
Received 2026-09-04 15:37:01.876 UTC, 1.9 s after t0.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 681.15.  
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 360.41 contracts
- gross = 360.41 x (1 - 0.32 - 0.65) = 360.41 x 0.03 = $10.8123
- F_Kalshi = ceil_1e-6(0.07 x 360.41 x 0.65 x 0.35) = $5.739530 (cent rounding: $5.74)
- F_Polymarket = ceil_1e-6(360.41 x 0.04 x 0.32 x 0.68) = $3.137009
- cf gap = 10.8123 - 5.739530 - 3.137009 = $1.935761 (cent rounding: $1.935291)
- cost = 360.41 x (0.32 + 0.65) + 5.739530 + 3.137009 = $358.474239; cf gap per dollar = 0.005400
- Present at both polls (cf gap > 0 at t0 and at the next valid sweep): True. Continuity between the two polls is unknown.

### Reconstruction failures
- none

## random_3 (pool: eligible): pair P029, tier 2
Kalshi `KXSURREYMAYOR-26OCT17-BLOC`; Polymarket YES `869848563093...`, NO `206015072973...`.  
Decision time t0 = 2026-09-04 12:03:20.000 UTC (grid point 1788523400000000000); eligible under 1(j): 1.  
The two contracts do not settle identically. Every dollar figure below is the counterfactual gap if they did, not P&L; nothing was executed.

### Kalshi, the 2 s sweep 05 used
Sweep received 2026-09-04 12:03:19.601 UTC, HTTP 200, 300 of 300 markets, round trip 473 ms, valid: True.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 717.15, NO bid 0.6400, NO ask 0.6500.  
Agrees with the state in teardown_signals.json (YES bid 0.3500, YES ask 0.3600): True.  

### Kalshi, last 6 s depth poll at or before t0
Received 2026-09-04 12:03:15.202 UTC, 4.8 s before t0.  
| YES bid | size | NO bid | size | implied YES ask (1 - NO bid) |
|---|---|---|---|---|
| 0.3500 | 934.38 | 0.6400 | 717.15 | 0.3600 |
| 0.3000 | 525.00 | 0.6300 | 50.00 | 0.3700 |
| 0.0300 | 48.00 | 0.6200 | 1000.00 | 0.3800 |
| 0.0200 | 200.00 | 0.5900 | 200.00 | 0.4100 |
| 0.0100 | 2105.00 | 0.0800 | 251.00 | 0.9200 |

Depth top vs sweep: YES bid 0.3500 vs 0.3500; YES ask 0.3600 vs 0.3600.  

### Polymarket YES token at t0
Seeded from REST /book reply received 2026-09-04 12:01:05.347 UTC (134.7 s before), then 20 stream events for this token up to t0.  
| YES bid | size | YES ask | size |
|---|---|---|---|
| 0.3100 | 171.18 | 0.3200 | 350.41 |
| 0.2900 | 121.25 | 0.3300 | 94.97 |
| 0.2800 | 20.00 | 0.3400 | 20.00 |
| 0.1100 | 20.00 | 0.3700 | 6.50 |
| 0.0400 | 7.99 | 0.3800 | 180.00 |

### Polymarket NO token at t0
Seeded from REST /book reply received 2026-09-04 12:02:24.002 UTC (56.0 s before), then 4 stream events for this token up to t0.  
| NO bid | size | NO ask | size |
|---|---|---|---|
| 0.6800 | 350.41 | 0.6900 | 171.18 |
| 0.6700 | 94.97 | 0.7100 | 121.25 |
| 0.6600 | 20.00 | 0.7200 | 20.00 |
| 0.6300 | 6.50 | 0.8900 | 20.00 |
| 0.6200 | 180.00 | 0.9600 | 7.99 |

Rebuilt tops: YES bid 0.3100, YES ask 0.3200, NO ask 0.6900; 05 recorded YES bid 0.3100, YES ask 0.3200, NO ask 0.6900.  
Mirror check (NO ask == 1 - YES bid) at t0: True.  

### Fee arithmetic (1(f), 1(l)) for the direction 05 chose
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 350.41 contracts
- gross = 350.41 x (1 - 0.32 - 0.65) = 350.41 x 0.03 = $10.5123
- F_Kalshi = ceil_1e-6(0.07 x 350.41 x 0.65 x 0.35) = $5.580280 (cent rounding: $5.59)
- F_Polymarket = ceil_1e-6(350.41 x 0.04 x 0.32 x 0.68) = $3.049969
- cf gap = 10.5123 - 5.580280 - 3.049969 = $1.882051 (cent rounding: $1.872331)
- cost = 350.41 x (0.32 + 0.65) + 5.580280 + 3.049969 = $348.527949; cf gap per dollar = 0.005400
- 05 recorded cf gap $1.882051; recomputed here $1.882051: agree.

### The next valid 2 s sweep after t0
Received 2026-09-04 12:03:21.543 UTC, 1.5 s after t0.  
Displayed: YES bid 0.3500 x 934.38, YES ask 0.3600 x 717.15.  
- direction PK: buy YES on polymarket at 0.32 and NO on kalshi at 0.65; q = 350.41 contracts
- gross = 350.41 x (1 - 0.32 - 0.65) = 350.41 x 0.03 = $10.5123
- F_Kalshi = ceil_1e-6(0.07 x 350.41 x 0.65 x 0.35) = $5.580280 (cent rounding: $5.59)
- F_Polymarket = ceil_1e-6(350.41 x 0.04 x 0.32 x 0.68) = $3.049969
- cf gap = 10.5123 - 5.580280 - 3.049969 = $1.882051 (cent rounding: $1.872331)
- cost = 350.41 x (0.32 + 0.65) + 5.580280 + 3.049969 = $348.527949; cf gap per dollar = 0.005400
- Present at both polls (cf gap > 0 at t0 and at the next valid sweep): True. Continuity between the two polls is unknown.

### Reconstruction failures
- none

## largest_loss_D1s
not defined: no replay at D = 1 s exists for a polled Kalshi book (amendment 2(b))
