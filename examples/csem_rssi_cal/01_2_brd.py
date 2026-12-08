#! /usr/bin/env python3
"""
01_2_brd.py

Description: CSEM RSSI calibration, stage 1, two Hudson boards (see
             yc/tasks/csem_cal/two_hudson_boards/02_plan.md, Steps 1 and 2).

             brd1 (TX) sends a continuous carrier on one BLE channel. brd2
             (RX) is kept in an infinite LE RX test and its RSSI register is
             read twice: first with brd1 silent (noise floor), then with brd1
             transmitting. The RSSI must rise when brd1 is on.

             RSSI is read with hds-reg through the APB window of the radio
             registers (0xC004C000 + 4 * CSEM address). hds-em is not used
             here because its SPI read does not return while the RX test runs.

Boards:
    brd1 (TX), revA: usb-FTDI_FT230X_Basic_UART_DT03NSU1-if00-port0
    brd2 (RX), revC: usb-FTDI_FT230X_Basic_UART_DT03OGQ4-if00-port0

Usage:
    python examples/csem_rssi_cal/01_2_brd.py [--tx-port PORT] [--rx-port PORT]
        [-b BAUD] [--no-flow-control] [--stop-bits N] [-c CHANNEL]
        [-n SAMPLES] [--interval SECONDS] [--min-rise LSB]
        [--count-seconds SECONDS] [--idle-check-seconds SECONDS]

    The defaults match the two boards above (921600 baud, flow control,
    2 stop bits, channel 19).

Packet count (optional, --count-seconds N):
    After the RSSI phases, both boards are reset and brd1 sends normal LE test
    packets (no carrier) on the channel for N seconds. brd2 then reports how many
    packets it received. About 1600 packets per second are expected (1M PHY,
    1 byte payload, 625 us test interval), so N = 3 should give about 4800.

Idle checks (optional, --idle-check-seconds N):
    Before (step 1) and after (step 3) the main test, both boards are reset and
    brd2 listens for N seconds with brd1 silent. Both checks must receive 0
    packets. The second one also proves that resetting brd1 stops its TX.

Log:
    logs/csem_rssi_cal_01_<date>_<time>.log, next to the examples folder.

Warning:
    The two boards must be connected through attenuators. A direct cable
    saturates brd2.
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
CSEM_RSSI_MIN = 0x3BD
CSEM_RSSI_MAX = 0x3BE
CSEM_LUT_4_ATTEN_2 = 0x1CA
LUT_4_ATTEN_2_DEFAULT = 0x0C

# RFTESTCNTL: bit 15 = INFINITETX. 0x8800 = INFINITETX, payload source = CS (CW).
RFTESTCNTL = 0xC00008D0
RFTESTCNTL_CW = 0x00008800

# 0xFC77: VS LE set infinite test. Param 1 = infinite, 0 = normal.
CMD_INFINITE_TEST_ON = bytes.fromhex("0177fc0101")
CMD_INFINITE_TEST_OFF = bytes.fromhex("0177fc0100")

log = logging.getLogger("csem_rssi_cal")


def _apb_addr(csem_addr: int) -> int:
    return APB_BASE + 4 * csem_addr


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
        "-n", "--samples", type=int, default=10, help="RSSI reads per phase"
    )
    parser.add_argument(
        "--interval", type=float, default=0.2, help="Seconds between RSSI reads"
    )
    parser.add_argument(
        "--min-rise",
        type=float,
        default=6.0,
        help="RSSI rise (LSB) between TX off and TX on needed to pass. Default: 6",
    )
    parser.add_argument(
        "--count-seconds",
        type=float,
        default=0,
        help="If > 0, run a packet count phase of this length. Default: 0 (off)",
    )
    parser.add_argument(
        "--idle-check-seconds",
        type=float,
        default=0,
        help="If > 0, listen this long with brd1 silent before and after the test. Default: 0 (off)",
    )
    return parser.parse_args()


def _setup_logging():
    """Log to the console and to logs/csem_rssi_cal_01_<time>.log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOG_DIR / f"csem_rssi_cal_01_{stamp}.log"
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


def _rssi_dbm(rssi):
    """Uncalibrated conversion from the plan: (rssi >> 1) - 118 + 20."""
    return (rssi >> 1) - 118 + 20


def _read_rssi(rx, count, interval):
    values = []
    for _ in range(count):
        values.append(_read_reg(rx, _apb_addr(CSEM_RSSI)) & 0xFF)
        time.sleep(interval)
    return values


def _report(label, values):
    mean = statistics.fmean(values)
    spread = max(values) - min(values)
    log.info(
        "%s: n=%d mean=%.1f min=%d max=%d spread=%d LSB (mean ~ %.1f dBm, uncalibrated)",
        label,
        len(values),
        mean,
        min(values),
        max(values),
        spread,
        _rssi_dbm(int(round(mean))),
    )
    log.info("%s samples: %s", label, " ".join(f"0x{v:02X}" for v in values))
    return mean


def _start_tx(tx, channel):
    """brd1: TX test on the channel, then set INFINITETX for a continuous carrier."""
    _require_success(
        f"brd1 tx_test channel {channel}", tx.tx_test(channel=channel, packet_len=1)
    )
    before = _read_reg(tx, RFTESTCNTL)
    log.info("brd1 RFTESTCNTL before: 0x%08X (expect 0x00001800)", before)
    _write_reg(tx, RFTESTCNTL, RFTESTCNTL_CW)
    after = _read_reg(tx, RFTESTCNTL)
    log.info("brd1 RFTESTCNTL after:  0x%08X (expect 0x%08X)", after, RFTESTCNTL_CW)
    if after != RFTESTCNTL_CW:
        raise RuntimeError(
            f"brd1 RFTESTCNTL is 0x{after:08X}, INFINITETX not set (wanted 0x{RFTESTCNTL_CW:08X})"
        )


# Packets per second of an LE test with a 1 byte payload on the 1M PHY.
EXPECTED_PKT_PER_SEC = 1600


def _count_phase(tx, rx, channel, seconds):
    """Packet mode: brd1 sends test packets, brd2 counts them (no carrier, no infinite flag)."""
    log.info("Phase 3: packet count, %.1f s on channel %d", seconds, channel)
    _require_success("brd1 reset", tx.reset())
    _require_success("brd2 reset", rx.reset())
    # The infinite flag is not wanted here, the board may still hold it from phase 2.
    evt = rx.write_command_raw(CMD_INFINITE_TEST_OFF)
    _require_success("brd2 infinite test off (0xFC77)", evt.status)
    _require_success(f"brd2 rx_test channel {channel}", rx.rx_test(channel=channel))
    _require_success(
        f"brd1 tx_test channel {channel}", tx.tx_test(channel=channel, packet_len=1)
    )
    start = time.monotonic()
    time.sleep(seconds)
    tx_count, tx_status = tx.end_test()
    log.info("brd1 end_test: %s (a TX test always returns 0)", tx_status.name)
    rx_count, rx_status = rx.end_test()
    elapsed = time.monotonic() - start
    _require_success("brd2 end_test", rx_status)
    expected = EXPECTED_PKT_PER_SEC * elapsed
    log.info(
        "brd2 received %d packets in %.2f s (%.0f per s), expected about %.0f (%.1f %%)",
        rx_count,
        elapsed,
        rx_count / elapsed,
        expected,
        100 * rx_count / expected,
    )
    return rx_count


def _idle_check(tx, rx, channel, seconds, label):
    """Both boards reset, brd2 listens with brd1 silent. Returns True if nothing was received."""
    log.info("%s: idle check, brd2 listens %.1f s with brd1 silent", label, seconds)
    _require_success("brd1 reset", tx.reset())
    _require_success("brd2 reset", rx.reset())
    _require_success(f"brd2 rx_test channel {channel}", rx.rx_test(channel=channel))
    time.sleep(seconds)
    rx_count, rx_status = rx.end_test()
    _require_success("brd2 end_test", rx_status)
    ok = rx_count == 0
    log.info("%s: brd2 received %d packets, expected 0 -> %s", label, rx_count, "PASS" if ok else "FAIL")
    return ok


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

    log_path, file_handler = _setup_logging()
    log.info("Log file: %s", log_path)
    log.info(
        "brd1 (TX) %s, brd2 (RX) %s, channel %d (%d MHz), baud %d, flow control %s, stop bits %d",
        args.tx_port,
        args.rx_port,
        args.channel,
        2402 + 2 * args.channel,
        args.baud,
        args.flow_control,
        args.stop_bits,
    )

    tx = _open_board(args.tx_port, "TX", "BRD1_TX", args, file_handler)
    rx = _open_board(args.rx_port, "RX", "BRD2_RX", args, file_handler)
    passed = False
    idle_ok = True
    try:
        if args.idle_check_seconds > 0:
            idle_ok &= _idle_check(tx, rx, args.channel, args.idle_check_seconds, "Step 1")

        # brd2: reset, check the register mapping, then infinite RX test.
        _require_success("brd1 reset", tx.reset())
        _require_success("brd2 reset", rx.reset())
        lut = _read_reg(rx, _apb_addr(CSEM_LUT_4_ATTEN_2)) & 0xFF
        log.info(
            "brd2 lut_4_atten_2 (0x%X) = 0x%02X (default 0x%02X)",
            CSEM_LUT_4_ATTEN_2,
            lut,
            LUT_4_ATTEN_2_DEFAULT,
        )
        if lut != LUT_4_ATTEN_2_DEFAULT:
            log.warning("APB register mapping check failed, RSSI reads may be wrong")

        evt = rx.write_command_raw(CMD_INFINITE_TEST_ON)
        _require_success("brd2 infinite test on (0xFC77)", evt.status)
        _require_success(f"brd2 rx_test channel {args.channel}", rx.rx_test(channel=args.channel))

        # Phase 1: brd1 silent.
        log.info("Phase 1: brd1 not transmitting (noise floor)")
        off_mean = _report("TX off", _read_rssi(rx, args.samples, args.interval))

        # Phase 2: brd1 continuous carrier.
        log.info("Phase 2: brd1 transmitting a continuous carrier")
        _start_tx(tx, args.channel)
        time.sleep(0.5)
        on_values = _read_rssi(rx, args.samples, args.interval)
        on_mean = _report("TX on", on_values)

        rssi_min = _read_reg(rx, _apb_addr(CSEM_RSSI_MIN)) & 0xFF
        rssi_max = _read_reg(rx, _apb_addr(CSEM_RSSI_MAX)) & 0xFF
        log.info("brd2 rssi_min = 0x%02X, rssi_max = 0x%02X", rssi_min, rssi_max)

        rise = on_mean - off_mean
        passed = rise >= args.min_rise
        log.info(
            "RSSI rise with brd1 on: %.1f LSB (about %.1f dB), needed %.1f LSB -> %s",
            rise,
            rise / 2,
            args.min_rise,
            "PASS" if passed else "FAIL",
        )

        if args.count_seconds > 0:
            _stop_all(tx, rx)
            _count_phase(tx, rx, args.channel, args.count_seconds)

        if args.idle_check_seconds > 0:
            idle_ok &= _idle_check(tx, rx, args.channel, args.idle_check_seconds, "Step 3")
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        _stop_all(tx, rx)
        tx.port.close()
        rx.port.close()

    if args.idle_check_seconds > 0:
        log.info("Idle checks: %s", "PASS" if idle_ok else "FAIL")
    sys.exit(0 if passed and idle_ok else 1)


if __name__ == "__main__":
    main()
