#! /usr/bin/env python3
"""
02_lut_change.py

Description: CSEM RSSI calibration, stage 1, Step 3 / Test 1 of
             yc/tasks/csem_cal/two_hudson_boards/02_plan.md: static gain.

             Checks that the RSSI register follows the attenuation LUT. brd1 (TX)
             sends a continuous carrier, brd2 (RX) is in an infinite LE RX test
             with the gain locked. For each case one gain code is selected and
             the matching LUT entry is changed while the RSSI is read:

               case bqf2: BQF2 gain code 2 (0x1D3), LUT entry lut_4_atten_2 (0x1CA)
               case lna : LNA  gain code 2 (0x1D1), LUT entry lut_1_atten_2 (0x1C2)

             Expected: the RSSI changes by the same number of LSB as the LUT entry
             (0.5 dB per LSB), so the slope is about +1. A control entry whose gain
             code is not in use (lut_1_atten_0 0x1C0, lut_3_atten_0 0x1C4) must NOT
             change the RSSI.

             Registers are accessed with hds-reg through the APB window
             (0xC004C000 + 4 * CSEM address). Every register that is changed is
             read back after the write, and restored at the end.

Usage:
    python examples/csem_rssi_cal/02_lut_change.py [--tx-port PORT] [--rx-port PORT]
        [-b BAUD] [--no-flow-control] [--stop-bits N] [-c CHANNEL]
        [--cases bqf2,lna] [--lut-values 0x0C,0x00,0x18,0x30]
        [-n SAMPLES] [--interval SECONDS] [--settle SECONDS] [--tolerance LSB]

Log:
    logs/csem_rssi_cal_02_<date>_<time>.log

Note:
    The RSSI must be inside the linear window (not at the bottom or clipped at
    the top). Use antenna distance or attenuation to put it in the middle. The
    script warns when a reading is near either end.
"""
import argparse
import logging
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from max_ble_hci import BleHci
from max_ble_hci.packet_codes import StatusCode

DEFAULT_TX_PORT = "/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_DT03NSU1-if00-port0"
DEFAULT_RX_PORT = "/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_DT03OGQ4-if00-port0"

LOG_DIR = Path(__file__).resolve().parents[2] / "logs"

# CSEM radio registers are reachable at APB_BASE + 4 * CSEM address.
APB_BASE = 0xC004C000
CSEM_RSSI = 0x3BC

# RFTESTCNTL: bit 15 = INFINITETX. 0x8800 = INFINITETX, payload source = CS (CW).
RFTESTCNTL = 0xC00008D0
RFTESTCNTL_CW = 0x00008800

CMD_INFINITE_TEST_ON = bytes.fromhex("0177fc0101")
CMD_INFINITE_TEST_OFF = bytes.fromhex("0177fc0100")

# Static gain (plan Step 3, Test 1, item 1): gain lock on, LNA2 = 1, RF att off,
# LNA = BQF1 = BQF2 = 3 (maximum gain, no LUT entry for code 3).
GAIN_LOCK_REGS = (
    ("AGC_GAIN_LOCK", 0x1CC, 1),
    ("AGC_LNA2_GAIN", 0x1CF, 1),
    ("AGC_RF_ATT", 0x1D0, 0),
    ("AGC_LNA_GAIN", 0x1D1, 3),
    ("AGC_BQF1_GAIN", 0x1D2, 3),
    ("AGC_BQF2_GAIN", 0x1D3, 3),
)

# Each case selects gain code 2 of one stage and changes the matching LUT entry.
CASES = {
    "bqf2": {"name": "BQF2", "gain_reg": 0x1D3, "code": 2, "lut_reg": 0x1CA, "lut_name": "lut_4_atten_2"},
    "lna": {"name": "LNA", "gain_reg": 0x1D1, "code": 2, "lut_reg": 0x1C2, "lut_name": "lut_1_atten_2"},
}

# Entries whose gain code (0) is never selected while the gain is locked at 2 or 3.
CONTROL_LUTS = (("lut_1_atten_0", 0x1C0), ("lut_3_atten_0", 0x1C4))
CONTROL_VALUES = (0x00, 0x30)

LUT_MAX = 0x7F
# RSSI readings closer than this to 0 or 255 are probably not in the linear window.
RSSI_LOW_WARN = 8
RSSI_HIGH_WARN = 240
# Slope of RSSI versus LUT value that counts as "LSB for LSB".
SLOPE_MIN = 0.7
SLOPE_MAX = 1.3

log = logging.getLogger("csem_rssi_cal")


def _apb_addr(csem_addr: int) -> int:
    return APB_BASE + 4 * csem_addr


def _int_list(text):
    return [int(item, 0) for item in text.split(",") if item.strip()]


def _parse_args():
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[1])
    parser.add_argument("--tx-port", default=DEFAULT_TX_PORT, help="brd1 (TX) serial port")
    parser.add_argument("--rx-port", default=DEFAULT_RX_PORT, help="brd2 (RX) serial port")
    parser.add_argument("-b", "--baud", type=int, default=921600, help="Baud rate")
    parser.add_argument(
        "--flow-control",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Hardware flow control. Default: on",
    )
    parser.add_argument("--stop-bits", type=int, default=2, help="Number of stop bits")
    parser.add_argument("-c", "--channel", type=int, default=19, help="BLE channel, 0-39")
    parser.add_argument(
        "--cases",
        default="bqf2",
        help="Comma separated cases to run: bqf2, lna. Default: bqf2",
    )
    parser.add_argument(
        "--lut-values",
        type=_int_list,
        default=[0x0C, 0x00, 0x18, 0x30],
        help="LUT values to write, first one is the default value. Default: 0x0C,0x00,0x18,0x30",
    )
    parser.add_argument("-n", "--samples", type=int, default=10, help="RSSI reads per value")
    parser.add_argument("--interval", type=float, default=0.1, help="Seconds between RSSI reads")
    parser.add_argument("--settle", type=float, default=0.3, help="Seconds to wait after a write")
    parser.add_argument(
        "--tolerance",
        type=float,
        default=4.0,
        help="Largest RSSI change (LSB) of a control entry that still counts as flat. Default: 4",
    )
    return parser.parse_args()


def _setup_logging():
    """Log to the console and to logs/csem_rssi_cal_02_<time>.log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOG_DIR / f"csem_rssi_cal_02_{stamp}.log"
    handler = logging.FileHandler(log_path)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(console)
    return log_path, handler


def _open_board(port, tag, logger_name, args, file_handler):
    hci = BleHci(
        port,
        baud=args.baud,
        id_tag=tag,
        logger_name=logger_name,
        flowcontrol=args.flow_control,
        stopbits=args.stop_bits,
    )
    # Also write the HCI traffic of this board to the log file.
    logging.getLogger(logger_name).addHandler(file_handler)
    return hci


def _require_success(what, status):
    if status != StatusCode.SUCCESS:
        raise RuntimeError(f"{what} failed: {status}")
    log.info("%s: %s", what, status.name)


def _read_reg(hci, addr):
    """Read a 32-bit register with hds-reg (hds-reg returns little-endian bytes)."""
    res = hci.hds_reg(addr, 32)
    data = bytes(res["data"])
    if res.get("status", 0) != 0 or len(data) < 4:
        raise RuntimeError(f"hds-reg read 0x{addr:08X} failed: {res}")
    return int.from_bytes(data[:4], "little")


def _write_reg(hci, addr, value):
    """Write a 32-bit register with hds-reg."""
    evt = hci.hds_reg(addr, 32, write=True, data=value)
    status = getattr(evt, "status", None)
    if status is not None and int(getattr(status, "value", status)) != 0:
        raise RuntimeError(f"hds-reg write 0x{addr:08X} failed: {status}")


def _start_tx(tx, channel):
    """brd1: TX test on the channel, then set INFINITETX for a continuous carrier."""
    _require_success(
        f"brd1 tx_test channel {channel}", tx.tx_test(channel=channel, packet_len=1)
    )
    _write_reg(tx, RFTESTCNTL, RFTESTCNTL_CW)
    after = _read_reg(tx, RFTESTCNTL)
    log.info("brd1 RFTESTCNTL = 0x%08X (expect 0x%08X)", after, RFTESTCNTL_CW)
    if after != RFTESTCNTL_CW:
        raise RuntimeError(f"brd1 RFTESTCNTL is 0x{after:08X}, INFINITETX not set")


class _Radio:
    """CSEM radio registers of brd2 through the APB window, with restore."""

    def __init__(self, rx):
        self.rx = rx
        self.saved = {}  # CSEM address -> original value, in the order first written

    def read(self, csem):
        return _read_reg(self.rx, _apb_addr(csem)) & 0xFF

    def write(self, name, csem, value):
        """Write a register and read it back. The original value is remembered."""
        if csem not in self.saved:
            self.saved[csem] = self.read(csem)
        _write_reg(self.rx, _apb_addr(csem), value)
        back = self.read(csem)
        log.info("  write %-14s 0x%03X = 0x%02X, readback 0x%02X", name, csem, value, back)
        if back != value:
            raise RuntimeError(
                f"{name} (0x{csem:03X}): wrote 0x{value:02X}, read back 0x{back:02X}"
            )

    def restore(self):
        """Put every register that was changed back to its original value."""
        for csem, value in reversed(list(self.saved.items())):
            try:
                _write_reg(self.rx, _apb_addr(csem), value)
                log.info("restore 0x%03X = 0x%02X (readback 0x%02X)", csem, value, self.read(csem))
            except Exception as err:  # pylint: disable=broad-except
                log.warning("restore 0x%03X failed: %s: %s", csem, type(err).__name__, err)
        self.saved.clear()

    def rssi(self, count, interval):
        values = []
        for _ in range(count):
            values.append(self.read(CSEM_RSSI))
            time.sleep(interval)
        return values


def _measure(radio, label, args):
    """Wait for the radio to settle, read the RSSI, return the mean."""
    time.sleep(args.settle)
    values = radio.rssi(args.samples, args.interval)
    mean = statistics.fmean(values)
    log.info(
        "  %-26s mean=%6.1f min=%3d max=%3d spread=%2d  samples: %s",
        label,
        mean,
        min(values),
        max(values),
        max(values) - min(values),
        " ".join(f"{v:02X}" for v in values),
    )
    if min(values) < RSSI_LOW_WARN or max(values) > RSSI_HIGH_WARN:
        log.warning("  RSSI is near 0 or 255, probably not in the linear window")
    return mean


def _slope(xs, ys):
    """Least squares slope of ys against xs."""
    mean_x = statistics.fmean(xs)
    mean_y = statistics.fmean(ys)
    den = sum((x - mean_x) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / den


def _lock_gain(radio):
    log.info("Lock the gain (static gain, all codes 3):")
    for name, csem, value in GAIN_LOCK_REGS:
        radio.write(name, csem, value)


def _run_case(radio, case, args):
    """Test 1 for one gain stage. Returns True if the LUT slope is as expected."""
    name = case["name"]
    log.info("Case %s: gain code %d, LUT entry %s (0x%X)", name, case["code"], case["lut_name"], case["lut_reg"])

    # Reference: code 3 (max gain, no LUT entry). The LUT value plays no role here.
    ref = _measure(radio, f"{name} code 3 (reference)", args)

    radio.write(f"AGC_{name}_GAIN", case["gain_reg"], case["code"])
    values = args.lut_values
    means = []
    for value in values:
        radio.write(case["lut_name"], case["lut_reg"], value)
        means.append(_measure(radio, f"{case['lut_name']} = 0x{value:02X}", args))

    slope = _slope(values, means)
    default_mean = means[0]
    log.info(
        "Case %s: gain step error (code 2 with LUT 0x%02X vs code 3) = %+.1f LSB",
        name,
        values[0],
        default_mean - ref,
    )
    for value, mean in zip(values, means):
        log.info("  LUT 0x%02X (%3d): RSSI change vs 0x%02X = %+6.1f LSB, LUT change = %+4d", value, value, values[0], mean - default_mean, value - values[0])
    ok = SLOPE_MIN <= slope <= SLOPE_MAX
    log.info(
        "Case %s: slope = %+.2f LSB per LUT LSB (expect about +1.0, accepted %.1f to %.1f) -> %s",
        name,
        slope,
        SLOPE_MIN,
        SLOPE_MAX,
        "PASS" if ok else "FAIL",
    )

    # Control: entries of codes that are not in use must not move the RSSI.
    log.info("Case %s: control entries (unused codes), RSSI must stay flat:", name)
    radio.write(case["lut_name"], case["lut_reg"], values[0])
    base = _measure(radio, "control baseline", args)
    control_ok = True
    for lut_name, lut_reg in CONTROL_LUTS:
        for value in CONTROL_VALUES:
            radio.write(lut_name, lut_reg, value)
            mean = _measure(radio, f"{lut_name} = 0x{value:02X}", args)
            flat = abs(mean - base) <= args.tolerance
            control_ok &= flat
            log.info("  %s = 0x%02X: change %+.1f LSB (limit %.1f) -> %s", lut_name, value, mean - base, args.tolerance, "flat" if flat else "MOVED")
    log.info("Case %s: control -> %s", name, "PASS" if control_ok else "FAIL")

    # Back to code 3 for the next case.
    radio.write(f"AGC_{name}_GAIN", case["gain_reg"], 3)
    return ok and control_ok


def _stop_all(tx, rx):
    """Best-effort cleanup, errors are logged and ignored."""
    steps = (
        ("brd1 end_test", lambda: tx.end_test()),
        ("brd2 end_test", lambda: rx.end_test()),
        ("brd2 infinite test off", lambda: rx.write_command_raw(CMD_INFINITE_TEST_OFF)),
        ("brd1 reset", lambda: tx.reset()),
    )
    for name, func in steps:
        try:
            log.info("%s: %s", name, func())
        except Exception as err:  # pylint: disable=broad-except
            log.warning("%s: %s: %s", name, type(err).__name__, err)


def main():
    """MAIN"""
    args = _parse_args()
    if not 0 <= args.channel <= 39:
        sys.exit("--channel must be 0-39")
    if args.samples < 1:
        sys.exit("--samples must be at least 1")
    cases = [item.strip() for item in args.cases.split(",") if item.strip()]
    unknown = [item for item in cases if item not in CASES]
    if unknown or not cases:
        sys.exit(f"--cases must be a list of {', '.join(CASES)}, got: {args.cases}")
    if len(args.lut_values) < 2 or any(not 0 <= v <= LUT_MAX for v in args.lut_values):
        sys.exit(f"--lut-values needs at least 2 values in 0..0x{LUT_MAX:02X}")

    log_path, file_handler = _setup_logging()
    log.info("Log file: %s", log_path)
    log.info(
        "brd1 (TX) %s, brd2 (RX) %s, channel %d, cases %s, LUT values %s",
        args.tx_port,
        args.rx_port,
        args.channel,
        cases,
        [f"0x{v:02X}" for v in args.lut_values],
    )

    tx = _open_board(args.tx_port, "TX", "BRD1_TX", args, file_handler)
    rx = _open_board(args.rx_port, "RX", "BRD2_RX", args, file_handler)
    radio = _Radio(rx)
    results = {}
    try:
        _require_success("brd1 reset", tx.reset())
        _require_success("brd2 reset", rx.reset())
        evt = rx.write_command_raw(CMD_INFINITE_TEST_ON)
        _require_success("brd2 infinite test on (0xFC77)", evt.status)
        _require_success(f"brd2 rx_test channel {args.channel}", rx.rx_test(channel=args.channel))
        _start_tx(tx, args.channel)
        time.sleep(0.5)

        _lock_gain(radio)
        for key in cases:
            results[key] = _run_case(radio, CASES[key], args)
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        radio.restore()
        _stop_all(tx, rx)
        tx.port.close()
        rx.port.close()

    for key in cases:
        log.info("Result %s: %s", CASES[key]["name"], {True: "PASS", False: "FAIL"}.get(results.get(key), "NOT RUN"))
    passed = bool(results) and len(results) == len(cases) and all(results.values())
    log.info("Overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
