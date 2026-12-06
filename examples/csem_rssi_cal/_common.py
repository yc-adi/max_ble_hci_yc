"""
_common.py

Shared helpers for the experiment scripts of 03_test_plan.md (04_e1_*, 05_e2_*,
06_e3_*). 01_2_brd.py and 02_lut_change.py are self-contained and do not use this.

Boards:
    brd1 (TX), revA: usb-FTDI_FT230X_Basic_UART_DT03NSU1-if00-port0
    brd2 (RX), revC: usb-FTDI_FT230X_Basic_UART_DT03OGQ4-if00-port0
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

# CSEM register addresses (04_from_CSEM_to_CEVA.md, section 3).
CSEM_DIG_SEQ_CONFIG = 0x01E  # bit 0: 0 = BLE 1M
CSEM_SEQ_TRIG_BASE = 0x023  # dig_seq_seqs_n_trig at 0x023 + 2n, n = 0..7
CSEM_COMMANDS = 0x360  # write only: 0x12 = RX on, 0x13 = leave RX
CSEM_CHANNEL = 0x364
CSEM_RX_STATUS = 0x36C  # bit 2 = RX running
CSEM_RSSI = 0x3BC

CMD_RX_ON = 0x12
CMD_RX_OFF = 0x13
RX_STATUS_BIT = 0x04

# RFTESTCNTL: bit 15 = INFINITETX. 0x8800 = INFINITETX, payload source = CS (CW).
RFTESTCNTL = 0xC00008D0
RFTESTCNTL_CW = 0x00008800

# 0xFC77: VS LE set infinite test. Param 1 = infinite, 0 = normal.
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
CSEM_LNA_GAIN = 0x1D1
CSEM_LUT_1_ATTEN_0 = 0x1C0  # LNA code 0, default 0x24 (18 dB)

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


def apb_addr(csem_addr: int) -> int:
    """Granite address of a CSEM byte register."""
    return APB_BASE + 4 * csem_addr


def int_list(text):
    """argparse type: comma separated integers, 0x prefix allowed."""
    return [int(item, 0) for item in text.split(",") if item.strip()]


def make_parser(description, with_tx=True):
    """Parser with the options every experiment script has.

    with_tx = False leaves out --tx-port (scripts that use the CMW as the source).
    """
    parser = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    if with_tx:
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
    parser.add_argument("-n", "--samples", type=int, default=10, help="RSSI reads per measurement")
    parser.add_argument("--interval", type=float, default=0.1, help="Seconds between RSSI reads")
    parser.add_argument("--settle", type=float, default=0.3, help="Seconds to wait before a measurement")
    parser.add_argument(
        "--tolerance",
        type=float,
        default=4.0,
        help="RSSI change (LSB) that still counts as 'no change'. Default: 4",
    )
    return parser


def check_common_args(args):
    """Exit with a message if a common option is out of range."""
    if not 0 <= args.channel <= 39:
        sys.exit("--channel must be 0-39")
    if args.samples < 1:
        sys.exit("--samples must be at least 1")


def setup_logging(tag):
    """Log to the console and to logs/csem_rssi_cal_<tag>_<time>.log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOG_DIR / f"csem_rssi_cal_{tag}_{stamp}.log"
    handler = logging.FileHandler(log_path)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(console)
    log.info("Log file: %s", log_path)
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


def open_boards(args, file_handler):
    """Open brd1 (TX) and brd2 (RX). Returns (tx, rx)."""
    log.info("brd1 (TX) %s", args.tx_port)
    log.info("brd2 (RX) %s", args.rx_port)
    tx = _open_board(args.tx_port, "TX", "BRD1_TX", args, file_handler)
    rx = _open_board(args.rx_port, "RX", "BRD2_RX", args, file_handler)
    return tx, rx


def open_rx(args, file_handler):
    """Open brd2 (RX) only, for the scripts that use the CMW as the source."""
    log.info("brd2 (RX) %s", args.rx_port)
    return _open_board(args.rx_port, "RX", "BRD2_RX", args, file_handler)


def require_success(what, status):
    """Raise if an HCI status is not SUCCESS."""
    if status != StatusCode.SUCCESS:
        raise RuntimeError(f"{what} failed: {status}")
    log.info("%s: %s", what, status.name)


def read_reg(hci, addr):
    """Read a 32-bit register with hds-reg (hds-reg returns little-endian bytes)."""
    res = hci.hds_reg(addr, 32)
    data = bytes(res["data"])
    if res.get("status", 0) != 0 or len(data) < 4:
        raise RuntimeError(f"hds-reg read 0x{addr:08X} failed: {res}")
    return int.from_bytes(data[:4], "little")


def write_reg(hci, addr, value):
    """Write a 32-bit register with hds-reg."""
    evt = hci.hds_reg(addr, 32, write=True, data=value)
    status = getattr(evt, "status", None)
    if status is not None and int(getattr(status, "value", status)) != 0:
        raise RuntimeError(f"hds-reg write 0x{addr:08X} failed: {status}")


def start_carrier(tx, channel):
    """brd1: TX test on the channel, then set INFINITETX for a continuous carrier."""
    require_success(
        f"brd1 tx_test channel {channel}", tx.tx_test(channel=channel, packet_len=1)
    )
    write_reg(tx, RFTESTCNTL, RFTESTCNTL_CW)
    after = read_reg(tx, RFTESTCNTL)
    log.info("brd1 RFTESTCNTL = 0x%08X (expect 0x%08X)", after, RFTESTCNTL_CW)
    if after != RFTESTCNTL_CW:
        raise RuntimeError(f"brd1 RFTESTCNTL is 0x{after:08X}, INFINITETX not set")


def start_infinite_rx(rx, channel):
    """brd2: infinite LE RX test on the channel (CEVA link layer owns the radio)."""
    evt = rx.write_command_raw(CMD_INFINITE_TEST_ON)
    require_success("brd2 infinite test on (0xFC77)", evt.status)
    require_success(f"brd2 rx_test channel {channel}", rx.rx_test(channel=channel))


class Radio:
    """CSEM radio registers of brd2, with readback and restore.

    access "reg": hds-reg through the APB window (works during the RX test).
    access "em" : hds-em over the radio SPI (only when the radio is idle).
    """

    def __init__(self, rx, access="reg"):
        self.rx = rx
        self.access = access
        self.saved = {}  # CSEM address -> original value, in the order first written

    def read(self, csem):
        """Read one CSEM byte register."""
        if self.access == "em":
            res = self.rx.hds_em(csem, 8)
            data = bytes(res["data"])
            if res.get("status", 0) != 0 or len(data) < 1:
                raise RuntimeError(f"hds-em read 0x{csem:03X} failed: {res}")
            return data[0]
        return read_reg(self.rx, apb_addr(csem)) & 0xFF

    def _raw_write(self, csem, value):
        if self.access == "em":
            evt = self.rx.hds_em(csem, 8, write=True, data=value)
            status = getattr(evt, "status", None)
            if status is not None and int(getattr(status, "value", status)) != 0:
                raise RuntimeError(f"hds-em write 0x{csem:03X} failed: {status}")
        else:
            write_reg(self.rx, apb_addr(csem), value)

    def write(self, name, csem, value):
        """Write a register and read it back. The original value is remembered."""
        if csem not in self.saved:
            self.saved[csem] = self.read(csem)
        self._raw_write(csem, value)
        back = self.read(csem)
        log.info("  write %-16s 0x%03X = 0x%02X, readback 0x%02X", name, csem, value, back)
        if back != value:
            raise RuntimeError(
                f"{name} (0x{csem:03X}): wrote 0x{value:02X}, read back 0x{back:02X}"
            )

    def command(self, value):
        """Write the COMMANDS register (write only, no readback, not restored)."""
        self._raw_write(CSEM_COMMANDS, value)
        log.info("  COMMANDS = 0x%02X", value)

    def rx_running(self):
        """True if bit 2 of rx_status is set."""
        return bool(self.read(CSEM_RX_STATUS) & RX_STATUS_BIT)

    def start_rx(self, timeout=1.0):
        """COMMANDS = 0x12, then wait for rx_status. Returns True if RX started."""
        self.command(CMD_RX_ON)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.rx_running():
                log.info("  rx_status: RX running")
                return True
            time.sleep(0.02)
        log.warning("  rx_status bit 2 not set after %.1f s (status 0x%02X)", timeout, self.read(CSEM_RX_STATUS))
        return False

    def stop_rx(self):
        """COMMANDS = 0x13 (leave RX)."""
        self.command(CMD_RX_OFF)
        time.sleep(0.05)

    def restart_rx(self, timeout=1.0):
        """Leave RX and start it again, so new settings are picked up."""
        self.stop_rx()
        return self.start_rx(timeout)

    def restore(self):
        """Put every register that was changed back to its original value."""
        for csem, value in reversed(list(self.saved.items())):
            try:
                self._raw_write(csem, value)
                log.info("restore 0x%03X = 0x%02X (readback 0x%02X)", csem, value, self.read(csem))
            except Exception as err:  # pylint: disable=broad-except
                log.warning("restore 0x%03X failed: %s: %s", csem, type(err).__name__, err)
        self.saved.clear()

    def rssi(self, count, interval):
        """Read the RSSI register count times."""
        values = []
        for _ in range(count):
            values.append(self.read(CSEM_RSSI))
            time.sleep(interval)
        return values


# Values the firmware loads at radio init (04_from_CSEM_to_CEVA.md, sections 3.1, 3.2;
# the gain registers as read on brd2 after a firmware load). An HCI reset does NOT
# write them again, so a killed script leaves its changes in the radio.
INIT_REGS = (
    ("lut_0_atten_1", 0x1BC, 0x28),
    ("lut_1_atten_0", 0x1C0, 0x24),
    ("lut_1_atten_1", 0x1C1, 0x18),
    ("lut_1_atten_2", 0x1C2, 0x0C),
    ("lut_3_atten_0", 0x1C4, 0x24),
    ("lut_3_atten_1", 0x1C5, 0x18),
    ("lut_3_atten_2", 0x1C6, 0x0C),
    ("lut_4_atten_0", 0x1C8, 0x24),
    ("lut_4_atten_1", 0x1C9, 0x18),
    ("lut_4_atten_2", 0x1CA, 0x0C),
    ("AGC_GAIN_LOCK", 0x1CC, 0x00),
    ("AGC_LNA2_GAIN", 0x1CF, 0x00),
    ("AGC_RF_ATT", 0x1D0, 0x03),
    ("AGC_LNA_GAIN", 0x1D1, 0x03),
    ("AGC_BQF1_GAIN", 0x1D2, 0x03),
    ("AGC_BQF2_GAIN", 0x1D3, 0x03),
)


def check_init_state(radio):
    """Raise if the LUT or the gain registers are not at their init values."""
    wrong = []
    for name, csem, expected in INIT_REGS:
        value = radio.read(csem)
        if value != expected:
            wrong.append(f"{name} (0x{csem:03X}) = 0x{value:02X}, expected 0x{expected:02X}")
    if wrong:
        raise RuntimeError(
            "radio registers are not at their init values (left by a killed run?): "
            + "; ".join(wrong)
            + ". Reload the firmware, or write the values back."
        )
    log.info("Radio register check: the 10 LUT entries and 6 gain registers are at their init values")


def measure(radio, label, args):
    """Wait for the radio to settle, read the RSSI, return the mean.

    The samples of the last call are kept in measure.last_samples.
    """
    time.sleep(args.settle)
    values = radio.rssi(args.samples, args.interval)
    measure.last_samples = values
    mean = statistics.fmean(values)
    log.info(
        "  %-34s mean=%6.1f min=%3d max=%3d spread=%2d  samples: %s",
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


def slope(xs, ys):
    """Least squares slope of ys against xs."""
    mean_x = statistics.fmean(xs)
    mean_y = statistics.fmean(ys)
    den = sum((x - mean_x) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / den


def lock_gain(radio):
    """Static gain: lock on, all gain codes 3."""
    log.info("Lock the gain (static gain, all codes 3):")
    for name, csem, value in GAIN_LOCK_REGS:
        radio.write(name, csem, value)


def run_lut_case(radio, case, args, restart):
    """Plan Step 3, Test 1 for one gain stage.

    With restart = True the RX is restarted (COMMANDS 0x13, 0x12) after every
    register write, before the RSSI is read. Returns True if the LUT slope is as
    expected and the control entries leave the RSSI flat.
    """

    def apply():
        if restart:
            radio.restart_rx()

    name = case["name"]
    log.info(
        "Case %s: gain code %d, LUT entry %s (0x%X), RX restart after writes: %s",
        name,
        case["code"],
        case["lut_name"],
        case["lut_reg"],
        "yes" if restart else "no",
    )

    # Reference: code 3 (max gain, no LUT entry). The LUT value plays no role here.
    apply()
    ref = measure(radio, f"{name} code 3 (reference)", args)

    radio.write(f"AGC_{name}_GAIN", case["gain_reg"], case["code"])
    values = args.lut_values
    means = []
    for value in values:
        radio.write(case["lut_name"], case["lut_reg"], value)
        apply()
        means.append(measure(radio, f"{case['lut_name']} = 0x{value:02X}", args))

    fit = slope(values, means)
    log.info(
        "Case %s: gain step error (code %d with LUT 0x%02X vs code 3) = %+.1f LSB",
        name,
        case["code"],
        values[0],
        means[0] - ref,
    )
    for value, mean in zip(values, means):
        log.info(
            "  LUT 0x%02X (%3d): RSSI change vs 0x%02X = %+6.1f LSB, LUT change = %+4d",
            value,
            value,
            values[0],
            mean - means[0],
            value - values[0],
        )
    ok = SLOPE_MIN <= fit <= SLOPE_MAX
    log.info(
        "Case %s: slope = %+.2f LSB per LUT LSB (expect about +1.0, accepted %.1f to %.1f) -> %s",
        name,
        fit,
        SLOPE_MIN,
        SLOPE_MAX,
        "PASS" if ok else "FAIL",
    )

    # Control: entries of codes that are not in use must not move the RSSI.
    log.info("Case %s: control entries (unused codes), RSSI must stay flat:", name)
    radio.write(case["lut_name"], case["lut_reg"], values[0])
    apply()
    base = measure(radio, "control baseline", args)
    control_ok = True
    for lut_name, lut_reg in CONTROL_LUTS:
        for value in CONTROL_VALUES:
            radio.write(lut_name, lut_reg, value)
            apply()
            mean = measure(radio, f"{lut_name} = 0x{value:02X}", args)
            flat = abs(mean - base) <= args.tolerance
            control_ok &= flat
            log.info(
                "  %s = 0x%02X: change %+.1f LSB (limit %.1f) -> %s",
                lut_name,
                value,
                mean - base,
                args.tolerance,
                "flat" if flat else "MOVED",
            )
    log.info("Case %s: control -> %s", name, "PASS" if control_ok else "FAIL")

    # Back to code 3 for the next case.
    radio.write(f"AGC_{name}_GAIN", case["gain_reg"], 3)
    return ok and control_ok


def stop_all(tx, rx):
    """Best-effort cleanup, errors are logged and ignored. tx may be None (no brd1)."""
    steps = [
        ("brd2 end_test", rx.end_test),
        ("brd2 infinite test off", lambda: rx.write_command_raw(CMD_INFINITE_TEST_OFF)),
        ("brd2 reset", rx.reset),
    ]
    if tx is not None:
        steps.insert(0, ("brd1 end_test", tx.end_test))
        steps.insert(3, ("brd1 reset", tx.reset))
    for name, func in steps:
        try:
            log.info("%s: %s", name, func())
        except Exception as err:  # pylint: disable=broad-except
            log.warning("%s: %s: %s", name, type(err).__name__, err)
