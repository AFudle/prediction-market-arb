# Venue facts used by the replay, with sources

Everything the capture and the analysis assume about the two venues, quoted from the pages
saved in this directory. Retrieval date for all pages: 2026-09-03 (UTC). Docs pages were
fetched as the Markdown variant that Mintlify serves when `.md` is appended to the URL; the
two Kalshi PDFs were fetched with curl and decoded from their glyph ids (`*_extract.txt`).

## Kalshi

Base URLs (`kalshi_docs_getting_started_api_environments`): production REST
`https://external-api.kalshi.com/trade-api/v2` (also `https://api.elections.kalshi.com/trade-api/v2`),
production WebSocket `wss://external-api-ws.kalshi.com/trade-api/ws/v2`. "Despite the
`elections` subdomain, the production Trade API provides access to all Kalshi markets."

Order book (`kalshi_docs_getting_started_orderbook_responses`,
`kalshi_docs_api-reference_market_get-market-orderbook`): `GET /markets/{ticker}/orderbook`.
"No authentication is required for this endpoint." The OpenAPI block on the endpoint page
lists `security: []`. The response is `orderbook_fp` with `yes_dollars` and `no_dollars`,
each a list of `[price_dollars, count_fp]` strings, "sorted by price in ascending order",
"The highest bid (best bid) is the last element in each array". Only bids are returned:
"A YES BID at price X is equivalent to a NO ASK at price ($1.00 - X)". So the best YES ask
is 1 minus the best NO bid, and the same for NO. The analysis reconstructs asks that way and
`02_qa_capture.py` asserts the two implied books never cross.

Trades (`kalshi_docs_api-reference_market_get-trades`): `GET /markets/trades`, "Use the
'limit' parameter to control page size (1-1000, defaults to 100)", cursor pagination,
`min_ts` and `max_ts` filters, block trades flagged by `is_block_trade`.

Candlesticks (`kalshi_docs_api-reference_market_get-market-candlesticks`): "Time period
length of each candlestick in minutes. Valid values: 1 (1 minute), 60 (1 hour), 1440 (1 day)."

Historical cutoff (`kalshi_docs_getting_started_historical_data`): "The target window for
live data is 3 months." Trades older than the `trades_created_ts` cutoff from
`GET /historical/cutoff` "are only available via `GET /historical/trades`"; settled markets
older than `market_settled_ts` only via `GET /historical/markets`. The retrospective
fallback queries the cutoff first and routes accordingly.

WebSocket (`kalshi_docs_websockets_websocket-connection`,
`kalshi_docs_websockets_orderbook-updates`): "Authentication is required to establish the
connection; include API key headers during the WebSocket handshake. Some channels carry
only public market data, but the connection itself still requires authentication." The
`orderbook_delta` channel "Sends `orderbook_snapshot` first, then incremental
`orderbook_delta` updates" with a `seq` field "that should be checked if you want to
guarantee you received all the messages". The collector therefore needs an API key that
Anas creates himself; without one the REST poll below is the only Kalshi source.

Rate limits (`kalshi_docs_getting_started_rate_limits`): "Every authenticated request costs
tokens." Default cost 10 tokens; Basic tier 200 Read tokens per second, so 20 reads per
second sustained. A limited request "returns `429 Too Many Requests`"; "429 responses do
not currently include `Retry-After` or `X-RateLimit-*` headers"; "Apply exponential backoff
on 429." Limits for unauthenticated requests are not documented on that page. The REST
poll runs one book request per market per 60 s plus one trades page per 60 s, orders of
magnitude below the Basic budget, and backs off on any 429.

Fee formula (`kalshi-fee-schedule-cftc-2022_extract.txt`, the fee schedule Kalshi filed with
the CFTC, 12 September 2022): "Trading fees are only charged for orders that are
immediately matched with orders sitting on the orderbook. Trading fees are not charged for
orders placed that are not immediately matched and are instead left as resting orders on
the orderbook." "fees = round up (0.07 x C x P x (1-P))", "P = the price of a contract in
dollars (50 cents is 0.5)", "C = the number of contracts being traded", "round up = rounds
to the next cent". "There is no settlement fee." The live fee page on kalshi.com is
rendered client-side and could not be captured as text; the 2022 filing is the citable
source and the replay uses its general formula. Series-specific multipliers or maker fees
that may exist today are a known gap, logged in DECISIONS.md.

Fee rounding (`kalshi_docs_getting_started_fee_rounding`): "Trade fee: Fee from the fee
model, rounded up to the nearest $0.000001"; non-direct member balances "are aligned to
$0.01". The replay rounds the per-fill fee up to the cent, which is the conservative end.

Data terms (`kalshi-data-terms-of-service_extract.txt`, "KALSHI DATA TERMS OF USE"):
"You may access content only for your personal use for non-commercial purposes.
Non-commercial use does not include the use of Kalshi Data without prior written consent
from Kalshi in connection with: (1) the development of any software program, including,
but not limited to, training a machine learning or artificial intelligence system; or (2)
providing archived or cached data sets containing Kalshi Data to another person or
entity." The prohibited-uses clause bars "collecting, copying, reproducing, downloading
(other than to view only where a link is provided) ... scraping, compiling ... in relation
to any Kalshi Data" without written authorization. The terms define Kalshi Data as content
on the kalshi.com website. The Trade API is a separately documented interface with public
endpoints, and I found no separate API terms page. Consequences adopted here: the capture
stays on this machine, raw tapes are never redistributed, the repo stays private, and the
question of whether the study itself needs written consent is put to Anas in the report
before any capture runs.

## Polymarket

Base URLs (`polymarket_docs_getting-started_api`): Gamma `https://gamma-api.polymarket.com`,
CLOB `https://clob.polymarket.com`, Data `https://data-api.polymarket.com`; market channel
WebSocket `wss://ws-subscriptions-clob.polymarket.com/ws/market` ("Follow public order
book, price, and market lifecycle updates"). "Public market data is available without
credentials."

Fees (`polymarket_docs_trading_fees`): "fee = C x feeRate x p x (1 - p)" with C shares and
p price; "Makers are never charged fees. Only takers pay fees." Taker fee rate by category:
Crypto 0.07, Sports 0.05, Finance 0.04, Politics 0.04, Economics 0.05, Culture 0.05,
Weather 0.05, Other 0.05, Mentions 0.04, Tech 0.04, Geopolitics 0. "Geopolitical and world
events markets are fee-free." Per-market parameters come from the market details endpoint
and are recorded with each pair rather than assumed from the category.

Real-time data (`polymarket_docs_market-data_realtime-data`): the `market` topic delivers
`book` events with `bids` and `asks` levels and `price_change` events; the collector keeps
the full book from each `book` event and applies changes in between, re-syncing from a REST
`/book` snapshot every 60 s.

Rate limits (`polymarket_docs_programs_builders_tiers`): the page describes "Standard" and
"Highest" API rate limits by builder tier without numbers. One WebSocket connection and a
60 s REST snapshot per market is the whole load.

Terms of use: `https://polymarket.com/tos` could not be rendered from this network. Both the
live page and the archive.org copy show only a geo-restriction modal ("Use of measures to
circumvent or attempt to circumvent these restrictions is prohibited."), and the raw HTML
(`polymarket_tos_raw_2026-09-03.html`) does not contain the terms text. The terms are
unverified; Anas should open the page from his own connection and read the data-use and
automated-access clauses before the capture runs. Recorded in prereg_B.md and DECISIONS.md.

Gamma OpenAPI (`polymarket_gamma_openapi_2026-09-03.json`, from
`https://gamma-api.polymarket.com/openapi.json`): `GET /markets` refuses `offset` past
about 2,000 (422 "offset too large, use /markets/keyset"); `GET /markets/keyset` returns
`{markets, next_cursor}` and takes `after_cursor`. Used by the pair draft only.
