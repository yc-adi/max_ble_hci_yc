#! /usr/bin/env python3
"""
step3_gain_lock.py

Step 3 of the calibration bring-up: does the gain lock at maximum gain work, and
does it give the constant k0?

    With the gain locked the AGC can no longer lower the gain. The RSSI then follows
    the level only up to the point where the receiver saturates, and stays flat
    above it. In the straight part, rssi = 2 * level + k0. k0 is the reference of
    the whole calibration (CSEM script: k0 = RSSI_SWEEP() at maximum gain).

Nothing else is tested here: the LUT is not changed and no gain code other than the
maximum is used. Steps 1 and 2 must pass first.

What the script does:

    1. board: reset, check that the LUT and gain registers are at their init values,
       infinite LE RX test on the channel
    2. at one level (--probe-level): RSSI with the AGC free, after the gain lock is
       written, and after an RX restart (COMMANDS 0x13, then 0x12). For information:
       the lock takes effect only at the restart
    3. RSSI with the CMW off (the floor), then at every level from --start to --stop
    4. k0 = mean of (rssi - 2 * level) over the points in the window
       floor + --margin < rssi <= --rssi-max, and the slope of a line through them
    5. gain registers restored, CMW settings restored, RX test ended, board reset

Pass criteria:

    - the lock is in effect: the RSSI is flat at the top of the sweep (it changes by
      at most --flat-tol LSB over the last --flat-span dB), where the AGC-free
      receiver of Step 2 kept rising
    - at least --min-points points are in the window
    - the slope over the window is between --slope-min and --slope-max LSB per dB

Levels are CMW levels. The level at the board is the CMW level minus --path-loss.

Usage (from the repo root):
    python examples/csem_rssi_cal/cal/step3_gain_lock.py [--start dBm] [--stop dBm]
        [--step dB] [--rssi-max LSB] [--path-loss dB] [-c CHANNEL] [common options]

    A negative value needs the "=" form: --start=-100

Output:
    examples/csem_rssi_cal/cal/results/step3/step3_<date>_<time>.csv
    logs/csem_rssi_cal_step3_<date>_<time>.log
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

RESULT_DIR = HERE / "results" / "step3"
MAX_LEVEL_DBM = -20.0
# Second window, for comparison only: the upper limit of the CSEM script.
CSEM_RSSI_MAX = 80.0


def window_fit(rows, low, high):
    """k, slope and the points with low < rssi <= high. k is None without points."""
    points = [r for r in rows if low < r["mean"] <= high]
    if not points:
        return None, None, points
    k = statistics.fmean(r["mean"] - 2 * r["level"] for r in points)
    fit = c.slope([r["level"] for r in points], [r["mean"] for r in points]) if len(points) > 1 else None
    return k, fit, points


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--start", type=float, default=-100.0, help="First CMW level in dBm. Default: -100")
    parser.add_argument("--stop", type=float, default=-30.0, help=f"Last CMW level in dBm, at most {MAX_LEVEL_DBM:.0f}. Default: -30")
    parser.add_argument("--step", type=float, default=2.0, help="Level step in dB. Default: 2 (as the CSEM script)")
    parser.add_argument("--probe-level", type=float, default=-40.0, help="CMW level (dBm) of the before/after-restart readings. Default: -40, where the free AGC has lowered the gain")
    parser.add_argument("--path-loss", type=float, default=7.9, help="Loss (dB) between the CMW and the board antenna connector. Default: 7.9")
    parser.add_argument("--result-dir", type=Path, default=RESULT_DIR, help=f"Folder for the result files. Default: {RESULT_DIR}")
    parser.add_argument("--margin", type=float, default=20.0, help="Window: RSSI more than this (LSB) above the floor. Default: 20 (CSEM)")
    parser.add_argument("--rssi-max", type=float, default=64.0, help="Window: RSSI at most this. Default: 64 (CSEM uses 80)")
    parser.add_argument("--min-points", type=int, default=5, help="Points needed in the window. Default: 5")
    parser.add_argument("--slope-min", type=float, default=1.8, help="Lowest accepted slope in LSB per dB. Default: 1.8")
    parser.add_argument("--slope-max", type=float, default=2.2, help="Highest accepted slope in LSB per dB. Default: 2.2")
    parser.add_argument("--flat-span", type=float, default=10.0, help="The RSSI must be flat over this many dB at the top of the sweep. Default: 10")
    parser.add_argument("--flat-tol", type=float, default=4.0, help="Largest RSSI change (LSB) that counts as flat. Default: 4")
    args = parser.parse_args()
    c.check_common_args(args)
    if args.stop > MAX_LEVEL_DBM or args.start > args.stop or args.step <= 0 or args.probe_level > MAX_LEVEL_DBM:
        sys.exit(f"need --start <= --stop <= {MAX_LEVEL_DBM:.0f} dBm, --probe-level <= {MAX_LEVEL_DBM:.0f} dBm and --step > 0")
    freq_hz = (2402 + 2 * args.channel) * 1e6
    levels = []
    level = args.start
    while level <= args.stop + 1e-9:
        levels.append(round(level, 3))
        level += args.step

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    _, file_handler = c.setup_logging("step3")
    log.info(
        "Step 3: channel %d (%.0f MHz), CMW %.0f to %.0f dBm in %.0f dB steps (%d levels), path loss %.1f dB",
        args.channel, freq_hz / 1e6, levels[0], levels[-1], args.step, len(levels), args.path_loss,
    )
    checks = {}
    rows = []
    summary = {}
    cmw = None
    rx = None
    radio = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        log.info("CMW: %s", cmw.idn)
        cmw.save_settings()
        cmw.setup_cw(freq_hz, args.probe_level)

        rx = c.open_rx(args, file_handler)
        radio = c.Radio(rx)
        c.require_success("board reset", rx.reset())
        c.check_init_state(radio)
        c.start_infinite_rx(rx, args.channel)

        log.info("Gain lock at %.0f dBm (RSSI in LSB, mean of %d reads):", args.probe_level, args.samples)
        cmw.output(True)
        summary["probe_free"] = c.measure(radio, "AGC free", args)
        c.lock_gain(radio)
        summary["probe_locked_no_restart"] = c.measure(radio, "lock written, no RX restart", args)
        if not radio.restart_rx():
            raise RuntimeError("RX did not restart after the gain lock")
        summary["probe_locked_restart"] = c.measure(radio, "lock written, after RX restart", args)
        cmw.output(False)

        log.info("Level sweep with the gain locked at maximum:")
        floor = c.measure(radio, "CMW off (floor)", args)
        floor_samples = list(c.measure.last_samples)
        cmw.set_level(levels[0])
        cmw.output(True)
        for level in levels:
            cmw.set_level(level)
            mean = c.measure(radio, f"CMW {level:+.0f} dBm", args)
            rows.append({"level": level, "mean": mean, "samples": list(c.measure.last_samples)})
        cmw.output(False)

        low = floor + args.margin
        k0, fit, points = window_fit(rows, low, args.rssi_max)
        k0_csem, fit_csem, points_csem = window_fit(rows, low, CSEM_RSSI_MAX)
        for r in rows:
            r["used"] = r in points
        top = [r["mean"] for r in rows if r["level"] >= levels[-1] - args.flat_span - 1e-9]
        flat = max(top) - min(top)
        summary.update(floor=floor, k0=k0, slope=fit, n_points=len(points), k0_csem=k0_csem,
                       slope_csem=fit_csem, n_points_csem=len(points_csem), saturation=statistics.fmean(top), flat=flat)

        checks["the gain lock is in effect (RSSI flat at the top of the sweep)"] = flat <= args.flat_tol
        checks[f"at least {args.min_points} points in the window"] = len(points) >= args.min_points
        checks[f"slope between {args.slope_min} and {args.slope_max} LSB per dB"] = fit is not None and args.slope_min <= fit <= args.slope_max

        log.info("Floor %.1f LSB. Window: RSSI above %.1f and at most %.0f LSB", floor, low, args.rssi_max)
        log.info("Top of the sweep (%.0f to %.0f dBm): RSSI %.1f LSB, changes by %.1f LSB (limit %.1f)", levels[-1] - args.flat_span, levels[-1], summary["saturation"], flat, args.flat_tol)
        if k0 is not None:
            log.info(
                "k0 = %.2f LSB at the CMW, %.2f LSB at the board; %d points, %.0f to %.0f dBm, slope %s LSB per dB",
                k0, k0 + 2 * args.path_loss, len(points), points[0]["level"], points[-1]["level"],
                f"{fit:+.3f}" if fit is not None else "-",
            )
        if k0_csem is not None:
            log.info(
                "For comparison, window up to %.0f LSB (CSEM): k0 = %.2f, %d points, slope %s",
                CSEM_RSSI_MAX, k0_csem, len(points_csem), f"{fit_csem:+.3f}" if fit_csem is not None else "-",
            )
        log.info(
            "For information, at %.0f dBm: AGC free %.1f, lock written without restart %.1f, after restart %.1f LSB",
            args.probe_level, summary["probe_free"], summary["probe_locked_no_restart"], summary["probe_locked_restart"],
        )

        args.result_dir.mkdir(parents=True, exist_ok=True)
        path = args.result_dir / f"step3_{stamp}.csv"
        with open(path, "w", encoding="utf-8") as out:
            out.write("cmw_dbm,board_dbm,rssi_mean_lsb,rssi_min_lsb,rssi_max_lsb,in_window,rssi_minus_2x_level,samples_hex\n")
            out.write(f"off,off,{floor:.2f},{min(floor_samples)},{max(floor_samples)},no,,{' '.join(f'{v:02X}' for v in floor_samples)}\n")
            for r in rows:
                out.write(
                    f"{r['level']:.1f},{r['level'] - args.path_loss:.1f},{r['mean']:.2f},{min(r['samples'])},{max(r['samples'])},"
                    f"{'yes' if r['used'] else 'no'},{r['mean'] - 2 * r['level']:.2f},{' '.join(f'{v:02X}' for v in r['samples'])}\n"
                )
            out.write("# summary\n")
            for key, value in summary.items():
                out.write(f"# {key},{'' if value is None else round(value, 3)}\n")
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
        log.info("%d of 3 checks did not run", 3 - len(checks))
    log.info("Step 3 overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
