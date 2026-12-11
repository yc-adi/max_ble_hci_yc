"""
board.py

Access to the board under test for the RSSI calibration: the HCI link, the CSEM radio
registers (through the hds-reg debug command), and the helpers that calibrate.py and
verify.py share.

Needs:
    - the max_ble_hci package of this repository (BleHci.hds_reg),
    - a controller firmware with the hds-reg debug command (HCI 0xFC80) and the
      infinite test command (HCI 0xFC77).

All RSSI values in this package are raw values of the radio RSSI register 0x3BC
("rssi_reg"), 0.5 dB per LSB.
"""
import argparse
import csv
import logging
import math
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from max_ble_hci import BleHci
from max_ble_hci.packet_codes import StatusCode

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "data"
DEFAULT_PORT = "/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_DT03OGQ4-if00-port0"

# The CMW level is never set above this unless --max-level says so. The safe input
# level of the board was not known when this code was written.
MAX_LEVEL_DBM = -20.0

# CSEM radio registers are reachable at APB_BASE + 4 * CSEM address.
APB_BASE = 0xC004C000
REG_COMMANDS = 0x360  # write only: 0x12 = RX on, 0x13 = leave RX
REG_RX_STATUS = 0x36C  # bit 2 = RX running
REG_RSSI = 0x3BC
CMD_RX_ON = 0x12
CMD_RX_OFF = 0x13
RX_STATUS_BIT = 0x04

# 0xFC77: VS LE set infinite test. Param 1 = infinite, 0 = normal.
CMD_INFINITE_TEST_ON = bytes.fromhex("0177fc0101")
CMD_INFINITE_TEST_OFF = bytes.fromhex("0177fc0100")
CMD_READ_BD_ADDR = bytes.fromhex("01091000")

# Conversion of the CEVA driver, rf_rssi_convert(): dBm = rssi_reg / 2 - 98
# ((rssi_reg >> 1) - 118, plus 20 with RF_EBQ_RSSI_WORKAROUND).
DRIVER_OFFSET_DBM = -98.0

LUT_MAX = 0x7F


class Entry:  # pylint: disable=too-few-public-methods
    """One LUT entry: the gain code it belongs to and where it is stored."""

    def __init__(self, name, lut_reg, stage, gain_reg, code, max_code, nominal):
        self.name = name  # CSEM name of the LUT entry
        self.lut_reg = lut_reg  # CSEM address of the LUT entry
        self.stage = stage  # gain stage
        self.gain_reg = gain_reg  # CSEM address of the gain code of the stage
        self.code = code  # gain code this entry belongs to
        self.max_code = max_code  # gain code of the stage at maximum gain
        self.nominal = nominal  # CSEM nominal value in LSB (0.5 dB)

    @property
    def label(self):
        """Short text for tables."""
        return f"{self.stage} code {self.code}"


# The 10 entries, in the order used in every file of this package.
ENTRIES = (
    Entry("lut_0_atten_1", 0x1BC, "RF_ATT", 0x1D0, 1, 0, 40),
    Entry("lut_1_atten_0", 0x1C0, "LNA", 0x1D1, 0, 3, 36),
    Entry("lut_1_atten_1", 0x1C1, "LNA", 0x1D1, 1, 3, 24),
    Entry("lut_1_atten_2", 0x1C2, "LNA", 0x1D1, 2, 3, 12),
    Entry("lut_3_atten_0", 0x1C4, "BQF1", 0x1D2, 0, 3, 36),
    Entry("lut_3_atten_1", 0x1C5, "BQF1", 0x1D2, 1, 3, 24),
    Entry("lut_3_atten_2", 0x1C6, "BQF1", 0x1D2, 2, 3, 12),
    Entry("lut_4_atten_0", 0x1C8, "BQF2", 0x1D3, 0, 3, 36),
    Entry("lut_4_atten_1", 0x1C9, "BQF2", 0x1D3, 1, 3, 24),
    Entry("lut_4_atten_2", 0x1CA, "BQF2", 0x1D3, 2, 3, 12),
)
ENTRY_NAMES = tuple(e.name for e in ENTRIES)

# Gain registers after radio init (AGC free). An HCI reset does NOT write them again,
# so a killed run can leave its changes in the radio.
GAIN_INIT = (
    ("AGC_GAIN_LOCK", 0x1CC, 0x00),
    ("AGC_LNA2_GAIN", 0x1CF, 0x00),
    ("AGC_RF_ATT", 0x1D0, 0x03),
    ("AGC_LNA_GAIN", 0x1D1, 0x03),
    ("AGC_BQF1_GAIN", 0x1D2, 0x03),
    ("AGC_BQF2_GAIN", 0x1D3, 0x03),
)
# Gain locked at maximum: lock on, LNA2 = 1, RF attenuator off, LNA = BQF1 = BQF2 = 3.
GAIN_LOCK_MAX = (
    ("AGC_GAIN_LOCK", 0x1CC, 1),
    ("AGC_LNA2_GAIN", 0x1CF, 1),
    ("AGC_RF_ATT", 0x1D0, 0),
    ("AGC_LNA_GAIN", 0x1D1, 3),
    ("AGC_BQF1_GAIN", 0x1D2, 3),
    ("AGC_BQF2_GAIN", 0x1D3, 3),
)

log = logging.getLogger("rssi_cal")


def channel_mhz(channel):
    """Centre frequency of a BLE RF channel index (0 = 2402 MHz, 39 = 2480 MHz)."""
    return 2402 + 2 * channel


def int_list(text):
    """argparse type: comma separated integers, 0x prefix allowed."""
    return [int(item, 0) for item in text.split(",") if item.strip()]


def add_common_options(parser):
    """Options that calibrate.py and verify.py share."""
    parser.add_argument("--sn", required=True, help="Board serial number, for example HUD_R1_REVC_#027")
    parser.add_argument("--port", default=DEFAULT_PORT, help="Serial port of the board (HCI UART)")
    parser.add_argument("-b", "--baud", type=int, default=921600, help="Baud rate. Default: 921600")
    parser.add_argument("--flow-control", action=argparse.BooleanOptionalAction, default=True, help="Hardware flow control. Default: on")
    parser.add_argument("--stop-bits", type=int, default=2, help="Number of stop bits. Default: 2")
    parser.add_argument("--channels", type=int_list, default=[0, 19, 39], help="BLE RF channels, comma separated. Default: 0,19,39")
    parser.add_argument("--path-loss", type=float, required=True, help="Loss in dB between the CMW connector and the board antenna connector")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help=f"Folder for the result files. Default: {DEFAULT_OUT_DIR}")
    parser.add_argument("-n", "--samples", type=int, default=10, help="RSSI reads per level. Default: 10")
    parser.add_argument("--interval", type=float, default=0.1, help="Seconds between RSSI reads. Default: 0.1")
    parser.add_argument("--settle", type=float, default=0.3, help="Seconds to wait before the reads of a level. Default: 0.3")
    parser.add_argument("--max-level", type=float, default=MAX_LEVEL_DBM, help=f"Highest CMW level in dBm the script may set. Default: {MAX_LEVEL_DBM:.0f}")


def check_common_options(args):
    """Exit with a message if an option is out of range."""
    if not args.channels or any(not 0 <= ch <= 39 for ch in args.channels):
        sys.exit("--channels must be RF channel indexes 0 to 39")
    if args.samples < 1:
        sys.exit("--samples must be at least 1")
    if not args.sn.strip():
        sys.exit("--sn must not be empty")


def safe_name(text):
    """A serial number as a folder or file name: HUD_R1_REVC_#066 gives HUD_R1_REVC_066."""
    name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in text)
    while "__" in name:
        name = name.replace("__", "_")
    return name


def setup_logging(path):
    """Log to the console and to the file. Returns the file handler."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(console)
    log.info("Log file: %s", path)
    return handler


def stamp_now():
    """Time stamp for file names."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def slope(xs, ys):
    """Least squares slope of ys against xs."""
    mean_x = statistics.fmean(xs)
    mean_y = statistics.fmean(ys)
    den = sum((x - mean_x) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / den


def to_lut(atten):
    """A measured factor (LSB) as a LUT value: rounded to the nearest whole number, halves up."""
    return int(math.floor(atten + 0.5))


def abs_offset_db(k_lsb, path_loss):
    """How many dB the driver's RSSI in dBm reads above the level at the board.

    k_lsb is the mean of rssi_reg - 2 * CMW level.
    """
    return k_lsb / 2 + DRIVER_OFFSET_DBM + path_loss


def append_csv(path, header, row):
    """Append one row to a CSV file. The header is written when the file is new."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    if not new:
        with open(path, newline="", encoding="utf-8") as src:
            first = next(csv.reader(src), None)
        if first != list(header):
            raise RuntimeError(f"{path} has other columns than this version writes. Move it away or use another --out-dir.")
    with open(path, "a", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        if new:
            writer.writerow(header)
        writer.writerow(row)


class Board:
    """The board under test: HCI link plus the CSEM radio registers.

    Every register that is written is remembered and put back by restore().
    """

    def __init__(self, args, file_handler=None):
        log.info("Board %s on %s", args.sn, args.port)
        self.hci = BleHci(args.port, baud=args.baud, id_tag="DUT", logger_name="DUT", flowcontrol=args.flow_control, stopbits=args.stop_bits)
        if file_handler is not None:
            # Also write the HCI traffic to the log file.
            logging.getLogger("DUT").addHandler(file_handler)
        self.args = args
        self.saved = {}  # CSEM address -> original value, in the order first written
        self.last_samples = []

    # ---- HCI ---------------------------------------------------------------
    @staticmethod
    def _require(what, status):
        if status != StatusCode.SUCCESS:
            raise RuntimeError(f"{what} failed: {status}")
        log.info("%s: %s", what, status.name)

    def reset(self):
        """HCI reset."""
        self._require("board reset", self.hci.reset())

    def bd_addr(self):
        """Bluetooth address of the board as text, or '' if it cannot be read."""
        try:
            evt = self.hci.write_command_raw(CMD_READ_BD_ADDR)
            params = bytes(evt.evt_params)
            if evt.status != StatusCode.SUCCESS or len(params) < 10:
                return ""
            return ":".join(f"{b:02X}" for b in reversed(params[4:10]))
        except Exception as err:  # pylint: disable=broad-except
            log.warning("BD address not read: %s: %s", type(err).__name__, err)
            return ""

    def start_rx_test(self, channel):
        """Infinite LE RX test on the channel. The receiver stays on."""
        evt = self.hci.write_command_raw(CMD_INFINITE_TEST_ON)
        self._require("infinite test on (0xFC77)", evt.status)
        self._require(f"rx_test channel {channel}", self.hci.rx_test(channel=channel))

    def stop_rx_test(self):
        """End the RX test and reset. Errors are logged and ignored."""
        steps = (
            ("end_test", self.hci.end_test),
            ("infinite test off", lambda: self.hci.write_command_raw(CMD_INFINITE_TEST_OFF)),
            ("reset", self.hci.reset),
        )
        for name, func in steps:
            try:
                func()
                log.info("%s: done", name)
            except Exception as err:  # pylint: disable=broad-except
                log.warning("%s: %s: %s", name, type(err).__name__, err)

    def close(self):
        """Close the serial port."""
        try:
            self.hci.port.close()
        except Exception as err:  # pylint: disable=broad-except
            log.warning("port close: %s: %s", type(err).__name__, err)

    # ---- radio registers -----------------------------------------------------
    def read(self, csem):
        """Read one CSEM byte register."""
        res = self.hci.hds_reg(APB_BASE + 4 * csem, 32)
        data = bytes(res["data"])
        if res.get("status", 0) != 0 or len(data) < 4:
            raise RuntimeError(f"hds-reg read of CSEM 0x{csem:03X} failed: {res}")
        return int.from_bytes(data[:4], "little") & 0xFF

    def _raw_write(self, csem, value):
        evt = self.hci.hds_reg(APB_BASE + 4 * csem, 32, write=True, data=value)
        status = getattr(evt, "status", None)
        if status is not None and int(getattr(status, "value", status)) != 0:
            raise RuntimeError(f"hds-reg write of CSEM 0x{csem:03X} failed: {status}")

    def write(self, name, csem, value, quiet=False):
        """Write a register and read it back. The original value is remembered."""
        if csem not in self.saved:
            self.saved[csem] = self.read(csem)
        self._raw_write(csem, value)
        back = self.read(csem)
        if not quiet:
            log.info("  write %-16s 0x%03X = 0x%02X, readback 0x%02X", name, csem, value, back)
        if back != value:
            raise RuntimeError(f"{name} (0x{csem:03X}): wrote 0x{value:02X}, read back 0x{back:02X}")

    def restore(self):
        """Put every register that was changed back to its original value."""
        for csem, value in reversed(list(self.saved.items())):
            try:
                self._raw_write(csem, value)
                log.info("restore 0x%03X = 0x%02X (readback 0x%02X)", csem, value, self.read(csem))
            except Exception as err:  # pylint: disable=broad-except
                log.warning("restore 0x%03X failed: %s: %s", csem, type(err).__name__, err)
        self.saved.clear()

    def restart_rx(self, timeout=1.0):
        """Leave RX and start it again (COMMANDS 0x13, then 0x12).

        Needed after the gain lock is written, and before every AGC-free reading: the
        AGC then picks the gain for the present level, as at the start of a packet.
        Raises if RX does not come back.
        """
        self._raw_write(REG_COMMANDS, CMD_RX_OFF)
        time.sleep(0.05)
        self._raw_write(REG_COMMANDS, CMD_RX_ON)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.read(REG_RX_STATUS) & RX_STATUS_BIT:
                return
            time.sleep(0.02)
        raise RuntimeError(f"RX did not restart (rx_status 0x{self.read(REG_RX_STATUS):02X})")

    # ---- LUT and gain ----------------------------------------------------------
    def read_lut(self):
        """The 10 LUT entries as they are in the radio, in the order of ENTRIES."""
        return [self.read(e.lut_reg) for e in ENTRIES]

    def write_lut(self, values):
        """Write the 10 LUT entries, in the order of ENTRIES."""
        for entry, value in zip(ENTRIES, values):
            self.write(entry.name, entry.lut_reg, value)

    def check_start_state(self):
        """Raise if a killed run left the radio changed. Returns the LUT as found."""
        wrong = []
        for name, csem, expected in GAIN_INIT:
            value = self.read(csem)
            if value != expected:
                wrong.append(f"{name} (0x{csem:03X}) = 0x{value:02X}, expected 0x{expected:02X}")
        lut = self.read_lut()
        if not any(lut):
            wrong.append("all 10 LUT entries are 0")
        if wrong:
            raise RuntimeError("the radio registers are not in their start state (left by a killed run?): " + "; ".join(wrong) + ". Reload the firmware.")
        log.info("Radio register check: AGC free, LUT as found: %s", " ".join(str(v) for v in lut))
        return lut

    def lock_gain_max(self):
        """Gain locked at maximum. Takes effect at the RX restart done here."""
        log.info("Lock the gain at maximum:")
        for name, csem, value in GAIN_LOCK_MAX:
            self.write(name, csem, value)
        self.restart_rx()

    # ---- RSSI --------------------------------------------------------------------
    def rssi(self, label):
        """Wait, read rssi_reg args.samples times, return the mean. Samples in last_samples."""
        time.sleep(self.args.settle)
        values = []
        for _ in range(self.args.samples):
            values.append(self.read(REG_RSSI))
            time.sleep(self.args.interval)
        self.last_samples = values
        mean = statistics.fmean(values)
        log.info("  %-34s mean=%6.1f min=%3d max=%3d  samples: %s", label, mean, min(values), max(values), " ".join(f"{v:02X}" for v in values))
        return mean
