# Capture runbook

## Before the first run

1. The pair list. The real run uses the frozen draft, `pairs_draft.csv`, on
   every row (amendment 2(e)): `python 01_capture.py --pairs pairs_draft.csv`.
   The script warns `no tier filled` because the tier review has not
   happened; that is expected. A reviewed `pairs.csv` with a non-blank `tier`
   is only needed by the QA step, and only its Tier 1 rows count. Smoke tapes
   and real tapes must not share a directory: the QA step reads the pilot
   start from the first `capture_start` line it finds, so move
   `data/raw/capture/` aside after a smoke test.
2. Terms (kill criterion 3). The Kalshi Data Terms of Use extract is in
   `data/raw/docs/kalshi-data-terms-of-service_extract.txt`, the consent
   clause is quoted in `VENUE_CITATIONS.md`; the Polymarket terms are at
   https://polymarket.com/tos. Decided 4 September 2026 (DECISIONS.md).
3. Environment variables, only needed for the Kalshi WebSocket leg:
   - `KALSHI_KEY_ID`: the API key id from the Kalshi account page.
   - `KALSHI_PRIVATE_KEY_PATH`: path to the PEM private key.
   Without both the script prints `Kalshi WS leg disabled` and runs Kalshi on
   the public REST batch polls (amendment 2): top of book for every ticker
   every 2 s, full depth every 6 s in calls of 100 tickers, trades per ticker
   when a sweep shows its volume or last price moved and a full trades sweep
   every 30 minutes. That is the mode this study runs in; no key exists.
4. `PYTHONIOENCODING=utf-8` is already set in the shell; the scheduled task
   sets it itself.

## Running

Foreground, until Ctrl+C:

    python 01_capture.py

Fixed length:

    python 01_capture.py --hours 24

Options: `--pairs <file>` (default `pairs.csv`), `--kalshi-rps` (default 5),
`--poly-rps` (default 5). The Kalshi batch sweeps take about one call a
second in total for 300 tickers (one top-of-book call every 2 s, three depth
calls every 6 s); the rps cap only matters for the trades sweeps and the
market-object fetch at start, which runs about two minutes for 300 pairs
before the legs begin. The Polymarket REST cycle still stretches past 60 s
when the token count times the pace does not fit. When redirecting stdout
to a file use `python -u`, otherwise the progress lines sit in the buffer
until exit.

Scheduled (writes stdout to `data/raw/capture/stdout.txt`; `-Pairs` defaults to
`pairs.csv`, so name the draft for the real run):

    .\install_capture_task.ps1 -Time "2026-09-06T08:00" -Pairs pairs_draft.csv

The first two hours of every run are the pilot (amendment 1(h)); the QA step
drops them from every count, so a 24 h run gives at most 22 h of usable tape.

## What it writes

- `data/raw/capture/<venue>/<YYYYMMDD_HH>.jsonl.gz`: one JSON line per
  message as received. WebSocket lines carry the frame verbatim in `raw`;
  REST lines carry `sent_ns`, `http_status` and the parsed `body`. Every line
  has `recv_ns` (wall clock), `mono_ns` (monotonic), the run id and a record
  number that counts up within the run. Kalshi batch lines are
  `rest_markets` (top of book, `body["markets"]`) and `rest_orderbooks`
  (depth, `body["orderbooks"]`, each entry a ticker with its `orderbook_fp`),
  both with `requested` and `returned` ticker counts; trades are
  `rest_trades` per ticker as before.
- `data/raw/capture/market_objects_<start>.json.gz`: each market object once.
- `data/raw/capture/trades_state.json`: last trade time and recent trade ids
  per ticker, so a restart continues from where it stopped.
- `data/raw/capture/capture_log.txt`: connects, disconnects, 429s, seq gaps,
  worker errors.

Files are flushed every 5 s, so a hard kill loses at most that much.

## What to check in the log

- One `polymarket ws N: connected` per 100 tokens and, if keys are set, one
  `kalshi ws: connected`.
- `worker_error`: a leg hit an unexpected error and was restarted after the
  backoff. One is a bug to log in BUGS.md after the run; a stream of them means
  the leg is not really running and the run should be stopped and fixed.
- `429 from ...` lines: a few are fine, the pacer backs off; a stream of them
  means the venue lowered its limit, restart with a smaller `--kalshi-rps`.
  The unauthenticated Kalshi limit is not documented; the whole run sits
  near one call a second, which drew no 429 in the probes.
- `kalshi /markets batch: N of M tickers returned` or the same for
  `/markets/orderbooks`: a ticker closed or was delisted (check the market
  objects file), or the reply was cut short. Once per sweep is a closed
  market; every sweep for the same count is fine; a count that grows during
  the run is markets closing, which the QA step sees as gaps for them.
- `seq gap on sid`: the Kalshi socket reconnects itself; frequent gaps mean
  the machine or the link cannot keep up.
- `no frame for 40s`: a Polymarket socket died silently and is reconnecting.
- File sizes under `data/raw/capture/polymarket/` should grow every hour.

## Stopping

Ctrl+C in the foreground. For the scheduled task:

    Stop-ScheduledTask -TaskName PredictionMarketCapture

The gzip files are closed on exit; a hard kill can leave the last file with a
truncated tail, and the QA step uses the lines before it and prints a warning.

## On a gap

A gap is any stretch where a venue sent nothing usable: a disconnect, a seq
gap, a run of 429s, or the machine sleeping. Nothing needs doing during the
run; the script reconnects and the QA step ends the verified block at the gap
and starts a new one at the next snapshot. After the run:

1. `python 02_qa_capture.py --pairs pairs.csv` and read `outputs/qa_report.txt`.
   It prints the kill 1 count (Tier 1 pairs eligible under amendment 1(j)) and
   the kill 2 numbers (verified hours per pair, Polymarket QA failure share).
   `pairs.csv` is the draft with the `tier` column filled at the review; run
   the QA step only after that review, never before (amendment 2(e)).
2. If the verified coverage is under 12 h for most pairs (amendment 1(r)),
   schedule a second 24 h run; the trades state file carries over.
3. Do not delete or edit the tapes; log the gap and its cause in BUGS.md.
