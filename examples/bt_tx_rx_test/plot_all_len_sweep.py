#! /usr/bin/env python3
"""
plot_all_len_sweep.py

Description: Plot the results.csv of all_len_sweep.py. PER is averaged over
             the OK runs of each length.

Writes, next to the CSV (or into --output-dir):
    all_len_per.png          top: mean PER vs length, odd and even lengths;
                             bottom: PER of every length grouped by its low 3
                             bits (L0 L1 L2), ordered by the sine of the phase
                             change of the second EDR symbol (13_report.md).
    all_len_by_low_bits.png  one panel per L0 L1 L2 value: PER vs length.
    per_length_mean.csv      length, parity, low bits, runs, mean/min/max PER.

Usage:
    python plot_all_len_sweep.py RESULTS_CSV [-o OUTPUT_DIR]
"""
import argparse
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

# Reference palette (dataviz skill), light mode.
SURFACE = "#fcfcfb"
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
ODD = "#2a78d6"  # categorical slot 1
EVEN = "#eb6834"  # categorical slot 2

# 8DPSK phase change of each L0 L1 L2 (Gray table in 13_report.md / test2).
PHASE = {"000": 0, "001": 45, "011": 90, "010": 135,
         "110": 180, "111": -135, "101": -90, "100": -45}
# Order of the groups: by sin(phase change), from +1 (lowest PER) to -1.
GROUP_ORDER = sorted(PHASE, key=lambda b: (-round(math.sin(math.radians(PHASE[b])), 2), PHASE[b]))


def _style(ax):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(TEXT_SECONDARY)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    ax.grid(True, axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _per_axis(ax):
    ax.set_yscale("symlog", linthresh=1, linscale=0.5)
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 0.5, 1, 2, 5, 10, 20, 50, 100])
    ax.set_yticklabels(["0", "0.5", "1", "2", "5", "10", "20", "50", "100"])


def load(path):
    df = pd.read_csv(path, comment="#", dtype={"low_bits": str})
    ok = df[df["status"] == "OK"].copy()
    ok["per_percent"] = ok["per_percent"].astype(float)
    g = ok.groupby("packet_length")
    summary = pd.DataFrame({
        "parity": g["length_parity"].first(),
        "low_bits": g["low_bits"].first(),
        "runs": g.size(),
        "tx_total": g["tx_count"].sum(),
        "rx_total": g["rx_count"].sum(),
        "per_mean": g["per_percent"].mean().round(3),
        "per_min": g["per_percent"].min(),
        "per_max": g["per_percent"].max(),
    }).reset_index()
    info = {
        "type": df["packet_type_name"].iloc[0],
        "channel": int(df["channel"].iloc[0]),
        "seconds": float(df["seconds"].iloc[0]),
        "runs_ok": len(ok),
        "runs_failed": int((df["status"] != "OK").sum()),
        "passes": int(ok["pass"].max()) if len(ok) else 0,
        "date": str(df["timestamp"].iloc[0])[:10],
    }
    return summary, info


def plot_overview(s, info, path):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 9.5), facecolor=SURFACE,
                                   gridspec_kw={"height_ratios": [1.15, 1], "hspace": 0.42})
    sub = (f"{info['type']}, channel {info['channel']} ({2402 + info['channel']} MHz), "
           f"{info['seconds']:g} s per run, mean of up to {info['passes']} runs per length "
           f"({info['runs_ok']} runs OK, {info['runs_failed']} failed), {info['date']}")

    _style(ax1)
    for parity, color in (("odd", ODD), ("even", EVEN)):
        d = s[s["parity"] == parity]
        ax1.plot(d["packet_length"], d["per_mean"], color=color, linewidth=1.2,
                 label=f"{parity} length")
    _per_axis(ax1)
    ax1.set_xlim(0, s["packet_length"].max() + 5)
    ax1.set_xlabel("Payload length (bytes)", color=TEXT_SECONDARY, fontsize=10)
    ax1.set_ylabel("PER (%), symlog", color=TEXT_SECONDARY, fontsize=10)
    ax1.set_title("PER vs payload length", loc="left", color=TEXT_PRIMARY,
                  fontsize=13, fontweight="bold", pad=22)
    ax1.text(0, 1.02, sub, transform=ax1.transAxes, color=TEXT_SECONDARY, fontsize=9)
    ax1.legend(loc="lower right", frameon=False, ncol=2, fontsize=9, labelcolor=TEXT_PRIMARY)

    _style(ax2)
    for i, bits in enumerate(GROUP_ORDER):
        d = s[s["low_bits"] == bits]
        if d.empty:
            continue
        color = ODD if bits[0] == "1" else EVEN
        # Spread the lengths of a group over the slot, by length (left = short).
        x = i + (d["packet_length"] - s["packet_length"].min()) / max(1, s["packet_length"].max() - s["packet_length"].min()) * 0.7 - 0.35
        ax2.scatter(x, d["per_mean"], s=9, color=color, alpha=0.75, linewidths=0)
        med = d["per_mean"].median()
        ax2.plot([i - 0.4, i + 0.4], [med, med], color=TEXT_PRIMARY, linewidth=1.5)
        ax2.text(i + 0.42, med, f"{med:.2g}", color=TEXT_PRIMARY, fontsize=8, va="center")
    _per_axis(ax2)
    ax2.set_xticks(range(len(GROUP_ORDER)))
    ax2.set_xticklabels([f"{b}\n{PHASE[b]:+d} deg\nsin {math.sin(math.radians(PHASE[b])):+.2f}"
                         for b in GROUP_ORDER], fontsize=9, color=TEXT_SECONDARY)
    ax2.set_xlim(-0.6, len(GROUP_ORDER) - 0.3)
    ax2.set_xlabel("Low 3 bits of the length L0 L1 L2 = second EDR symbol, "
                   "its 8DPSK phase change and sine", color=TEXT_SECONDARY, fontsize=10)
    ax2.set_ylabel("Mean PER (%), symlog", color=TEXT_SECONDARY, fontsize=10)
    ax2.set_title("PER by the second EDR symbol (one dot per length, short to long "
                  "from left to right; bar = median)",
                  loc="left", color=TEXT_PRIMARY, fontsize=12, fontweight="bold")
    fig.savefig(path, dpi=150, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)


def plot_groups(s, info, path):
    fig, axes = plt.subplots(2, 4, figsize=(15, 7.5), facecolor=SURFACE, sharex=True, sharey=True)
    for ax, bits in zip(axes.flat, GROUP_ORDER):
        _style(ax)
        d = s[s["low_bits"] == bits]
        color = ODD if bits[0] == "1" else EVEN
        ax.plot(d["packet_length"], d["per_mean"], color=color, linewidth=1.2)
        _per_axis(ax)
        med = d["per_mean"].median() if len(d) else float("nan")
        ax.set_title(f"L0L1L2 = {bits}  ({PHASE[bits]:+d} deg), median {med:.2g} %",
                     loc="left", color=TEXT_PRIMARY, fontsize=10)
    for ax in axes[1]:
        ax.set_xlabel("Payload length (bytes)", color=TEXT_SECONDARY, fontsize=9)
    for ax in axes[:, 0]:
        ax.set_ylabel("Mean PER (%), symlog", color=TEXT_SECONDARY, fontsize=9)
    fig.suptitle(f"PER vs length for each value of the second EDR symbol "
                 f"({info['type']}, channel {info['channel']}; blue = odd, orange = even)",
                 x=0.06, ha="left", color=TEXT_PRIMARY, fontsize=13, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[1])
    parser.add_argument("results_csv", help="results.csv of all_len_sweep.py")
    parser.add_argument("-o", "--output-dir", default=None, help="Default: CSV folder")
    args = parser.parse_args()
    out = args.output_dir or os.path.dirname(os.path.abspath(args.results_csv))
    os.makedirs(out, exist_ok=True)

    s, info = load(args.results_csv)
    s.to_csv(os.path.join(out, "per_length_mean.csv"), index=False)
    plot_overview(s, info, os.path.join(out, "all_len_per.png"))
    plot_groups(s, info, os.path.join(out, "all_len_by_low_bits.png"))
    print(f"{len(s)} lengths, {info['runs_ok']} runs OK, {info['runs_failed']} failed")
    print(f"Wrote {out}/all_len_per.png, all_len_by_low_bits.png, per_length_mean.csv")


if __name__ == "__main__":
    main()
