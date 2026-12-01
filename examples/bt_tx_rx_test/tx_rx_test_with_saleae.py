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
tx_rx_test_with_saleae.py

Description: Bluetooth Classic TX/RX length sweep with a Saleae logic analyzer
             capture of every run. For each (packet type, length) the RX test
             is started, the capture is started, the TX board sends packets
             for the given time, then the capture is stopped and saved as a
             .sal file. The PER of every run is appended to a CSV file, and a
             shell script with one bt_rx_decode.py command per run is written.

Usage:
    python tx_rx_test_with_saleae.py [--tx-port TX_PORT] [--rx-port RX_PORT]
                                     [-b BAUD] [-efc] [--stop-bits N]
                                     [-c CHANNEL] [--set PT:LENGTHS ...]
                                     [-r REPEATS] [--seed SEED] [--no-shuffle]
                                     [-s SECONDS] [-o OUTPUT_DIR]
                                     [--export-csv] [--no-capture] [--dry-run]

    --set PT:LENGTHS: PT is a packet type name (3DH5, 2DH5, DH5, ...) or code.
    LENGTHS is a comma list of lengths and ranges; "NxK" runs length N K times
    (times --repeats). Default plan (see 12_more_tests.md):
        3DH5:1012-1021,997,1004,1005,1013x2,1014x2,1015x2,1021x2
        2DH5:675-679
    The order is shuffled inside each --set with a fixed seed, so that a drift
    in conditions does not look like a length effect.

Examples:
    Check the plan without touching the boards:
        python tx_rx_test_with_saleae.py --dry-run

    Full sweep, 1 s per run (same as test 1 and test 2):
        python tx_rx_test_with_saleae.py -b 921600 -efc --stop-bits 2 \\
            -c 38 -s 1 --export-csv 2>&1 | tee sweep.log

    5 s captures of the key lengths only:
        python tx_rx_test_with_saleae.py -b 921600 -efc --stop-bits 2 \\
            -s 5 --set 3DH5:1013,1014,1015,1021 -o key_5s

    30 s PER-only runs (no capture):
        python tx_rx_test_with_saleae.py -b 921600 -efc --stop-bits 2 \\
            -s 30 --no-capture -o per_30s
"""
import argparse
import csv
import multiprocessing
import os
import random
import shlex
import signal
import subprocess
import sys
import time
from datetime import datetime

from full_test import MAX_LENGTH
from max_ble_hci import BleHci
from max_ble_hci.constants import BtTxPacketType
from max_ble_hci.packet_codes import StatusCode

# Hide the gRPC info messages (e.g. "skipping fork() handlers") of the Saleae
# API. Must be set before saleae.automation imports grpc. Errors still print.
os.environ.setdefault("GRPC_VERBOSITY", "ERROR")

# The RX board must be the DIAG build board, its GPIOs go to the analyzer.
RX_PORT = "/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_DT03OGQ4-if00-port0"
TX_PORT = "/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_DT03NSU1-if00-port0"
LOGIC_APP = os.path.expanduser("~/softwares/Logic-2.4.48-linux-x64.AppImage")
DECODER = "/home/yc/ws/saleae_tools/bt_rx_decode.py"

DEFAULT_SETS = [
    "3DH5:1012-1021,997,1004,1005,1013x2,1014x2,1015x2,1021x2",
    "2DH5:675-679",
]

CSV_COMMENTS = """\
# Bluetooth Classic TX/RX length sweep with Saleae captures.
# Lines starting with '#' are comments.
#
# Column meanings:
#   index            Run number in execution order, starting at 1.
#   timestamp        Local time the TX test started (ISO 8601, ms).
#   channel          Bluetooth Classic channel, 0-78 (frequency = 2402 + channel MHz).
#   packet_type      Packet type code sent to the device (BtTxPacketType value).
#   packet_type_name Packet type name, e.g. 3DH5, 2DH5.
#   packet_length    Payload length in bytes used for the run.
#   length_parity    odd or even, parity of packet_length.
#   low_bits         Lowest 3 bits of packet_length as L0 L1 L2 (L0 = LSB first).
#   run              Repeat index of this (packet type, length), starting at 1.
#   seconds          TX duration in seconds.
#   tx_count         Packets reported as sent by the TX device.
#   rx_count         Packets reported as received by the RX device.
#   per_percent      Packet error rate = 100 * (1 - rx_count / tx_count). Empty if
#                    the run failed or tx_count is 0.
#   capture_file     .sal file name in the output folder, empty without capture.
#   status           OK, or a short description of why the run failed.
#
"""
CSV_FIELDS = [
    "index",
    "timestamp",
    "channel",
    "packet_type",
    "packet_type_name",
    "packet_length",
    "length_parity",
    "low_bits",
    "run",
    "seconds",
    "tx_count",
    "rx_count",
    "per_percent",
    "capture_file",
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


def _parse_set(text):
    """Parse 'PT:LENGTHS' into (ptype, [(length, count), ...])."""
    if ":" not in text:
        raise argparse.ArgumentTypeError(f"--set {text!r}: expected PT:LENGTHS")
    pt_text, len_text = text.split(":", 1)
    ptype = _packet_type(pt_text.strip())
    if ptype not in MAX_LENGTH:
        raise argparse.ArgumentTypeError(f"--set {text!r}: not an ACL packet type")
    counts = {}
    try:
        for item in filter(None, (s.strip() for s in len_text.split(","))):
            times = None
            if "x" in item:
                item, times = item.split("x", 1)
                times = int(times)
            if "-" in item:
                first, last = (int(v) for v in item.split("-", 1))
                lengths = range(first, last + 1)
            else:
                lengths = [int(item)]
            for length in lengths:
                # "NxK" sets the count of N, a plain N counts as one run.
                counts[length] = times if times is not None else counts.get(length, 1)
    except ValueError:
        raise argparse.ArgumentTypeError(f"--set {text!r}: bad length list") from None
    bad = [n for n in counts if not 1 <= n <= MAX_LENGTH[ptype]]
    if not counts or bad:
        raise argparse.ArgumentTypeError(
            f"--set {text!r}: lengths must be 1-{MAX_LENGTH[ptype]} for "
            f"{ptype.name[4:]}"
        )
    return ptype, sorted(counts.items())


def _parse_args():
    parser = argparse.ArgumentParser(
        description=__doc__.strip().split("\n\n")[1],
        epilog=__doc__.strip().split("\n\n", 2)[2],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--tx-port", default=TX_PORT, help="TX board serial port")
    parser.add_argument(
        "--rx-port", default=RX_PORT, help="RX board (DIAG build) serial port"
    )
    parser.add_argument("-b", "--baud", type=int, default=115200, help="Baud rate")
    parser.add_argument(
        "-efc", "--enable-flow-control", action="store_true", help="Enable flow control"
    )
    parser.add_argument("--stop-bits", type=int, default=1, help="Number of stop bits")
    parser.add_argument("-c", "--channel", type=int, default=38, help="Channel, 0-78")
    parser.add_argument(
        "--set",
        dest="sets",
        type=_parse_set,
        action="append",
        help="PT:LENGTHS to test, can be given several times (default: the "
        "12_more_tests.md plan)",
    )
    parser.add_argument(
        "-r", "--repeats", type=int, default=1, help="Multiply every run count by this"
    )
    parser.add_argument("--seed", type=int, default=12, help="Shuffle seed")
    parser.add_argument(
        "--no-shuffle", action="store_true", help="Run the lengths in sorted order"
    )
    parser.add_argument(
        "-s", "--seconds", type=float, default=1, help="TX duration of each run"
    )
    parser.add_argument(
        "-p", "--payload", type=int, default=0, help="Payload pattern, 0: PRBS9"
    )
    parser.add_argument(
        "-t", "--tx-power", type=int, default=0, help="TX power, -127 to 20 dBm"
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Output folder (default: saleae_sweep_YYYYmmdd_HHMMSS)",
    )
    parser.add_argument(
        "--no-capture", action="store_true", help="PER only, no Saleae capture"
    )
    parser.add_argument(
        "--export-csv",
        action="store_true",
        help="Also export digital.csv of every capture (bt_rx_decode.py input)",
    )
    parser.add_argument(
        "--digital-channels",
        type=int,
        nargs="+",
        default=list(range(8)),
        help="Saleae digital channels (default: 0-7)",
    )
    parser.add_argument(
        "--sample-rate",
        type=int,
        default=6_250_000,
        help="Digital sample rate in S/s (default: 6250000)",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=1.2,
        choices=[1.2, 1.8, 3.3],
        help="Logic threshold in volts (default: 1.2)",
    )
    parser.add_argument(
        "--buffer-mb", type=int, default=None, help="Saleae capture buffer in MB"
    )
    parser.add_argument(
        "--margin",
        type=float,
        default=0.2,
        help="Capture time before TX starts and after TX ends, in seconds",
    )
    parser.add_argument("--logic-app", default=LOGIC_APP, help="Logic 2 AppImage")
    parser.add_argument(
        "--logic-port", type=int, default=10430, help="Logic 2 automation port"
    )
    parser.add_argument(
        "--device-id", default=None, help="Saleae device id (default: first found)"
    )
    parser.add_argument("--decoder", default=DECODER, help="bt_rx_decode.py path")
    parser.add_argument(
        "--dry-run", action="store_true", help="Print the run plan and exit"
    )
    args = parser.parse_args()

    if args.sets is None:
        args.sets = [_parse_set(text) for text in DEFAULT_SETS]
    if not 0 <= args.channel <= 78:
        parser.error("--channel must be in range 0-78")
    if args.repeats < 1 or args.seconds <= 0 or args.margin < 0:
        parser.error("--repeats and --seconds must be > 0, --margin >= 0")
    if os.path.realpath(args.tx_port) == os.path.realpath(args.rx_port):
        parser.error("--tx-port and --rx-port are the same port")
    if args.output_dir is None:
        args.output_dir = datetime.now().strftime("saleae_sweep_%Y%m%d_%H%M%S")
    return args


def _plan(args):
    """Return the runs as a list of (ptype, length, run) in execution order."""
    rng = random.Random(args.seed)
    runs = []
    for ptype, lengths in args.sets:
        group = [
            (ptype, length, run)
            for length, count in lengths
            for run in range(1, count * args.repeats + 1)
        ]
        if not args.no_shuffle:
            rng.shuffle(group)
            # Renumber the repeats of each length in execution order.
            seen = {}
            ordered = []
            for ptype_len in (item[:2] for item in group):
                seen[ptype_len] = seen.get(ptype_len, 0) + 1
                ordered.append((*ptype_len, seen[ptype_len]))
            group = ordered
        runs.extend(group)
    return runs


def _low_bits(length):
    """Return L0 L1 L2 of the length as a string, L0 (the LSB) first."""
    return "".join(str((length >> bit) & 1) for bit in range(3))


def _find_logic():
    """Return [(pid, argv), ...] of the running Logic 2 main processes.

    Matches the AppImage (its FUSE mount helper keeps the AppImage command
    line) and the Logic.bin it starts. The Electron helper
    processes (argument --type=...) are skipped.
    """
    found = []
    try:
        pids = [int(pid) for pid in os.listdir("/proc") if pid.isdigit()]
    except OSError:
        return found
    for pid in pids:
        if pid == os.getpid():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as cmdline_file:
                argv = cmdline_file.read().decode(errors="replace").split("\0")[:-1]
        except OSError:
            continue
        if not argv or any(arg.startswith("--type=") for arg in argv):
            continue
        exe = os.path.basename(argv[0])
        if exe in ("Logic", "Logic.bin") or (
            exe.startswith("Logic") and exe.endswith(".AppImage")
        ):
            found.append((pid, argv))
    return found


def _open_logic(args):
    """Connect to a running Logic 2, or launch it.

    Returns (manager, device_id, process). process is the launched Logic 2,
    or None when an already running Logic 2 was used.
    """
    from saleae import automation

    process = None
    running = _find_logic()
    if running:
        for pid, argv in running:
            print(f"Logic 2 is running: pid {pid}: {' '.join(argv)}")
        if not any("--disable-gpu" in argv for _, argv in running):
            print("Warning: the running Logic 2 was not started with --disable-gpu")
        try:
            manager = automation.Manager.connect(
                port=args.logic_port, connect_timeout_seconds=5
            )
        except Exception:  # pylint: disable=broad-except
            sys.exit(
                f"Logic 2 is running but its automation server is not on port "
                f"{args.logic_port}. Close Logic 2 and run this script again (it "
                f"launches Logic 2), or restart Logic 2 with:\n  {args.logic_app} "
                f"--disable-gpu --automation --automationPort {args.logic_port}"
            )
        print(f"Connected to running Logic 2 on port {args.logic_port}")
    else:
        print("Logic 2 is not running")
        if not os.access(args.logic_app, os.X_OK):
            sys.exit(f"Logic 2 not found or not executable: {args.logic_app}")
        # Not Manager.launch(): it cannot pass --disable-gpu, and its PID check
        # fails when the AppImage runs Logic 2 as a child process.
        cmd = [args.logic_app, "--disable-gpu", "--automation"]
        cmd += ["--automationPort", str(args.logic_port)]
        print(f"Launching {' '.join(cmd)}")
        process = subprocess.Popen(  # pylint: disable=consider-using-with
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            manager = automation.Manager(
                port=args.logic_port, connect_timeout_seconds=60
            )
        except Exception:
            code = process.poll()
            _close_logic(None, process)
            if code is not None:
                sys.exit(f"Logic 2 exited with code {code} before it was ready")
            raise
    try:
        devices = manager.get_devices()
        for dev in devices:
            print(f"Saleae device: {dev.device_type.name} id={dev.device_id}")
        if args.device_id:
            if args.device_id not in [dev.device_id for dev in devices]:
                sys.exit(f"Saleae device {args.device_id} not found")
            return manager, args.device_id, process
        if not devices:
            sys.exit("No Saleae device found")
        return manager, devices[0].device_id, process
    except BaseException:
        _close_logic(manager, process)
        raise


def _close_logic(manager, process):
    """Close the connection, and stop Logic 2 if this script launched it."""
    if manager is not None:
        manager.close()
    if process is not None:
        # Stop the whole process group: the AppImage runtime and Logic 2.
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _start_capture(manager, device_id, args):
    from saleae import automation

    device_config = automation.LogicDeviceConfiguration(
        enabled_digital_channels=args.digital_channels,
        digital_sample_rate=args.sample_rate,
        digital_threshold_volts=args.threshold,
    )
    capture_config = automation.CaptureConfiguration(
        buffer_size_megabytes=args.buffer_mb,
        capture_mode=automation.ManualCaptureMode(),
    )
    return manager.start_capture(
        device_id=device_id,
        device_configuration=device_config,
        capture_configuration=capture_config,
    )


def _run_once(rx_hci, tx_hci, logic, args, ptype, length, base):
    """Run one test. Returns (start_time, tx_count, rx_count, capture_file, status)."""
    start = datetime.now()
    for name, hci in (("RX", rx_hci), ("TX", tx_hci)):
        status = hci.reset()
        if status != StatusCode.SUCCESS:
            return start, None, None, "", f"{name} reset failed: {status.name}"

    # Start RX first so it is listening when TX starts.
    status = rx_hci.rx_test_bt_vs(channel=args.channel, packet_type=ptype)
    if status != StatusCode.SUCCESS:
        return start, None, None, "", f"RX start failed: {status.name}"

    capture = None
    capturing = False
    capture_file = ""
    try:
        if logic is not None:
            capture = _start_capture(logic[0], logic[1], args)
            capturing = True
            time.sleep(args.margin)

        start = datetime.now()
        status = tx_hci.tx_test_bt_vs(
            channel=args.channel,
            packet_len=length,
            payload=args.payload,
            packet_type=ptype,
            tx_power=args.tx_power,
        )
        if status != StatusCode.SUCCESS:
            rx_hci.test_end_bt_vs()
            return start, None, None, "", f"TX start failed: {status.name}"

        time.sleep(args.seconds)
        tx_count, tx_status = tx_hci.test_end_bt_vs()
        if capture is not None:
            time.sleep(args.margin)
            capture.stop()
            capturing = False
        rx_count, rx_status = rx_hci.test_end_bt_vs()

        if capture is not None:
            capture_file = base + ".sal"
            capture.save_capture(os.path.abspath(os.path.join(args.output_dir, capture_file)))
            if args.export_csv:
                capture.export_raw_data_csv(
                    os.path.abspath(os.path.join(args.output_dir, base)),
                    digital_channels=args.digital_channels,
                )
    finally:
        if capturing:
            capture.stop()
        if capture is not None:
            capture.close()

    if tx_status != StatusCode.SUCCESS or rx_status != StatusCode.SUCCESS:
        return (
            start,
            None,
            None,
            capture_file,
            f"end failed: TX {tx_status.name}, RX {rx_status.name}",
        )
    return start, tx_count, rx_count, capture_file, "OK"


def main():
    """MAIN"""
    # Flush every line, so that the output stays in order with the HCI log
    # (stderr) when piped to tee.
    sys.stdout.reconfigure(line_buffering=True)
    # max_ble_hci forks a timer process for every HCI response. A fork of this
    # process, which runs gRPC threads for the Saleae API, can crash in gRPC
    # ("Check failed: next_worker->state == KICKED"), and a crashed timer looks
    # like an HCI timeout. Fork the timers from a clean server process instead.
    multiprocessing.set_start_method("forkserver")
    args = _parse_args()
    runs = _plan(args)
    total = len(runs)
    per_run = args.seconds + (0 if args.no_capture else 2 * args.margin + 2)
    print(
        f"{total} runs, about {total * per_run / 60:.1f} minutes, "
        f"channel {args.channel}, {args.seconds} s each"
    )
    for idx, (ptype, length, run) in enumerate(runs, 1):
        print(
            f"  {idx:3d}: {ptype.name[4:]:5s} len={length} "
            f"L0L1L2={_low_bits(length)} run={run}"
        )
    if args.dry_run:
        return 0

    os.makedirs(args.output_dir, exist_ok=True)
    logic = None if args.no_capture else _open_logic(args)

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
    csv_path = os.path.join(args.output_dir, "results.csv")
    decode_path = os.path.join(args.output_dir, "decode_all.sh")
    try:
        with open(csv_path, "w", newline="", encoding="utf-8") as csv_file, open(
            decode_path, "w", encoding="utf-8"
        ) as decode_file:
            csv_file.write(f"# Command: {' '.join(shlex.quote(a) for a in sys.argv)}\n")
            csv_file.write(CSV_COMMENTS)
            writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
            writer.writeheader()
            decode_file.write(
                "#!/bin/sh\n"
                "# Decode every capture. Needs digital.csv in each run folder\n"
                "# (--export-csv, or export it from the .sal in Logic 2).\n"
                'cd "$(dirname "$0")" || exit 1\n'
            )

            for idx, (ptype, length, run) in enumerate(runs, 1):
                name = ptype.name[4:]
                base = f"{idx:03d}_{name}_{length}_r{run}"
                start, tx_count, rx_count, capture_file, status = _run_once(
                    rx_hci, tx_hci, logic, args, ptype, length, base
                )
                per = ""
                if status == "OK" and tx_count > 0:
                    per = f"{max(0.0, 100 * (1 - rx_count / tx_count)):.2f}"
                elif status == "OK":
                    status = "TX reported 0 packets"
                writer.writerow(
                    {
                        "index": idx,
                        "timestamp": start.isoformat(timespec="milliseconds"),
                        "channel": args.channel,
                        "packet_type": ptype.value,
                        "packet_type_name": name,
                        "packet_length": length,
                        "length_parity": "odd" if length % 2 else "even",
                        "low_bits": _low_bits(length),
                        "run": run,
                        "seconds": args.seconds,
                        "tx_count": "" if tx_count is None else tx_count,
                        "rx_count": "" if rx_count is None else rx_count,
                        "per_percent": per,
                        "capture_file": capture_file,
                        "status": status,
                    }
                )
                csv_file.flush()
                if capture_file and status == "OK":
                    decode_file.write(
                        f"python3 {shlex.quote(args.decoder)} {base}/digital.csv "
                        f"--tx-count {tx_count} --rx-count {rx_count} "
                        f"--payload-len {length} > {base}_decode.txt\n"
                    )
                    decode_file.flush()
                print(
                    f"[{idx}/{total}] ch={args.channel} {name} len={length} "
                    f"run={run}: tx={tx_count} rx={rx_count} PER={per or 'n/a'} "
                    f"({status}) {capture_file}"
                )
    finally:
        tx_hci.port.close()
        rx_hci.port.close()
        if logic is not None:
            _close_logic(logic[0], logic[2])

    os.chmod(decode_path, 0o755)
    print(f"Results saved to {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
