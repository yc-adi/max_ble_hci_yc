#! /usr/bin/env python3
"""
04_e1_gain_step.py

Experiment E1 of 03_test_plan.md: does a large gain change reach the receiver?

brd1 (TX) sends a continuous carrier, brd2 (RX) is in an infinite LE RX test with
the gain locked. The LNA gain code is changed from 3 (max) to 0 (18 dB less) with
the matching LUT entry (lut_1_atten_0) set to 0, so nothing compensates the step.
If the gain code reaches the receiver, the RSSI drops by about 36 LSB.

The RSSI is read twice after the change: first with the RX test left running,
then after an RX restart through the COMMANDS register (0x13, then 0x12).

Outcomes:
    drops without a restart     -> the gain code is applied live (H1 is wrong)
    drops only after a restart  -> settings are latched at RX start (H1)
    never drops                 -> H2 or an access problem, go to E3

Usage:
    python examples/csem_rssi_cal/04_e1_gain_step.py [--min-drop LSB] [common options]

Log:
    logs/csem_rssi_cal_04_e1_<date>_<time>.log

Exit code: 0 if the RSSI dropped (with or without a restart), otherwise 1.
"""
import sys
import time

import _common as c
from _common import log

EXPECTED_DROP = 36  # 18 dB in 0.5 dB units


def main():
    """MAIN"""
    parser = c.make_parser(__doc__)
    parser.add_argument(
        "--min-drop",
        type=float,
        default=18.0,
        help="RSSI drop (LSB) that counts as 'the gain code reached the receiver'. Default: 18",
    )
    args = parser.parse_args()
    c.check_common_args(args)

    _, file_handler = c.setup_logging("04_e1")
    tx, rx = c.open_boards(args, file_handler)
    radio = c.Radio(rx)
    outcome = None
    try:
        c.require_success("brd1 reset", tx.reset())
        c.require_success("brd2 reset", rx.reset())
        c.start_infinite_rx(rx, args.channel)
        c.start_carrier(tx, args.channel)
        time.sleep(0.5)

        c.lock_gain(radio)
        log.info("Reference, LNA code 3:")
        ref = c.measure(radio, "LNA code 3, RX test running", args)
        restarted = radio.restart_rx()
        ref_restart = c.measure(radio, "LNA code 3, after RX restart", args)
        restart_shift = ref_restart - ref
        if abs(restart_shift) > args.tolerance:
            log.warning(
                "The RX restart alone changed the RSSI by %+.1f LSB. The 'after restart' result below is not reliable",
                restart_shift,
            )

        log.info("LNA code 0 (18 dB less gain), lut_1_atten_0 = 0 (no compensation):")
        radio.write("lut_1_atten_0", c.CSEM_LUT_1_ATTEN_0, 0x00)
        radio.write("AGC_LNA_GAIN", c.CSEM_LNA_GAIN, 0)
        live = c.measure(radio, "LNA code 0, no restart", args)
        radio.restart_rx()
        after = c.measure(radio, "LNA code 0, after RX restart", args)

        log.info("Back to LNA code 3:")
        radio.write("AGC_LNA_GAIN", c.CSEM_LNA_GAIN, 3)
        radio.restart_rx()
        back = c.measure(radio, "LNA code 3 again, after restart", args)

        drop_live = ref - live
        drop_after = ref_restart - after
        log.info("RX restart reported running: %s", restarted)
        log.info("Drop without a restart: %+.1f LSB (expected about %d)", drop_live, EXPECTED_DROP)
        log.info("Drop after a restart:   %+.1f LSB (expected about %d)", drop_after, EXPECTED_DROP)
        log.info("Back at code 3: %+.1f LSB from the restart reference", back - ref_restart)

        if drop_live >= args.min_drop:
            outcome = "LIVE: the gain code is applied while RX runs (H1 is wrong). Next: check the LUT itself (H3)"
        elif drop_after >= args.min_drop and abs(restart_shift) <= args.tolerance:
            outcome = "RESTART: the gain code is applied only after an RX restart (H1). Next: E2"
        else:
            outcome = None
            log.info("Outcome: NONE: the RSSI never dropped by %.0f LSB. H2 or an access problem. Next: E3", args.min_drop)
        if outcome:
            log.info("Outcome: %s", outcome)
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        radio.restore()
        c.stop_all(tx, rx)
        tx.port.close()
        rx.port.close()

    sys.exit(0 if outcome else 1)


if __name__ == "__main__":
    main()
