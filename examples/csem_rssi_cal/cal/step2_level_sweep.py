#! /usr/bin/env python3
"""
step2_level_sweep.py

Step 2 of the calibration bring-up: with the AGC free, does the RSSI follow the CMW
level?

    The RSSI register has 0.5 dB per LSB, so the RSSI must rise by about 2 LSB for
    every dB of input level.

Nothing else is tested here: no gain lock, no LUT change. Step 1
(step1_signal_check.py) must pass first.

What the script does:

    1. board: reset, check that the LUT and gain registers are at their init values,
       infinite LE RX test on the channel
    2. RSSI with the CMW off (the floor)
    3. CMW on, RSSI at every level from --start to --stop in --step dB
    4. straight line fitted through the points that are clearly above the floor
    5. CMW settings restored, RX test ended, board reset

Pass criteria:

    - at least --min-points points are above the floor by --margin LSB
    - the slope of the fitted line is between --slope-min and --slope-max LSB per dB
    - no point is further than --max-residual LSB from the fitted line

Levels are CMW levels. The level at the board is the CMW level minus --path-loss.

Usage (from the repo root):
    python examples/csem_rssi_cal/cal/step2_level_sweep.py [--start dBm] [--stop dBm]
        [--step dB] [--path-loss dB] [-c CHANNEL] [common options]

    A negative value needs the "=" form: --start=-90

Output:
    examples/csem_rssi_cal/cal/results/step2/step2_<date>_<time>.csv
    logs/csem_rssi_cal_step2_<date>_<time>.log
"""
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

RESULT_DIR = HERE / "results" / "step2"
MAX_LEVEL_DBM = -20.0
# Uncalibrated conversion of the CEVA driver: dBm = rssi / 2 - 118 + 20.
CONVERSION_OFFSET_DBM = -98.0


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--start", type=float, default=-90.0, help="First CMW level in dBm. Default: -90")
    parser.add_argument("--stop", type=float, default=-30.0, help=f"Last CMW level in dBm, at most {MAX_LEVEL_DBM:.0f}. Default: -30")
    parser.add_argument("--step", type=float, default=5.0, help="Level step in dB. Default: 5")
    parser.add_argument("--path-loss", type=float, default=7.9, help="Loss (dB) between the CMW and the board antenna connector. Default: 7.9")
    parser.add_argument("--result-dir", type=Path, default=RESULT_DIR, help=f"Folder for the result files. Default: {RESULT_DIR}")
    parser.add_argument("--margin", type=float, default=20.0, help="A point is used for the line if its RSSI is this far (LSB) above the floor. Default: 20")
    parser.add_argument("--min-points", type=int, default=5, help="Points needed for the line. Default: 5")
    parser.add_argument("--slope-min", type=float, default=1.8, help="Lowest accepted slope in LSB per dB. Default: 1.8")
    parser.add_argument("--slope-max", type=float, default=2.2, help="Highest accepted slope in LSB per dB. Default: 2.2")
    parser.add_argument("--max-residual", type=float, default=4.0, help="Largest accepted distance (LSB) of a point from the line. Default: 4 (2 dB)")
    args = parser.parse_args()
    c.check_common_args(args)
    if args.stop > MAX_LEVEL_DBM or args.start > args.stop or args.step <= 0:
        sys.exit(f"need --start <= --stop <= {MAX_LEVEL_DBM:.0f} dBm and --step > 0")
    freq_hz = (2402 + 2 * args.channel) * 1e6
    levels = []
    level = args.start
    while level <= args.stop + 1e-9:
        levels.append(round(level, 3))
        level += args.step

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    _, file_handler = c.setup_logging("step2")
    log.info(
        "Step 2: channel %d (%.0f MHz), CMW %.0f to %.0f dBm in %.0f dB steps (%d levels), path loss %.1f dB",
        args.channel, freq_hz / 1e6, levels[0], levels[-1], args.step, len(levels), args.path_loss,
    )
    checks = {}
    rows = []
    floor = None
    floor_samples = []
    cmw = None
    rx = None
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

        log.info("RSSI readings (register value in LSB, 0.5 dB per LSB, mean of %d reads):", args.samples)
        floor = c.measure(radio, "CMW off (floor)", args)
        floor_samples = list(c.measure.last_samples)
        cmw.output(True)
        for level in levels:
            cmw.set_level(level)
            mean = c.measure(radio, f"CMW {level:+.0f} dBm", args)
            rows.append({"level": level, "mean": mean, "samples": list(c.measure.last_samples)})
        cmw.output(False)

        used = [r for r in rows if r["mean"] >= floor + args.margin]
        for r in rows:
            r["used"] = r in used
        checks[f"at least {args.min_points} points above the floor"] = len(used) >= args.min_points
        log.info("Floor %.1f LSB; %d of %d points are at least %.0f LSB above it", floor, len(used), len(rows), args.margin)
        if len(used) >= 2:
            xs = [r["level"] for r in used]
            ys = [r["mean"] for r in used]
            fit = c.slope(xs, ys)
            intercept = statistics.fmean(ys) - fit * statistics.fmean(xs)
            for r in rows:
                r["residual"] = r["mean"] - (fit * r["level"] + intercept)
            worst = max(used, key=lambda r: abs(r["residual"]))
            checks[f"slope between {args.slope_min} and {args.slope_max} LSB per dB"] = args.slope_min <= fit <= args.slope_max
            checks[f"every point within {args.max_residual:.0f} LSB of the line"] = abs(worst["residual"]) <= args.max_residual
            log.info("Fitted line over %.0f to %.0f dBm: RSSI = %.3f * level + %.2f", xs[0], xs[-1], fit, intercept)
            log.info("Slope: %+.3f LSB per dB (expected 2.0)", fit)
            log.info("Largest distance from the line: %+.2f LSB (%+.2f dB) at %.0f dBm", worst["residual"], worst["residual"] / 2, worst["level"])

        log.info("  %9s %10s %10s %6s %10s %10s %9s", "CMW dBm", "board dBm", "RSSI LSB", "used", "resid LSB", "RSSI dBm", "error dB")
        for r in rows:
            board = r["level"] - args.path_loss
            dbm = r["mean"] / 2 + CONVERSION_OFFSET_DBM
            r["board"], r["dbm"], r["error"] = board, dbm, dbm - board
            log.info(
                "  %9.1f %10.1f %10.1f %6s %10s %10.1f %+9.1f",
                r["level"], board, r["mean"], "yes" if r["used"] else "no",
                f"{r['residual']:+.2f}" if "residual" in r else "-", dbm, r["error"],
            )
    except Exception as err:  # pylint: disable=broad-except
        log.error("%s: %s", type(err).__name__, err)
    finally:
        if cmw is not None:
            cmw.close()
        if rx is not None:
            c.stop_all(None, rx)
            rx.port.close()

    if rows and "error" in rows[-1]:
        args.result_dir.mkdir(parents=True, exist_ok=True)
        path = args.result_dir / f"step2_{stamp}.csv"
        with open(path, "w", encoding="utf-8") as out:
            out.write("cmw_dbm,board_dbm,rssi_mean_lsb,rssi_min_lsb,rssi_max_lsb,used,residual_lsb,rssi_dbm_uncal,error_db,samples_hex\n")
            out.write(f"off,off,{floor:.2f},{min(floor_samples)},{max(floor_samples)},no,,,,{' '.join(f'{v:02X}' for v in floor_samples)}\n")
            for r in rows:
                out.write(
                    f"{r['level']:.1f},{r['board']:.1f},{r['mean']:.2f},{min(r['samples'])},{max(r['samples'])},"
                    f"{'yes' if r['used'] else 'no'},{r.get('residual', float('nan')):.2f},{r['dbm']:.2f},{r['error']:.2f},"
                    f"{' '.join(f'{v:02X}' for v in r['samples'])}\n"
                )
        log.info("Result file: %s", path)

    for name, ok in checks.items():
        log.info("Result %s: %s", name, "PASS" if ok else "FAIL")
    passed = len(checks) == 3 and all(checks.values())
    if len(checks) < 3:
        log.info("%d of 3 checks did not run", 3 - len(checks))
    log.info("Step 2 overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
