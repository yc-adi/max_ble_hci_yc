#! /usr/bin/env python3
###############################################################################
#
#
# Copyright (C) 2023 Maxim Integrated Products, Inc., All Rights Reserved.
#
# Permission is hereby granted, free of charge, to any person obtaining a
# copy of this software and associated documentation files (the "Software"),
# to deal in the Software without restriction, including without limitation
# the rights to use, copy, modify, merge, publish, distribute, sublicense,
# and/or sell copies of the Software, and to permit persons to whom the
# Software is furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included
# in all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
# OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
# MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
# IN NO EVENT SHALL MAXIM INTEGRATED BE LIABLE FOR ANY CLAIM, DAMAGES
# OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE,
# ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
# OTHER DEALINGS IN THE SOFTWARE.
#
# Except as contained in this notice, the name of Maxim Integrated
# Products, Inc. shall not be used except as stated in the Maxim Integrated
# Products, Inc. Branding Policy.
#
# The mere transfer of this software does not imply any licenses
# of trade secrets, proprietary technology, copyrights, patents,
# trademarks, maskwork rights, or any other form of intellectual
# property whatsoever. Maxim Integrated Products, Inc. retains all
# ownership rights.
#
##############################################################################
#
# Copyright 2023 Analog Devices, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
##############################################################################
"""
plot_results.py

Description: Plot the CSV written by full_test.py. Creates two PNG files: a
             line chart of the packet error rate (PER) per packet type for
             every channel, and a heatmap of PER by packet type against
             channel and odd/even packet length.

Usage:
    python plot_results.py [-i INPUT] [-o LINE_PNG] [--heatmap HEATMAP_PNG]

Example:
    python plot_results.py -i results.csv -o results.png \\
        --heatmap results_heatmap.png
"""
import argparse

import matplotlib

matplotlib.use("Agg")
# pylint: disable=wrong-import-position
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, PowerNorm

SURFACE = "#fcfcfb"
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
# Categorical slots 1 and 2 of the reference palette.
PARITY_COLOR = {"odd": "#2a78d6", "even": "#eb6834"}
PARITY_MARKER = {"odd": "o", "even": "s"}
# Single-hue sequential ramp (light to dark blue).
SEQUENTIAL = LinearSegmentedColormap.from_list(
    "per_blue", ["#eef4fc", "#b3d0f2", "#6ba3e6", "#2a78d6", "#123f78"]
)


def _parse_args():
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[1])
    parser.add_argument("-i", "--input", default="results.csv", help="CSV file")
    parser.add_argument("-o", "--output", default="results.png", help="Line chart PNG")
    parser.add_argument(
        "--heatmap", default="results_heatmap.png", help="Heatmap PNG"
    )
    return parser.parse_args()


def _style(ax):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)


def plot_lines(data, order, path):
    """PER per packet type, one panel per channel, odd and even lengths."""
    channels = sorted(data["channel"].unique())
    fig, axes = plt.subplots(
        1, len(channels), figsize=(5 * len(channels), 4.8), sharey=True,
        facecolor=SURFACE,
    )
    axes = np.atleast_1d(axes)
    x_pos = {name: i for i, name in enumerate(order)}

    for ax, channel in zip(axes, channels):
        _style(ax)
        ch_data = data[data["channel"] == channel]
        for parity in ("odd", "even"):
            sub = ch_data[ch_data["length_parity"] == parity]
            xs = sub["packet_type_name"].map(x_pos)
            ax.scatter(xs, sub["per_percent"], s=14, alpha=0.3,
                       color=PARITY_COLOR[parity], linewidths=0)
            mean = sub.groupby("packet_type_name")["per_percent"].mean()
            mean = mean.reindex(order)
            ax.plot(range(len(order)), mean.values, color=PARITY_COLOR[parity],
                    marker=PARITY_MARKER[parity], markersize=6, linewidth=2,
                    markeredgecolor=SURFACE, markeredgewidth=1.5, label=parity)
        ax.set_yscale("symlog", linthresh=1)
        ax.set_ylim(0, 100)
        ax.set_yticks([0, 0.1, 1, 10, 100])
        ax.set_yticklabels(["0", "0.1", "1", "10", "100"])
        ax.set_xticks(range(len(order)))
        ax.set_xticklabels(order, rotation=45, ha="right")
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        freq = 2402 + channel
        ax.set_title(f"Channel {channel} ({freq} MHz)", color=TEXT_PRIMARY,
                     fontsize=11, loc="left")
    axes[0].set_ylabel("PER (%), symlog scale", color=TEXT_SECONDARY)
    axes[0].legend(title="Packet length", frameon=False, loc="upper left",
                   labelcolor=TEXT_SECONDARY, title_fontsize=9, fontsize=9)
    runs = int(data.groupby(["channel", "packet_type_name", "length_parity"])
               .size().max())
    fig.suptitle(
        f"Bluetooth Classic packet error rate (line = mean of {runs} runs, "
        "dots = individual runs)",
        color=TEXT_PRIMARY, fontsize=12, x=0.01, ha="left",
    )
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def plot_heatmap(data, order, path):
    """Mean PER, packet type by (channel, odd/even length)."""
    table = data.pivot_table(
        index="packet_type_name", columns=["channel", "length_parity"],
        values="per_percent", aggfunc="mean",
    ).reindex(order)
    table = table.reindex(columns=sorted(table.columns,
                                         key=lambda c: (c[0], c[1] != "odd")))
    values = table.values
    fig, ax = plt.subplots(figsize=(1.1 * values.shape[1] + 3, 0.5 * len(order) + 2),
                           facecolor=SURFACE)
    norm = PowerNorm(gamma=0.5, vmin=0, vmax=max(values.max(), 1))
    image = ax.imshow(values, cmap=SEQUENTIAL, norm=norm, aspect="auto")

    for (row, col), val in np.ndenumerate(values):
        dark_cell = norm(val) > 0.55
        ax.text(col, row, f"{val:.1f}" if val >= 1 else f"{val:.2f}",
                ha="center", va="center", fontsize=9,
                color="#ffffff" if dark_cell else TEXT_PRIMARY)

    ax.set_xticks(range(values.shape[1]))
    ax.set_xticklabels([parity for _, parity in table.columns],
                       color=TEXT_SECONDARY)
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels(order, color=TEXT_SECONDARY)
    ax.tick_params(length=0)
    # Channel group labels and separators above the columns.
    channels = sorted({ch for ch, _ in table.columns})
    for i, channel in enumerate(channels):
        ax.text(2 * i + 0.5, -1.0, f"Channel {channel} ({2402 + channel} MHz)",
                ha="center", va="center", color=TEXT_PRIMARY, fontsize=10)
        if i:
            ax.axvline(2 * i - 0.5, color=SURFACE, linewidth=4)
    ax.set_xticks(np.arange(-0.5, values.shape[1]), minor=True)
    ax.set_yticks(np.arange(-0.5, len(order)), minor=True)
    ax.grid(which="minor", color=SURFACE, linewidth=2)
    ax.tick_params(which="minor", length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)

    cbar = fig.colorbar(image, ax=ax, pad=0.02)
    cbar.set_label("Mean PER (%), square-root color scale", color=TEXT_SECONDARY)
    cbar.ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    cbar.outline.set_visible(False)
    ax.set_title("Packet error rate by packet type, channel and length parity",
                 color=TEXT_PRIMARY, fontsize=12, loc="left", pad=34)
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def main():
    """MAIN"""
    args = _parse_args()
    data = pd.read_csv(args.input, comment="#")
    data = data[data["status"] == "OK"].copy()
    data["per_percent"] = data["per_percent"].astype(float)
    order = (data.drop_duplicates("packet_type_name")
             .sort_values("packet_type")["packet_type_name"].tolist())

    plot_lines(data, order, args.output)
    plot_heatmap(data, order, args.heatmap)
    print(f"Saved {args.output} and {args.heatmap}")


if __name__ == "__main__":
    main()
