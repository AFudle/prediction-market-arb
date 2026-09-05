"""Post-hoc check for results.md section 6.1: how well the Kalshi /markets sweep, the only Kalshi
state 05_gaps.py uses, agrees with the 6 s depth poll of the same ticker when both are sampled at
the 10 s decision grid rather than at change events. 05's own agreement figure compares depth
*change rows* with the sweep, which over-weights tickers whose top flickers every few seconds.
Reads outputs/analysis/ from 04; writes outputs/analysis/depth_vs_sweep.md. Descriptive only.
Usage: python 07_depth_vs_sweep.py [analysis_dir]"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

A = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "outputs/analysis")
GRID = 10_000_000_000
COLS = ["yes_bid", "yes_bid_sz", "yes_ask", "yes_ask_sz"]


def main() -> None:
    meta = json.loads((A / "meta.json").read_text(encoding="utf-8"))
    first = -(-int(meta["pilot_end_ns"]) // GRID) * GRID
    last = int(meta["last_ns"]) // GRID * GRID
    grid = np.arange(first, last + 1, GRID, dtype="int64")
    sw = pd.read_csv(A / "kalshi_sweeps.csv")
    sw = sw[(sw.http_status == 200) & (sw.requested == sw.returned) & (~sw.slow.astype(bool))]
    sw = sw.sort_values("recv_ns")
    tob = pd.read_csv(A / "kalshi_tob_2s.csv.gz").sort_values("recv_ns")
    dep = pd.read_csv(A / "kalshi_depth_top.csv.gz").sort_values("recv_ns")
    # the last valid sweep at or before each grid time, and its age (05's Kalshi state rule)
    k = np.searchsorted(sw.recv_ns.values, grid, side="right") - 1
    last_valid = np.where(k >= 0, sw.recv_ns.values[np.clip(k, 0, None)], -1)
    sweep_ok = (k >= 0) & (grid - last_valid <= GRID)
    frames = []
    for t in sorted(set(tob.ticker) & set(dep.ticker)):
        g = pd.DataFrame({"g": grid, "last_valid": last_valid, "sweep_ok": sweep_ok})
        s = tob[tob.ticker == t][["recv_ns"] + COLS]
        s = s.rename(columns={"recv_ns": "s_recv", **{c: "s_" + c for c in COLS}})
        d = dep[dep.ticker == t][["recv_ns"] + COLS]
        d = d.rename(columns={"recv_ns": "d_recv", **{c: "d_" + c for c in COLS}})
        m = pd.merge_asof(g, s, left_on="g", right_on="s_recv")
        m = pd.merge_asof(m, d, left_on="g", right_on="d_recv")
        # both series are change-only, so the last row at or before g is the state carried forward.
        # The sweep row must belong to a sweep at or before the last valid one; the depth row only
        # has to exist (the depth poll ran every 6 s for the whole capture, same stall as the sweep).
        ok = m.sweep_ok & m.s_recv.notna() & (m.s_recv <= m.last_valid + 1) & m.d_recv.notna()
        m = m[ok].copy()
        m["ticker"] = t
        frames.append(m)
    m = pd.concat(frames)
    for c in COLS:
        m["s_" + c] = m["s_" + c].fillna(-1)
        m["d_" + c] = m["d_" + c].fillna(-1)
    m["price_ok"] = (m.s_yes_bid == m.d_yes_bid) & (m.s_yes_ask == m.d_yes_ask)
    m["size_ok"] = m.price_ok & (m.s_yes_bid_sz == m.d_yes_bid_sz) & (m.s_yes_ask_sz == m.d_yes_ask_sz)
    both = m[(m.s_yes_bid > 0) & (m.d_yes_bid > 0)]
    # >= $50 at the best level on both sides of the sweep, in micro-units: price * size / 1e12 dollars
    big = both[(both.s_yes_bid * both.s_yes_bid_sz >= 50e12) & (both.s_yes_ask * both.s_yes_ask_sz >= 50e12)]
    per = m.groupby("ticker").price_ok.mean()

    def row(label, frame, col):
        n = len(frame)
        a = int(frame[col].sum()) if n else 0
        share = f"{a / n:.4f}" if n else "UNDEFINED"
        return f"| {label} | {n:,} | {a:,} | {share} |"

    lines = [
        "# Kalshi sweep vs depth, sampled at the decision grid (post-hoc check, descriptive)",
        "",
        f"Grid times x tickers with a valid sweep state (at most 10 s old) and a depth state: {len(m):,} "
        f"over {m.ticker.nunique()} tickers and {len(grid):,} grid times.",
        "",
        "| comparison | n | agree | share |",
        "|---|---:|---:|---:|",
        row("best YES bid and ask, prices", m, "price_ok"),
        row("prices and both best sizes", m, "size_ok"),
        row("prices, points where both show a bid", both, "price_ok"),
        row("prices, points where the sweep shows >= $50 at the best on both sides", big, "price_ok"),
        row("prices and sizes, sweep >= $50 both sides", big, "size_ok"),
        "",
        f"Per-ticker price agreement: median {per.median():.3f}, lower quartile {per.quantile(0.25):.3f}, "
        f"tickers below 0.5: {int((per < 0.5).sum())} of {len(per)}.",
        "",
        "Disagreements, sweep minus depth in cents (bid, ask), most common:",
        "",
    ]
    bad = m[~m.price_ok]
    db = ((bad.s_yes_bid - bad.d_yes_bid) / 10000).round(1)
    da = ((bad.s_yes_ask - bad.d_yes_ask) / 10000).round(1)
    for (b, a), n in pd.concat([db, da], axis=1).value_counts().head(8).items():
        lines.append(f"- bid {b:+.1f}, ask {a:+.1f}: {n:,}")
    same_price = m[m.price_ok & (m.s_yes_bid_sz > 0) & (m.d_yes_bid_sz > 0)]
    ratio = (same_price.s_yes_bid_sz / same_price.d_yes_bid_sz)
    lines += [
        "",
        "Where prices agree and both show a bid, sweep best-bid size over depth best-bid size: "
        f"equal {float((ratio == 1).mean()):.3f}, sweep larger {float((ratio > 1).mean()):.3f}, "
        f"sweep smaller {float((ratio < 1).mean()):.3f}; median ratio when unequal "
        f"{float(ratio[ratio != 1].median()) if (ratio != 1).any() else float('nan'):.3f}.",
    ]
    lines += [
        "",
        "The change-row comparison in gaps_report.md section 0 is the other view; this one weights every "
        "grid time equally. Neither says which endpoint is right when they differ.",
    ]
    (A / "depth_vs_sweep.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
