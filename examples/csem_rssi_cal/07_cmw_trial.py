#! /usr/bin/env python3
"""
07_cmw_trial.py

Trial of everything the CSEM RSSI calibration needs, with the R&S CMW270 as the CW
source instead of brd1. One board only (brd2, RX), connected to the CMW by cable.

    CMW RF1 COM --> cable (+ attenuator) --> brd2 RF connector
    host PC --> LAN --> CMW (SCPI socket, port 5025)
    host PC --> UART --> brd2 (HCI, 0xFC80 debug command)

Stages, run in this order (--stop-after ends the run early):

    cmw     CMW control: identity, CW mode, frequency, level, output on and off
    sweep   brd2 in the infinite LE RX test, AGC free. RSSI with the CMW off, then
            at every level of --levels. Expect about 2 LSB per dB
    locked  gain locked at maximum (all codes 3), same level sweep. This is the
            k0 measurement of the CSEM script. The receiver saturates at the higher
            levels; only the points below the knee count for the slope
    gain    LNA code 0 with lut_1_atten_0 = 0 at one level. Expect a drop of about
            36 LSB. Read without and after an RX restart
    lut     LUT sweep of 02_lut_change.py (case bqf2), RX restart only if the gain
            stage needed one

Levels are the CMW levels. The level at the board is the CMW level minus
--path-loss. The script never sets a level above --max-level.

Usage:
    python examples/csem_rssi_cal/07_cmw_trial.py [--stop-after cmw|sweep|locked|gain|lut]
        [--levels=-90,-85,...,-30] [--test-level dBm] [--path-loss dB]
        [--max-level dBm] [--cmw-host IP] [common options]

    A list that starts with a minus sign needs the "=" form: --levels=-90,-80

Log:
    logs/csem_rssi_cal_07_cmw_<date>_<time>.log

At the end the CMW output is off, the CMW settings and every changed radio register
are restored, and the board is reset.
"""
import sys

import _common as c
from _cmw import DEFAULT_HOST, DEFAULT_PORT, Cmw
from _common import log

STAGES = ("cmw", "sweep", "locked", "gain", "lut")
EXPECTED_DROP = 36  # 18 dB in 0.5 dB units
# RSSI slope against the input level: 0.5 dB per LSB, so 2 LSB per dB.
SLOPE_MIN = 1.6
SLOPE_MAX = 2.4
# A sweep point is used for the slope if its RSSI is this far above the CMW-off
# reading and below the top of the range.
WINDOW_MARGIN = 10
WINDOW_TOP = 230
# Above the knee the receiver saturates and the RSSI stops rising. A sweep step with
# less than this slope (LSB per dB) marks the knee; points from there on are left out.
KNEE_SLOPE = 1.0


def level_list(text):
    """argparse type: comma separated levels in dBm."""
    return [float(item) for item in text.split(",") if item.strip()]


def rssi_dbm(rssi):
    """Uncalibrated conversion of the CEVA driver, with the +20 workaround."""
    return rssi / 2 - 118 + 20


def check_cmw(cmw, args, freq_hz):
    """Stage cmw. Returns True if the CMW takes every setting and switches the output."""
    log.info("CMW: %s", cmw.idn)
    log.info("CMW generator path: %s", cmw.routing())
    cmw.save_settings()
    cmw.setup_cw(freq_hz, min(args.levels))
    freq = cmw.frequency()
    level = cmw.level()
    log.info("CMW: CW, %.3f MHz, %.1f dBm (set %.3f MHz, %.1f dBm)", freq / 1e6, level, freq_hz / 1e6, min(args.levels))
    state_on = cmw.output(True)
    state_off = cmw.output(False)
    log.info("CMW output: ON command -> %s, OFF command -> %s", state_on, state_off)
    return abs(freq - freq_hz) < 1 and abs(level - min(args.levels)) < 0.01 and state_on == "ON" and state_off == "OFF"


def sweep(radio, cmw, args, label):
    """RSSI with the CMW off, then at every level. Returns (off, [(level, rssi)])."""
    cmw.output(False)
    off = c.measure(radio, f"{label}: CMW off", args)
    cmw.set_level(min(args.levels))
    cmw.output(True)
    rows = []
    for level in args.levels:
        cmw.set_level(level)
        rows.append((level, c.measure(radio, f"{label}: CMW {level:+.0f} dBm", args)))
    cmw.output(False)
    return off, rows


def linear_window(off, rows):
    """Sweep points above the CMW-off reading and below the saturation knee."""
    window = []
    for index, (level, mean) in enumerate(rows):
        if index + 1 < len(rows):
            next_level, next_mean = rows[index + 1]
            if (next_mean - mean) / (next_level - level) < KNEE_SLOPE:
                break
        if off + WINDOW_MARGIN <= mean <= WINDOW_TOP:
            window.append((level, mean))
    return window


def report_sweep(label, off, rows, args):
    """Log the table and the slope. Returns (receiver sees the CMW, slope is about 2)."""
    log.info("%s: level at the board = CMW level - %.1f dB path loss", label, args.path_loss)
    log.info("  %10s %10s %8s %10s %10s", "CMW dBm", "board dBm", "RSSI", "RSSI dBm", "error dB")
    for level, mean in rows:
        board = level - args.path_loss
        log.info("  %10.1f %10.1f %8.1f %10.1f %+10.1f", level, board, mean, rssi_dbm(mean), rssi_dbm(mean) - board)
    rise = max(mean for _, mean in rows) - off
    seen = rise >= args.min_rise
    log.info("%s: highest RSSI is %+.1f LSB above the CMW-off reading %.1f (needed %.1f) -> %s", label, rise, off, args.min_rise, "PASS" if seen else "FAIL")
    window = linear_window(off, rows)
    if len(window) < len(rows) and window:
        log.info("%s: linear window is %.0f to %.0f dBm (%d of %d points); the rest is at the floor or saturated", label, window[0][0], window[-1][0], len(window), len(rows))
    if len(window) < 3:
        log.info("%s: only %d points in the linear window, no slope -> FAIL", label, len(window))
        return seen, False
    fit = c.slope([lvl for lvl, _ in window], [mean for _, mean in window])
    ok = SLOPE_MIN <= fit <= SLOPE_MAX
    log.info(
        "%s: slope = %+.2f LSB per dB over %d points, %.0f to %.0f dBm (expect about +2.0, accepted %.1f to %.1f) -> %s",
        label, fit, len(window), window[0][0], window[-1][0], SLOPE_MIN, SLOPE_MAX, "PASS" if ok else "FAIL",
    )
    return seen, ok


def pick_level(rows, off, args):
    """CMW level for the gain and LUT stages: --test-level, or the highest linear level.

    The highest level below the saturation knee of the gain-locked sweep leaves the
    most room above the floor for the 36 LSB drop of the gain stage.
    """
    if args.test_level is not None:
        return args.test_level
    window = linear_window(off, rows)
    if not window:
        raise RuntimeError("no sweep point in the linear window, give --test-level")
    return window[-1][0]


def gain_step(radio, args):
    """Stage gain. Returns (applied, live): does LNA code 0 drop the RSSI, and without a restart."""
    ref = c.measure(radio, "LNA code 3 (reference)", args)
    radio.write("lut_1_atten_0", c.CSEM_LUT_1_ATTEN_0, 0x00)
    radio.write("AGC_LNA_GAIN", c.CSEM_LNA_GAIN, 0)
    live = c.measure(radio, "LNA code 0, no RX restart", args)
    radio.restart_rx()
    restarted = c.measure(radio, "LNA code 0, after RX restart", args)
    radio.write("AGC_LNA_GAIN", c.CSEM_LNA_GAIN, 3)
    radio.write("lut_1_atten_0", c.CSEM_LUT_1_ATTEN_0, radio.saved[c.CSEM_LUT_1_ATTEN_0])
    radio.restart_rx()
    back = c.measure(radio, "LNA code 3 again", args)
    log.info("Drop with LNA code 0: %+.1f LSB without a restart, %+.1f LSB after a restart (expected about %d, needed %.1f)", ref - live, ref - restarted, EXPECTED_DROP, args.min_drop)
    log.info("Back at code 3: %+.1f LSB from the reference", back - ref)
    is_live = ref - live >= args.min_drop
    applied = is_live or ref - restarted >= args.min_drop
    if is_live:
        log.info("Gain step: applied without an RX restart")
    elif applied:
        log.info("Gain step: applied only after an RX restart")
    else:
        log.info("Gain step: NOT applied")
    return applied, is_live


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--stop-after", choices=STAGES, default=STAGES[-1], help="Last stage to run. Default: lut")
    parser.add_argument(
        "--levels",
        type=level_list,
        default=list(range(-90, -25, 5)),
        help="CMW levels (dBm) of the sweeps, lowest first. Default: -90 to -30 in 5 dB steps",
    )
    parser.add_argument("--test-level", type=float, default=None, help="CMW level (dBm) of the gain and LUT stages. Default: the highest level below saturation in the gain-locked sweep")
    parser.add_argument("--path-loss", type=float, default=0.0, help="Loss (dB) between the CMW connector and the board. Default: 0")
    parser.add_argument("--max-level", type=float, default=-20.0, help="Highest CMW level (dBm) the script may set. Default: -20")
    parser.add_argument("--min-rise", type=float, default=20.0, help="RSSI rise (LSB) with the CMW on that shows the receiver sees it. Default: 20")
    parser.add_argument("--min-drop", type=float, default=18.0, help="RSSI drop (LSB) of the gain step that counts as applied. Default: 18")
    parser.add_argument(
        "--lut-values",
        type=c.int_list,
        default=[0x0C, 0x00, 0x18, 0x30],
        help="LUT values of the lut stage, the first one is the default value. Default: 0x0C,0x00,0x18,0x30",
    )
    args = parser.parse_args()
    c.check_common_args(args)
    args.levels = sorted(args.levels)
    highest = max(args.levels + ([args.test_level] if args.test_level is not None else []))
    if not args.levels or highest > args.max_level:
        sys.exit(f"--levels and --test-level must not be empty or above --max-level ({args.max_level} dBm)")
    if len(args.lut_values) < 2 or any(not 0 <= v <= c.LUT_MAX for v in args.lut_values):
        sys.exit(f"--lut-values needs at least 2 values in 0..0x{c.LUT_MAX:02X}")
    last = STAGES.index(args.stop_after)
    freq_hz = (2402 + 2 * args.channel) * 1e6

    _, file_handler = c.setup_logging("07_cmw")
    log.info("channel %d (%.0f MHz), levels %s dBm, path loss %.1f dB, stages up to '%s'", args.channel, freq_hz / 1e6, args.levels, args.path_loss, args.stop_after)
    checks = {}
    cmw = None
    rx = None
    radio = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        log.info("Stage cmw: CMW control")
        checks["cmw (control of the CW source)"] = check_cmw(cmw, args, freq_hz)

        if last >= STAGES.index("sweep"):
            log.info("Stage sweep: RX test running, AGC free")
            rx = c.open_rx(args, file_handler)
            radio = c.Radio(rx)
            c.require_success("brd2 reset", rx.reset())
            log.info("Mapping check: lut_4_atten_2 (0x1CA) = 0x%02X (reset value 0x0C)", radio.read(0x1CA))
            c.start_infinite_rx(rx, args.channel)
            off, rows = sweep(radio, cmw, args, "AGC free")
            seen, linear = report_sweep("AGC free", off, rows, args)
            checks["sweep (the receiver sees the CMW)"] = seen
            checks["sweep (RSSI slope about 2 LSB per dB, AGC free)"] = linear

        if last >= STAGES.index("locked"):
            log.info("Stage locked: gain locked at maximum")
            c.lock_gain(radio)
            radio.restart_rx()
            off, rows = sweep(radio, cmw, args, "gain locked")
            _, linear = report_sweep("gain locked", off, rows, args)
            checks["locked (RSSI slope about 2 LSB per dB, gain locked)"] = linear

        if last >= STAGES.index("gain"):
            level = pick_level(rows, off, args)
            log.info("Stage gain: CMW at %.1f dBm", level)
            cmw.set_level(level)
            cmw.output(True)
            applied, live = gain_step(radio, args)
            checks["gain (LNA code 0 drops the RSSI)"] = applied

        if last >= STAGES.index("lut"):
            log.info("Stage lut: CMW at %.1f dBm, RX restart after writes: %s", level, "no" if live else "yes")
            checks["lut (RSSI follows lut_4_atten_2)"] = c.run_lut_case(radio, c.CASES["bqf2"], args, restart=not live)
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        if cmw is not None:
            cmw.close()
        if radio is not None:
            radio.restore()
        if rx is not None:
            c.stop_all(None, rx)
            rx.port.close()

    for name, ok in checks.items():
        log.info("Result %s: %s", name, "PASS" if ok else "FAIL")
    expected = {"cmw": 1, "sweep": 3, "locked": 4, "gain": 5, "lut": 6}[args.stop_after]
    if len(checks) < expected:
        log.info("%d of %d checks did not run", expected - len(checks), expected)
    passed = len(checks) == expected and all(checks.values())
    log.info("Overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
