#! /usr/bin/env python3
"""
05_e2_lut_restart.py

Experiment E2 of 03_test_plan.md: LUT sweep with an RX restart after every write.

Same test as 02_lut_change.py (plan Step 3, Test 1), but after every register write
the RX is restarted through the COMMANDS register (0x13, then 0x12, wait for
rx_status bit 2), so that the receiver picks up the new gain code and LUT value.

brd1 (TX) sends a continuous carrier, brd2 (RX) is in an infinite LE RX test with
the gain locked.

    case bqf2: BQF2 gain code 2 (0x1D3), LUT entry lut_4_atten_2 (0x1CA)
    case lna : LNA  gain code 2 (0x1D1), LUT entry lut_1_atten_2 (0x1C2)

Pass criteria:
    slope of RSSI against the LUT value between +0.7 and +1.3 LSB per LSB
    control entries (unused codes) change the RSSI by --tolerance or less

Usage:
    python examples/csem_rssi_cal/05_e2_lut_restart.py [--cases bqf2,lna]
        [--lut-values 0x0C,0x00,0x18,0x30] [common options]

Log:
    logs/csem_rssi_cal_05_e2_<date>_<time>.log

Risk: restarting the radio while the CEVA link layer runs its RX test may disturb
the test. A board reset recovers it (done at the end of every run).
"""
import sys
import time

import _common as c
from _common import log


def main():
    """MAIN"""
    parser = c.make_parser(__doc__)
    parser.add_argument(
        "--cases", default="bqf2", help="Comma separated cases: bqf2, lna. Default: bqf2"
    )
    parser.add_argument(
        "--lut-values",
        type=c.int_list,
        default=[0x0C, 0x00, 0x18, 0x30],
        help="LUT values to write, the first one is the default value. Default: 0x0C,0x00,0x18,0x30",
    )
    args = parser.parse_args()
    c.check_common_args(args)
    cases = [item.strip() for item in args.cases.split(",") if item.strip()]
    if not cases or any(item not in c.CASES for item in cases):
        sys.exit(f"--cases must be a list of {', '.join(c.CASES)}, got: {args.cases}")
    if len(args.lut_values) < 2 or any(not 0 <= v <= c.LUT_MAX for v in args.lut_values):
        sys.exit(f"--lut-values needs at least 2 values in 0..0x{c.LUT_MAX:02X}")

    _, file_handler = c.setup_logging("05_e2")
    log.info("cases %s, LUT values %s", cases, [f"0x{v:02X}" for v in args.lut_values])
    tx, rx = c.open_boards(args, file_handler)
    radio = c.Radio(rx)
    results = {}
    try:
        c.require_success("brd1 reset", tx.reset())
        c.require_success("brd2 reset", rx.reset())
        c.start_infinite_rx(rx, args.channel)
        c.start_carrier(tx, args.channel)
        time.sleep(0.5)

        # Does the restart alone change the RSSI? If yes the results are not reliable.
        before = c.measure(radio, "before any change", args)
        radio.restart_rx()
        after = c.measure(radio, "after an RX restart only", args)
        if abs(after - before) > args.tolerance:
            log.warning(
                "The RX restart alone changed the RSSI by %+.1f LSB. The results below are not reliable",
                after - before,
            )

        c.lock_gain(radio)
        for key in cases:
            results[key] = c.run_lut_case(radio, c.CASES[key], args, restart=True)
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        radio.restore()
        c.stop_all(tx, rx)
        tx.port.close()
        rx.port.close()

    for key in cases:
        verdict = {True: "PASS", False: "FAIL"}.get(results.get(key), "NOT RUN")
        log.info("Result %s: %s", c.CASES[key]["name"], verdict)
    passed = len(results) == len(cases) and all(results.values())
    log.info("Overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
