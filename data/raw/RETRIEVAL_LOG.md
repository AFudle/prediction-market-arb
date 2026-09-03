# Retrieval log

- 2026-09-03T20:41:56+00:00 GET https://api.elections.kalshi.com/trade-api/v2/markets params={'status': 'open', 'limit': 1000, 'mve_filter': 'exclude'} cursor-paginated, 118 pages, 117443 markets -> data/raw/kalshi_markets_20260903.jsonl.gz
- 2026-09-03T21:03:30+00:00 GET https://gamma-api.polymarket.com/markets/keyset params={'active': 'true', 'closed': 'false', 'limit': 100} after_cursor-paginated, 1899 pages, 189861 markets -> data/raw/polymarket_markets_20260903.jsonl.gz
