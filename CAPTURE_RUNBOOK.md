# Capture runbook

## Before the first run

1. `pairs.csv` must exist in the repo root with the same columns as
   `pairs_draft.csv` and a non-blank `tier` for every pair to capture. There
   is no fallback: without it the script stops. For a smoke test run with
   `--pairs pairs_draft.csv`, then move `data/raw/capture/` aside before the
   real run. The QA step reads the pilot start from the first `capture_start`
   line it finds, so smoke tapes and real tapes must not share a directory.
2. Terms (kill criterion 3). Read the Kalshi Data Terms of Use
   (`data/raw/docs/kalshi-data-terms-of-service_extract.txt`, the consent
   clause is quoted in `VENUE_CITATIONS.md`) and the Polymarket terms at
   https://polymarket.com/tos, which this network could not render. If either
   forbids the study the capture does not run and the project stops at the
   pair list.
3. Environment variables, only needed for the Kalshi WebSocket leg:
   - `KALSHI_KEY_ID`: the API key id from the Kalshi account page.
   - `KALSHI_PRIVATE_KEY_PATH`: path to the PEM private key.
   Without both the script prints `Kalshi WS leg disabled` and runs Kalshi on
   REST polling only (orderbook and trades every 60 s per market).
4. `PYTHONIOENCODING=utf-8` is already set in the shell; the scheduled task
   sets it itself.

## Running

Foreground, until Ctrl+C:

    python 01_capture.py

Fixed length:

    python 01_capture.py --hours 24

Options: `--pairs <file>` (default `pairs.csv`), `--kalshi-rps` (default 5),
`--poly-rps` (default 5). The poll cycle stretches past 60 s when the market
count times the pace does not fit; the log prints nothing about this, so with
more than ~150 pairs expect Kalshi snapshots every 2 minutes rather than one.
When redirecting stdout to a file use `python -u`, otherwise the progress
lines sit in the buffer until exit.

Scheduled (writes stdout to `data/raw/capture/stdout.txt`):

    .\install_capture_task.ps1 -Time "2026-09-06T08:00"

The first two hours of every run are the pilot (amendment 1(h)); the QA step
drops them from every count, so a 24 h run gives at most 22 h of usable tape.

## What it writes

- `data/raw/capture/<venue>/<YYYYMMDD_HH>.jsonl.gz`: one JSON line per
  message as received. WebSocket lines carry the frame verbatim in `raw`;
  REST lines carry `sent_ns`, `http_status` and the parsed `body`. Every line
  has `recv_ns` (wall clock), `mono_ns` (monotonic), the run id and a record
  number that counts up within the run.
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
2. If the verified coverage is under 12 h for most pairs (amendment 1(r)),
   schedule a second 24 h run; the trades state file carries over.
3. Do not delete or edit the tapes; log the gap and its cause in BUGS.md.
