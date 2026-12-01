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
plot_compare.py

Description: Overlay the packet error rate (PER) of two full_test.py runs, for
             example the original TX/RX roles and the swapped roles, in one
             figure. All channels share the same packet type axis and the same
             PER scale, so the runs can be compared directly.

Usage:
    python plot_compare.py [-a CSV_A] [-b CSV_B] [--label-a TEXT]
                           [--label-b TEXT] [-o OUTPUT]

Example:
    python plot_compare.py -a results.csv -b results_swapped.csv \\
        -o results_compare.png
"""
import argparse

import matplotlib

matplotlib.use("Agg")
# pylint: disable=wrong-import-position
import matplotlib.pyplot as plt
import pandas as pd
from plot_results import GRID, SURFACE, TEXT_PRIMARY, TEXT_SECONDARY, _style

# Run colors are categorical slots 1 and 2 of the reference palette.
RUN_COLOR = ("#2a78d6", "#eb6834")
PARITY_STYLE = {
    "odd": {"linestyle": "-", "marker": "o"},
    "even": {"linestyle": (0, (4, 2)), "marker": "s"},
}


def _parse_args():
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[1])
    parser.add_argument("-a", "--csv-a", default="results.csv", help="First run")
    parser.add_argument("-b", "--csv-b", default="results_swapped.csv", help="Second run")
    parser.add_argument("--label-a", default="Original", help="Label of the first run")
    parser.add_argument("--label-b", default="Swapped", help="Label of the second run")
    parser.add_argument("-o", "--output", default="results_compare.png", help="PNG file")
    return parser.parse_args()


def _load(path):
    data = pd.read_csv(path, comment="#")
    data = data[data["status"] == "OK"].copy()
    data["per_percent"] = data["per_percent"].astype(float)
    return data


def main():
    """MAIN"""
    args = _parse_args()
    runs = [(args.label_a, _load(args.csv_a)), (args.label_b, _load(args.csv_b))]
    order = (runs[0][1].drop_duplicates("packet_type_name")
             .sort_values("packet_type")["packet_type_name"].tolist())
    channels = sorted(runs[0][1]["channel"].unique())

    fig, axes = plt.subplots(
        len(channels), 1, figsize=(11, 3.6 * len(channels)), sharex=True, sharey=True,
        facecolor=SURFACE,
    )
    for ax, channel in zip(axes, channels):
        _style(ax)
        for (label, data), color in zip(runs, RUN_COLOR):
            sub = data[data["channel"] == channel]
            for parity, style in PARITY_STYLE.items():
                mean = (sub[sub["length_parity"] == parity]
                        .groupby("packet_type_name")["per_percent"].mean()
                        .reindex(order))
                ax.plot(range(len(order)), mean.values, color=color, linewidth=2,
                        markersize=6, markeredgecolor=SURFACE, markeredgewidth=1.5,
                        label=f"{label}, {parity} length", **style)
        ax.set_yscale("symlog", linthresh=1)
        ax.set_ylim(0, 100)
        ax.set_yticks([0, 0.1, 1, 10, 100])
        ax.set_yticklabels(["0", "0.1", "1", "10", "100"])
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.set_ylabel("PER (%), symlog", color=TEXT_SECONDARY)
        ax.set_title(f"Channel {channel} ({2402 + channel} MHz)",
                     color=TEXT_PRIMARY, fontsize=11, loc="left")
    axes[0].legend(frameon=False, ncol=2, loc="upper left", fontsize=9,
                   labelcolor=TEXT_SECONDARY)
    axes[-1].set_xticks(range(len(order)))
    axes[-1].set_xticklabels(order, rotation=45, ha="right")
    fig.suptitle(
        f"Packet error rate: {args.label_a} vs {args.label_b} (mean of runs, same scale)",
        color=TEXT_PRIMARY, fontsize=12, x=0.01, ha="left",
    )
    fig.tight_layout()
    fig.savefig(args.output, dpi=150, facecolor=SURFACE)
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
