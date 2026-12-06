#! /usr/bin/env python3
"""
step6_verify.py

Step 6 of the calibration bring-up: with the AGC free, is the RSSI closer to a
straight line with the calibrated LUT than with the default LUT?

    With the AGC free the radio lowers its gain as the level rises, and adds the LUT
    value of the gain setting in use back to the RSSI. If a LUT value does not match
    the real attenuation, the RSSI jumps where the AGC changes the gain. The error

        err = rssi - 2 * level

    should be the same at every level. The step compares how much err varies over
    the level range, with the default LUT and with the LUT of Step 5.

Nothing else is tested here: the gain is not locked. Steps 1 to 5 must pass first.

What the script does:

    1. board: reset, check that the LUT and gain registers are at their init values,
       infinite LE RX test on the channel (AGC free)
    2. floor (CMW off)
    3. sweep A: default LUT, RSSI at every level from --start to --stop
    4. the 10 LUT entries are set to the calibrated values (--lut)
    5. sweep B: calibrated LUT
       (with --lut2: the second LUT is written and sweep D is done with it)
    6. the 10 LUT entries are set back to the default values
    7. sweep C: default LUT again, to see how well a sweep repeats
    8. CMW restored, RX test ended, board reset

In every sweep, RX is restarted (COMMANDS 0x13, then 0x12) at each level before the
reading. The AGC then picks the gain for that level, as at the start of a packet.
Without it the AGC only lowers the gain: once the level has been high, the receiver
stays at low gain and weak levels read low and noisy (found with the first runs).

For each sweep, over the levels where the RSSI of sweep A is more than --margin LSB
above the floor: the mean of err (the offset), and how far err is from that mean
(largest distance, RMS, and highest minus lowest).

Pass criteria:

    - sweeps A and C (both default LUT) agree: mean absolute difference at most
      --repeat-tol LSB
    - with the calibrated LUT the RMS of err around its mean is smaller than with
      the default LUT (mean of A and C)
    - with the calibrated LUT no level is further than --err-max LSB from the mean

Levels are CMW levels. The level at the board is the CMW level minus --path-loss.

Usage (from the repo root):
    python examples/csem_rssi_cal/cal/step6_verify.py [--start dBm] [--stop dBm]
        [--step dB] [--lut v,v,...] [--path-loss dB] [-c CHANNEL] [common options]

    A negative value needs the "=" form: --start=-90

Output:
    examples/csem_rssi_cal/cal/results/step6/step6_<date>_<time>.csv
    logs/csem_rssi_cal_step6_<date>_<time>.log
"""
import argparse
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
# _common.py and _cmw.py are in the parent folder.
sys.path.insert(0, str(HERE.parent))

import _common as c  # noqa: E402  pylint: disable=wrong-import-position
from _cmw import DEFAULT_HOST, DEFAULT_PORT, Cmw  # noqa: E402  pylint: disable=wrong-import-position
from _common import log  # noqa: E402  pylint: disable=wrong-import-position

RESULT_DIR = HERE / "results" / "step6"
MAX_LEVEL_DBM = -20.0

# LUT entry, address, default value, calibrated value (Step 5, mean of 5 runs, brd2, channel 19)
LUT = (
    ("lut_0_atten_1", 0x1BC, 0x28, 35),
    ("lut_1_atten_0", 0x1C0, 0x24, 38),
    ("lut_1_atten_1", 0x1C1, 0x18, 26),
    ("lut_1_atten_2", 0x1C2, 0x0C, 14),
    ("lut_3_atten_0", 0x1C4, 0x24, 35),
    ("lut_3_atten_1", 0x1C5, 0x18, 23),
    ("lut_3_atten_2", 0x1C6, 0x0C, 11),
    ("lut_4_atten_0", 0x1C8, 0x24, 35),
    ("lut_4_atten_1", 0x1C9, 0x18, 23),
    ("lut_4_atten_2", 0x1CA, 0x0C, 12),
)


def write_lut(radio, values):
    """Write the 10 LUT entries."""
    for (name, reg, _, _), value in zip(LUT, values):
        radio.write(name, reg, value)


def sweep(radio, cmw, args, levels, name):
    """RSSI mean at every level. Returns a list of (mean, samples).

    RX is restarted at every level before the reading (unless --no-level-restart),
    so the AGC picks the gain for that level, as it does at the start of a packet.
    Without the restart the AGC only lowers the gain: after a strong level it stays
    at low gain and the weak levels read low and noisy.
    """
    log.info("Sweep %s:", name)
    out = []
    for level in levels:
        cmw.set_level(level)
        if args.level_restart and not radio.restart_rx():
            raise RuntimeError(f"RX did not restart at {level} dBm")
        mean = c.measure(radio, f"{name}, CMW {level:+.0f} dBm", args)
        out.append((mean, list(c.measure.last_samples)))
    return out


def stats(levels, readings, used):
    """Offset and spread of err = rssi - 2 * level over the used levels."""
    err = [readings[i][0] - 2 * levels[i] for i in used]
    offset = statistics.fmean(err)
    dev = [e - offset for e in err]
    worst = max(range(len(dev)), key=lambda i: abs(dev[i]))
    return {
        "offset": offset,
        "rms": math.sqrt(statistics.fmean(d * d for d in dev)),
        "worst": dev[worst],
        "worst_level": levels[used[worst]],
        "span": max(err) - min(err),
        "slope": c.slope([levels[i] for i in used], [readings[i][0] for i in used]),
    }


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--start", type=float, default=-90.0, help="First CMW level in dBm. Default: -90")
    parser.add_argument("--stop", type=float, default=-20.0, help=f"Last CMW level in dBm, at most {MAX_LEVEL_DBM:.0f}. Default: -20")
    parser.add_argument("--step", type=float, default=1.0, help="Level step in dB. Default: 1")
    parser.add_argument("--lut", type=c.int_list, default=[entry[3] for entry in LUT], help="The 10 calibrated LUT values, in the order " + ", ".join(entry[0] for entry in LUT) + ". Default: the Step 5 result")
    parser.add_argument("--level-restart", action=argparse.BooleanOptionalAction, default=True, help="Restart RX (COMMANDS 0x13, 0x12) at every level before the reading. Default: on")
    parser.add_argument("--lut2", type=c.int_list, default=None, help="A second set of 10 calibrated LUT values, same order as --lut. If given, one more sweep (D) is done with it, after sweep B. For information only, it is not part of the pass criteria")
    parser.add_argument("--path-loss", type=float, default=7.9, help="Loss (dB) between the CMW and the board antenna connector. Default: 7.9")
    parser.add_argument("--result-dir", type=Path, default=RESULT_DIR, help=f"Folder for the result files. Default: {RESULT_DIR}")
    parser.add_argument("--margin", type=float, default=20.0, help="Levels are used where the RSSI is more than this (LSB) above the floor. Default: 20")
    parser.add_argument("--repeat-tol", type=float, default=1.0, help="Largest accepted mean absolute difference between the two default sweeps (LSB). Default: 1")
    parser.add_argument("--err-max", type=float, default=3.0, help="Calibrated LUT: largest accepted distance of err from its mean (LSB). Default: 3")
    args = parser.parse_args()
    c.check_common_args(args)
    if args.stop > MAX_LEVEL_DBM or args.start > args.stop or args.step <= 0:
        sys.exit(f"need --start <= --stop <= {MAX_LEVEL_DBM:.0f} dBm and --step > 0")
    if len(args.lut) != len(LUT) or not all(0 <= v <= c.LUT_MAX for v in args.lut):
        sys.exit(f"--lut needs {len(LUT)} values from 0 to {c.LUT_MAX}")
    if args.lut2 is not None and (len(args.lut2) != len(LUT) or not all(0 <= v <= c.LUT_MAX for v in args.lut2)):
        sys.exit(f"--lut2 needs {len(LUT)} values from 0 to {c.LUT_MAX}")
    freq_hz = (2402 + 2 * args.channel) * 1e6
    levels = []
    level = args.start
    while level <= args.stop + 1e-9:
        levels.append(round(level, 3))
        level += args.step
    defaults = [entry[2] for entry in LUT]

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    _, file_handler = c.setup_logging("step6")
    log.info(
        "Step 6: channel %d (%.0f MHz), CMW %.0f to %.0f dBm in %.0f dB steps (%d levels), path loss %.1f dB",
        args.channel, freq_hz / 1e6, levels[0], levels[-1], args.step, len(levels), args.path_loss,
    )
    log.info("Default LUT:    %s", " ".join(f"{v:d}" for v in defaults))
    log.info("Calibrated LUT: %s", " ".join(f"{v:d}" for v in args.lut))
    if args.lut2 is not None:
        log.info("Second LUT:     %s", " ".join(f"{v:d}" for v in args.lut2))
    checks = {}
    cmw = None
    rx = None
    radio = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        log.info("CMW: %s", cmw.idn)
        cmw.save_settings()
        cmw.setup_cw(freq_hz, levels[0])

        rx = c.open_rx(args, file_handler)
        radio = c.Radio(rx)
        c.require_success("board reset", rx.reset())
        c.check_init_state(radio)
        c.start_infinite_rx(rx, args.channel)

        floor = c.measure(radio, "CMW off (floor)", args)
        cmw.output(True)
        sweep_a = sweep(radio, cmw, args, levels, "A default LUT")
        log.info("Write the calibrated LUT:")
        write_lut(radio, args.lut)
        sweep_b = sweep(radio, cmw, args, levels, "B calibrated LUT")
        sweep_d = None
        if args.lut2 is not None:
            log.info("Write the second LUT:")
            write_lut(radio, args.lut2)
            sweep_d = sweep(radio, cmw, args, levels, "D second LUT")
        log.info("Write the default LUT:")
        write_lut(radio, defaults)
        sweep_c = sweep(radio, cmw, args, levels, "C default LUT")
        cmw.output(False)

        used = [i for i in range(len(levels)) if sweep_a[i][0] > floor + args.margin]
        if len(used) < 5:
            raise RuntimeError("fewer than 5 levels are above the floor")
        res = {name: stats(levels, data, used) for name, data in (("A", sweep_a), ("B", sweep_b), ("C", sweep_c))}
        if sweep_d is not None:
            res["D"] = stats(levels, sweep_d, used)
        repeat = statistics.fmean(abs(sweep_a[i][0] - sweep_c[i][0]) for i in used)
        repeat_max = max(abs(sweep_a[i][0] - sweep_c[i][0]) for i in used)
        rms_default = (res["A"]["rms"] + res["C"]["rms"]) / 2

        log.info("Floor %.1f LSB. Levels used: %.0f to %.0f dBm (%d levels)", floor, levels[used[0]], levels[used[-1]], len(used))
        log.info("  %-18s %9s %8s %16s %8s %8s", "sweep", "offset", "RMS", "largest distance", "span", "slope")
        for name, label in (("A", "A default LUT"), ("B", "B calibrated LUT"), ("D", "D second LUT"), ("C", "C default LUT")):
            if name not in res:
                continue
            r = res[name]
            log.info(
                "  %-18s %9.2f %8.2f %+7.2f at %+4.0f %8.2f %8.3f",
                label, r["offset"], r["rms"], r["worst"], r["worst_level"], r["span"], r["slope"],
            )
        log.info("  offset = mean of (rssi - 2 * level); RMS, largest distance and span (highest minus lowest) are of (rssi - 2 * level) around the offset, in LSB")
        log.info("Sweeps A and C differ by %.2f LSB on average, %.2f LSB at most (limit of the average %.1f)", repeat, repeat_max, args.repeat_tol)
        log.info("RMS with the default LUT %.2f LSB (%.2f dB), with the calibrated LUT %.2f LSB (%.2f dB)", rms_default, rms_default / 2, res["B"]["rms"], res["B"]["rms"] / 2)

        checks["the two default sweeps agree"] = repeat <= args.repeat_tol
        checks["the calibrated LUT gives a smaller RMS than the default LUT"] = res["B"]["rms"] < rms_default
        checks[f"calibrated LUT: no level further than {args.err_max:.0f} LSB from the mean"] = abs(res["B"]["worst"]) <= args.err_max

        args.result_dir.mkdir(parents=True, exist_ok=True)
        path = args.result_dir / f"step6_{stamp}.csv"
        with open(path, "w", encoding="utf-8") as out:
            out.write("cmw_dbm,board_dbm,used,rssi_a_default_lsb,rssi_b_calibrated_lsb,rssi_c_default_lsb,err_a_lsb,err_b_lsb,err_c_lsb,b_minus_a_lsb,samples_a_hex,samples_b_hex,samples_c_hex")
            out.write(",rssi_d_second_lsb,err_d_lsb,samples_d_hex\n" if sweep_d is not None else "\n")
            for i, level in enumerate(levels):
                a, b, cc = sweep_a[i], sweep_b[i], sweep_c[i]
                out.write(
                    f"{level:.1f},{level - args.path_loss:.1f},{'yes' if i in used else 'no'},{a[0]:.2f},{b[0]:.2f},{cc[0]:.2f},"
                    f"{a[0] - 2 * level:.2f},{b[0] - 2 * level:.2f},{cc[0] - 2 * level:.2f},{b[0] - a[0]:.2f},"
                    + ",".join(" ".join(f"{v:02X}" for v in s[1]) for s in (a, b, cc))
                )
                if sweep_d is not None:
                    d = sweep_d[i]
                    out.write(f",{d[0]:.2f},{d[0] - 2 * level:.2f},{' '.join(f'{v:02X}' for v in d[1])}")
                out.write("\n")
            out.write(f"# floor_lsb,{floor:.2f}\n")
            out.write(f"# default_lut,{' '.join(str(v) for v in defaults)}\n# calibrated_lut,{' '.join(str(v) for v in args.lut)}\n")
            if args.lut2 is not None:
                out.write(f"# second_lut,{' '.join(str(v) for v in args.lut2)}\n")
            out.write(f"# channel,{args.channel}\n")
            for name, r in res.items():
                out.write(
                    f"# sweep_{name}: offset_lsb,{r['offset']:.3f},rms_lsb,{r['rms']:.3f},largest_distance_lsb,{r['worst']:.2f},"
                    f"at_dbm,{r['worst_level']:.0f},span_lsb,{r['span']:.2f},slope,{r['slope']:.4f}\n"
                )
            out.write(f"# a_c_mean_abs_diff_lsb,{repeat:.3f}\n# a_c_max_abs_diff_lsb,{repeat_max:.2f}\n")
        log.info("Result file: %s", path)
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
    passed = len(checks) == 3 and all(checks.values())
    if len(checks) < 3:
        log.info("The checks did not run")
    log.info("Step 6 overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
