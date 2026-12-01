#! /usr/bin/env python3
"""
06_e3_idle_sequence.py

Experiment E3 of 03_test_plan.md: CSEM sequence with the CEVA link layer idle
(approach B, 04_from_CSEM_to_CEVA.md section 4.2). This is the flow the final
calibration uses. Run it only if E1 and E2 fail, or to check the final flow.

brd2 (RX) is reset and NO RX test is started. The script drives the radio itself:

    1. sequencer triggers (0x023 + 2n, n = 0..7) = 0, dig_seq_config bit 0 = 0
    2. gain lock on, all gain codes 3
    3. CHANNEL (0x364) = channel, COMMANDS (0x360) = 0x12, wait for rx_status bit 2
    4. RSSI with brd1 silent, then with brd1 sending a continuous carrier
    5. gain step: LNA code 0 with lut_1_atten_0 = 0, expect a drop of about 36 LSB
    6. LUT sweep (same as 05_e2_lut_restart.py), RX restarted after every write
    7. COMMANDS = 0x13, every changed register restored, both boards reset

Register access: --access reg (hds-reg, APB window, default) or --access em
(hds-em, radio SPI; the radio is idle here, so hds-em should not hang).

Usage:
    python examples/csem_rssi_cal/06_e3_idle_sequence.py [--access reg|em]
        [--cases bqf2,lna] [--lut-values 0x0C,0x00,0x18,0x30] [--min-rise LSB]
        [--min-drop LSB] [common options]

Log:
    logs/csem_rssi_cal_06_e3_<date>_<time>.log

Open point: whether the radio takes RX through COMMANDS while the CEVA link layer
is idle. If rx_status never reports RX running, the script stops.
"""
import sys
import time

import _common as c
from _common import log

EXPECTED_DROP = 36  # 18 dB in 0.5 dB units


def _prepare_radio(radio, channel):
    """Steps 1 to 3: triggers off, BLE 1M, static gain, channel, RX on."""
    log.info("Disable the 8 sequencer triggers, BLE 1M:")
    for index in range(8):
        radio.write(f"seq_{index}_trig", c.CSEM_SEQ_TRIG_BASE + 2 * index, 0)
    seq_config = radio.read(c.CSEM_DIG_SEQ_CONFIG)
    radio.write("dig_seq_config", c.CSEM_DIG_SEQ_CONFIG, seq_config & 0xFE)
    c.lock_gain(radio)
    radio.write("CHANNEL", c.CSEM_CHANNEL, channel)
    if not radio.start_rx():
        raise RuntimeError("the radio did not enter RX through COMMANDS = 0x12")


def main():
    """MAIN"""
    parser = c.make_parser(__doc__)
    parser.add_argument(
        "--access",
        choices=("reg", "em"),
        default="reg",
        help="Register access: reg = hds-reg (APB window), em = hds-em (SPI). Default: reg",
    )
    parser.add_argument(
        "--cases", default="bqf2", help="Comma separated cases: bqf2, lna. Default: bqf2"
    )
    parser.add_argument(
        "--lut-values",
        type=c.int_list,
        default=[0x0C, 0x00, 0x18, 0x30],
        help="LUT values to write, the first one is the default value. Default: 0x0C,0x00,0x18,0x30",
    )
    parser.add_argument(
        "--min-rise",
        type=float,
        default=6.0,
        help="RSSI rise (LSB) with brd1 on that shows the receiver works. Default: 6",
    )
    parser.add_argument(
        "--min-drop",
        type=float,
        default=18.0,
        help="RSSI drop (LSB) of the gain step that counts as applied. Default: 18",
    )
    args = parser.parse_args()
    c.check_common_args(args)
    cases = [item.strip() for item in args.cases.split(",") if item.strip()]
    if not cases or any(item not in c.CASES for item in cases):
        sys.exit(f"--cases must be a list of {', '.join(c.CASES)}, got: {args.cases}")
    if len(args.lut_values) < 2 or any(not 0 <= v <= c.LUT_MAX for v in args.lut_values):
        sys.exit(f"--lut-values needs at least 2 values in 0..0x{c.LUT_MAX:02X}")

    _, file_handler = c.setup_logging("06_e3")
    log.info("access %s, cases %s, LUT values %s", args.access, cases, [f"0x{v:02X}" for v in args.lut_values])
    tx, rx = c.open_boards(args, file_handler)
    radio = c.Radio(rx, access=args.access)
    checks = {}
    rx_started = False
    try:
        c.require_success("brd1 reset", tx.reset())
        c.require_success("brd2 reset", rx.reset())

        _prepare_radio(radio, args.channel)
        rx_started = True

        log.info("Receiver check:")
        off = c.measure(radio, "brd1 silent", args)
        c.start_carrier(tx, args.channel)
        time.sleep(0.5)
        ref = c.measure(radio, "brd1 carrier, LNA code 3", args)
        checks["receiver (RSSI rises with brd1 on)"] = ref - off >= args.min_rise
        log.info("RSSI rise with brd1 on: %+.1f LSB (needed %.1f)", ref - off, args.min_rise)

        log.info("Gain step: LNA code 0 (18 dB less gain), lut_1_atten_0 = 0:")
        radio.write("lut_1_atten_0", c.CSEM_LUT_1_ATTEN_0, 0x00)
        radio.write("AGC_LNA_GAIN", c.CSEM_LNA_GAIN, 0)
        radio.restart_rx()
        low = c.measure(radio, "LNA code 0, after RX restart", args)
        radio.write("AGC_LNA_GAIN", c.CSEM_LNA_GAIN, 3)
        radio.write("lut_1_atten_0", c.CSEM_LUT_1_ATTEN_0, radio.saved[c.CSEM_LUT_1_ATTEN_0])
        radio.restart_rx()
        checks["gain step (LNA code 0 drops the RSSI)"] = ref - low >= args.min_drop
        log.info("Drop with LNA code 0: %+.1f LSB (expected about %d, needed %.1f)", ref - low, EXPECTED_DROP, args.min_drop)

        for key in cases:
            name = f"LUT {c.CASES[key]['name']}"
            checks[name] = c.run_lut_case(radio, c.CASES[key], args, restart=True)
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        if rx_started:
            try:
                radio.stop_rx()
            except Exception as err:  # pylint: disable=broad-except
                log.warning("COMMANDS = 0x13 failed: %s: %s", type(err).__name__, err)
        radio.restore()
        c.stop_all(tx, rx)
        tx.port.close()
        rx.port.close()

    for name, ok in checks.items():
        log.info("Result %s: %s", name, "PASS" if ok else "FAIL")
    expected = 2 + len(cases)
    passed = len(checks) == expected and all(checks.values())
    if len(checks) < expected:
        log.info("%d of %d checks did not run", expected - len(checks), expected)
    log.info("Overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
