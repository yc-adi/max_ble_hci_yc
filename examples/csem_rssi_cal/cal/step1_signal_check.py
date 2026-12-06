#! /usr/bin/env python3
"""
step1_signal_check.py

Step 1 of the calibration bring-up: does the setup work at all?

    The CMW generates a CW signal, the board receives it, and the RSSI register
    shows it.

Nothing else is tested here: no gain lock, no LUT, no level sweep.

    CMW270 RF1 COM --> cable --> board antenna connector
    host PC --> LAN --> CMW (SCPI socket)      host PC --> UART --> board (HCI)

What the script does:

    1. CMW: CW at the channel frequency, one level, output off
    2. board: reset, infinite LE RX test on the channel
    3. RSSI with the CMW off
    4. RSSI with the CMW on
    5. RSSI with the CMW off again
    6. CMW settings restored, RX test ended, board reset

Pass criteria:

    - the RSSI with the CMW on is at least --min-rise LSB above the RSSI with it off
    - with the CMW off again the RSSI is back within --tolerance LSB of the first
      off reading

Usage (from the repo root):
    python examples/csem_rssi_cal/cal/step1_signal_check.py [--level dBm]
        [--path-loss dB] [-c CHANNEL] [--min-rise LSB] [common options]

Log:
    logs/csem_rssi_cal_step1_<date>_<time>.log
"""
import sys
from pathlib import Path

# _common.py and _cmw.py are in the parent folder.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import _common as c  # noqa: E402  pylint: disable=wrong-import-position
from _cmw import DEFAULT_HOST, DEFAULT_PORT, Cmw  # noqa: E402  pylint: disable=wrong-import-position
from _common import log  # noqa: E402  pylint: disable=wrong-import-position

MAX_LEVEL_DBM = -20.0


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.set_defaults(tolerance=10.0)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--level", type=float, default=-50.0, help=f"CMW level in dBm, at most {MAX_LEVEL_DBM:.0f}. Default: -50")
    parser.add_argument("--path-loss", type=float, default=7.9, help="Loss (dB) between the CMW and the board antenna connector. Default: 7.9")
    parser.add_argument("--min-rise", type=float, default=20.0, help="RSSI rise (LSB) with the CMW on that counts as received. Default: 20")
    args = parser.parse_args()
    c.check_common_args(args)
    if args.level > MAX_LEVEL_DBM:
        sys.exit(f"--level must not be above {MAX_LEVEL_DBM:.0f} dBm")
    freq_hz = (2402 + 2 * args.channel) * 1e6

    _, file_handler = c.setup_logging("step1")
    log.info(
        "Step 1: channel %d (%.0f MHz), CMW level %.1f dBm, path loss %.1f dB, level at the board %.1f dBm",
        args.channel, freq_hz / 1e6, args.level, args.path_loss, args.level - args.path_loss,
    )
    checks = {}
    cmw = None
    rx = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        log.info("CMW: %s", cmw.idn)
        log.info("CMW generator path: %s", cmw.routing())
        cmw.save_settings()
        cmw.setup_cw(freq_hz, args.level)
        log.info("CMW set to CW, %.3f MHz, %.1f dBm, output OFF", cmw.frequency() / 1e6, cmw.level())

        rx = c.open_rx(args, file_handler)
        radio = c.Radio(rx)
        c.require_success("board reset", rx.reset())
        c.start_infinite_rx(rx, args.channel)

        log.info("RSSI readings (register value, 0.5 dB per LSB):")
        off_1 = c.measure(radio, "CMW off", args)
        log.info("CMW output -> %s", cmw.output(True))
        on = c.measure(radio, f"CMW on, {args.level:.0f} dBm", args)
        log.info("CMW output -> %s", cmw.output(False))
        off_2 = c.measure(radio, "CMW off again", args)

        rise = on - off_1
        back = off_2 - off_1
        checks["the board receives the CMW signal"] = rise >= args.min_rise
        checks["the RSSI goes back when the CMW is off"] = abs(back) <= args.tolerance
        log.info("RSSI rise with the CMW on: %+.1f LSB (needed %.1f)", rise, args.min_rise)
        log.info("RSSI with the CMW off again: %+.1f LSB from the first reading (limit %.1f)", back, args.tolerance)
        log.info(
            "For information: RSSI %.1f is %.1f dBm with the uncalibrated conversion (rssi / 2 - 98); level at the board is %.1f dBm",
            on, on / 2 - 98, args.level - args.path_loss,
        )
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        if cmw is not None:
            cmw.close()
        if rx is not None:
            c.stop_all(None, rx)
            rx.port.close()

    for name, ok in checks.items():
        log.info("Result %s: %s", name, "PASS" if ok else "FAIL")
    passed = len(checks) == 2 and all(checks.values())
    if len(checks) < 2:
        log.info("The checks did not run")
    log.info("Step 1 overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
