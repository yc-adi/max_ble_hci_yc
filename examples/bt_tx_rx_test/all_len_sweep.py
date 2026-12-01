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
all_len_sweep.py

Description: Bluetooth Classic TX/RX sweep over every payload length of one
             packet type (default 3DH5, lengths 1-1021), PER only, no logic
             analyzer. Each length is run once per pass; the passes visit the
             lengths in a different shuffled order, so that a drift in
             conditions does not look like a length effect. Every run is
             appended to results.csv at once, and --resume continues an
             interrupted sweep.

Usage:
    python all_len_sweep.py [--tx-port TX_PORT] [--rx-port RX_PORT]
                            [-b BAUD] [-efc] [--stop-bits N] [-c CHANNEL]
                            [--pt PACKET_TYPE] [--lengths FIRST-LAST]
                            [-r PASSES] [-s SECONDS] [--order ORDER]
                            [-o OUTPUT_DIR] [--resume] [--dry-run]

    3DH5, 1-1021, 3 passes of 5 s take about 4.5 hours.

Examples:
    Full sweep, channel 39:
        python all_len_sweep.py -b 921600 -efc --stop-bits 2 2>&1 \\
            | tee all_len_sweep.log

    Continue after an interruption (skips the runs already in results.csv):
        python all_len_sweep.py -b 921600 -efc --stop-bits 2 --resume 2>&1 \\
            | tee -a all_len_sweep.log

    Short check, 3 lengths, 1 pass of 1 s, into a scratch folder:
        python all_len_sweep.py -b 921600 -efc --stop-bits 2 \\
            --lengths 1019-1021 -r 1 -s 1 -o /tmp/all_len_check

    Plot the results:
        python plot_all_len_sweep.py OUTPUT_DIR/results.csv
"""
import argparse
import csv
import os
import random
import sys
import time
from datetime import datetime, timedelta

from full_test import MAX_LENGTH, _run_once
from max_ble_hci import BleHci
from max_ble_hci.constants import BtTxPacketType

# The RX board is the DIAG build board (same as tx_rx_test_with_saleae.py).
RX_PORT = "/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_DT03OGQ4-if00-port0"
TX_PORT = "/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_DT03NSU1-if00-port0"
OUTPUT_DIR = "/home/yc/zephyrproject/yc/tasks/RX_PER_problem/Debug/all_len_sweep"
MAX_FAILURES = 5  # stop after this many failed runs in a row

CSV_COMMENTS = """\
# Bluetooth Classic TX/RX all-length sweep (PER only, no capture).
# Lines starting with '#' are comments.
#
# Column meanings:
#   timestamp        Local time the run finished (ISO 8601).
#   channel          Bluetooth Classic channel, 0-78 (frequency = 2402 + channel MHz).
#   packet_type      Packet type code sent to the device (BtTxPacketType value).
#   packet_type_name Packet type name, e.g. 3DH5.
#   packet_length    Payload length in bytes used for the run.
#   length_parity    odd or even, parity of packet_length.
#   low_bits         Lowest 3 bits of packet_length as L0 L1 L2 (L0 = LSB first).
#   pass             Pass number, starting at 1. Each pass runs every length once.
#   seconds          TX duration in seconds.
#   tx_count         Packets reported as sent by the TX device.
#   rx_count         Packets reported as received by the RX device.
#   per_percent      Packet error rate = 100 * (1 - rx_count / tx_count). Empty if
#                    the run failed or tx_count is 0.
#   status           OK, or a short description of why the run failed.
#
"""
CSV_FIELDS = [
    "timestamp",
    "channel",
    "packet_type",
    "packet_type_name",
    "packet_length",
    "length_parity",
    "low_bits",
    "pass",
    "seconds",
    "tx_count",
    "rx_count",
    "per_percent",
    "status",
]


def _packet_type(text):
    """Return the BtTxPacketType for a name like 3DH5 or a code like 11."""
    try:
        if text.isdigit():
            return BtTxPacketType(int(text))
        return BtTxPacketType["PKT_" + text.upper()]
    except (KeyError, ValueError):
        raise argparse.ArgumentTypeError(f"unknown packet type {text!r}") from None


def _parse_args():
    parser = argparse.ArgumentParser(
        description=__doc__.strip().split("\n\n")[1],
        epilog=__doc__.strip().split("\n\n", 2)[2],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--tx-port", default=TX_PORT, help="TX board serial port")
    parser.add_argument("--rx-port", default=RX_PORT, help="RX board serial port")
    parser.add_argument("-b", "--baud", type=int, default=115200, help="Baud rate")
    parser.add_argument(
        "-efc", "--enable-flow-control", action="store_true", help="Enable flow control"
    )
    parser.add_argument("--stop-bits", type=int, default=1, help="Number of stop bits")
    parser.add_argument("-c", "--channel", type=int, default=39, help="Channel, 0-78")
    parser.add_argument(
        "--pt",
        dest="packet_type",
        type=_packet_type,
        default=BtTxPacketType.PKT_3DH5,
        help="Packet type name or code (default: 3DH5)",
    )
    parser.add_argument(
        "--lengths",
        default=None,
        help="Length range FIRST-LAST (default: 1 to the packet type maximum)",
    )
    parser.add_argument(
        "-r", "--passes", type=int, default=3, help="Runs per length (default: 3)"
    )
    parser.add_argument(
        "-s", "--seconds", type=float, default=5, help="Duration of each run"
    )
    parser.add_argument(
        "--order",
        choices=["shuffle", "ascending"],
        default="shuffle",
        help="Length order inside each pass (default: shuffle)",
    )
    parser.add_argument("--seed", type=int, default=39, help="Shuffle seed")
    parser.add_argument(
        "-p", "--payload", type=int, default=0, help="Payload pattern, 0: PRBS9"
    )
    parser.add_argument(
        "-t", "--tx-power", type=int, default=0, help="TX power, -127 to 20 dBm"
    )
    parser.add_argument("-o", "--output-dir", default=OUTPUT_DIR, help="Output folder")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Append to an existing results.csv and skip the runs that are OK",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print the plan and exit"
    )
    args = parser.parse_args()

    if args.packet_type not in MAX_LENGTH:
        parser.error("--pt must be an ACL packet type")
    max_len = MAX_LENGTH[args.packet_type]
    first, last = 1, max_len
    if args.lengths:
        try:
            first, last = (int(v) for v in args.lengths.split("-", 1))
        except ValueError:
            parser.error("--lengths must be FIRST-LAST, e.g. 1-1021")
    if not 1 <= first <= last <= max_len:
        parser.error(f"--lengths must be inside 1-{max_len}")
    args.first, args.last = first, last
    if not 0 <= args.channel <= 78:
        parser.error("--channel must be in range 0-78")
    if args.passes < 1 or args.seconds <= 0:
        parser.error("--passes and --seconds must be greater than 0")
    if os.path.realpath(args.tx_port) == os.path.realpath(args.rx_port):
        parser.error("--tx-port and --rx-port are the same port")
    return args


def _low_bits(length):
    """Return L0 L1 L2 of the length as a string, L0 (the LSB) first."""
    return "".join(str((length >> bit) & 1) for bit in range(3))


def _plan(args):
    """Return [(pass, length), ...] in execution order."""
    runs = []
    for pass_no in range(1, args.passes + 1):
        lengths = list(range(args.first, args.last + 1))
        if args.order == "shuffle":
            random.Random(args.seed + pass_no).shuffle(lengths)
        runs.extend((pass_no, length) for length in lengths)
    return runs


def _done_runs(csv_path, args):
    """Return the set of (pass, length) already OK in csv_path."""
    done = set()
    with open(csv_path, encoding="utf-8") as csv_file:
        rows = csv.DictReader(line for line in csv_file if not line.startswith("#"))
        for row in rows:
            if (
                row["status"] == "OK"
                and int(row["channel"]) == args.channel
                and int(row["packet_type"]) == args.packet_type.value
            ):
                done.add((int(row["pass"]), int(row["packet_length"])))
    return done


def main():
    """MAIN"""
    # Flush every line, so that the output stays in order with the HCI log
    # (stderr) when piped to tee.
    sys.stdout.reconfigure(line_buffering=True)
    args = _parse_args()
    name = args.packet_type.name[4:]
    csv_path = os.path.join(args.output_dir, "results.csv")

    runs = _plan(args)
    done = set()
    if os.path.exists(csv_path):
        if not args.resume and not args.dry_run:
            sys.exit(f"{csv_path} exists. Use --resume to continue it, or -o for a new folder")
        if args.resume:
            done = _done_runs(csv_path, args)
    runs = [run for run in runs if run not in done]
    per_run = args.seconds + 0.2
    print(
        f"{name} lengths {args.first}-{args.last}, {args.passes} passes, "
        f"channel {args.channel}, {args.seconds} s per run: {len(runs)} runs to do "
        f"({len(done)} already done), about {len(runs) * per_run / 3600:.1f} hours"
    )
    if args.dry_run:
        for pass_no, length in runs[:10]:
            print(f"  pass {pass_no} len={length}")
        if len(runs) > 10:
            print(f"  ... {len(runs) - 10} more")
        return 0

    os.makedirs(args.output_dir, exist_ok=True)
    new_file = not os.path.exists(csv_path)
    rx_hci = BleHci(
        args.rx_port,
        baud=args.baud,
        id_tag="RX",
        flowcontrol=args.enable_flow_control,
        stopbits=args.stop_bits,
    )
    tx_hci = BleHci(
        args.tx_port,
        baud=args.baud,
        id_tag="TX",
        flowcontrol=args.enable_flow_control,
        stopbits=args.stop_bits,
    )
    start = time.monotonic()
    failures = 0
    try:
        with open(csv_path, "a", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
            if new_file:
                csv_file.write(CSV_COMMENTS)
                writer.writeheader()

            for idx, (pass_no, length) in enumerate(runs, 1):
                try:
                    tx_count, rx_count, status = _run_once(
                        rx_hci, tx_hci, args, args.channel, args.packet_type, length
                    )
                except Exception as exc:  # pylint: disable=broad-except
                    # Keep the sweep going; the next run resets both boards.
                    tx_count = rx_count = None
                    status = f"error: {type(exc).__name__}: {exc}"
                per = ""
                if status == "OK" and tx_count > 0:
                    per = f"{max(0.0, 100 * (1 - rx_count / tx_count)):.2f}"
                elif status == "OK":
                    status = "TX reported 0 packets"
                writer.writerow(
                    {
                        "timestamp": datetime.now().isoformat(timespec="seconds"),
                        "channel": args.channel,
                        "packet_type": args.packet_type.value,
                        "packet_type_name": name,
                        "packet_length": length,
                        "length_parity": "odd" if length % 2 else "even",
                        "low_bits": _low_bits(length),
                        "pass": pass_no,
                        "seconds": args.seconds,
                        "tx_count": "" if tx_count is None else tx_count,
                        "rx_count": "" if rx_count is None else rx_count,
                        "per_percent": per,
                        "status": status,
                    }
                )
                csv_file.flush()
                failures = 0 if status == "OK" else failures + 1
                eta = (time.monotonic() - start) / idx * (len(runs) - idx)
                print(
                    f"[{idx}/{len(runs)}] pass={pass_no} {name} len={length}: "
                    f"tx={tx_count} rx={rx_count} PER={per or 'n/a'} ({status}) "
                    f"ETA {timedelta(seconds=int(eta))}"
                )
                if failures >= MAX_FAILURES:
                    print(f"Stopping: {failures} failed runs in a row. Fix the setup "
                          f"and run again with --resume")
                    return 1
    finally:
        tx_hci.port.close()
        rx_hci.port.close()

    print(f"Results saved to {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
