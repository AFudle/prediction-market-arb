# Probe retrieval log (one page each, to check response shapes)

- 2026-09-03T16:40:38.284818+00:00 GET https://api.elections.kalshi.com/trade-api/v2/markets params={'status': 'open', 'limit': 1000} status=200 bytes=4639143 -> kalshi_markets_page1.json.gz
- 2026-09-03T16:40:38.949201+00:00 GET https://gamma-api.polymarket.com/markets params={'active': 'true', 'closed': 'false', 'limit': 500, 'offset': 0} status=200 bytes=652275 -> polymarket_markets_page1.json.gz
- 2026-09-03T16:41:36.189458+00:00 GET https://api.elections.kalshi.com/trade-api/v2/markets/KXMLBHRR-26SEP031235SFPIT-PITRFLORES43-2/orderbook status=200 bytes=218 -> kalshi_orderbook_probe.json.gz
- 2026-09-03T16:41:36.630376+00:00 GET https://clob.polymarket.com/book params={'token_id': '32338220190071351435772801779725302244575775216413325951443816017994629993401'} status=200 bytes=5927 -> polymarket_book_probe.json.gz
- 2026-09-03T16:41:36.991488+00:00 WS wss://ws-subscriptions-clob.polymarket.com/ws/market subscribe assets_ids=[32338220190071351435772801779725302244575775216413325951443816017994629993401] 20 s smoke test, 1 frames -> polymarket_ws_smoke.jsonl.gz
