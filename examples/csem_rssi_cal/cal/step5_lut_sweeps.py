#! /usr/bin/env python3
"""
step5_lut_sweeps.py

Step 5 of the calibration bring-up: the 10 LUT values, from level sweeps (the CSEM
method).

    With the gain locked and the LUT cleared, rssi = 2 * level + k in the straight
    part of the receiver. k0 is k at maximum gain. For each of the 10 gain settings
    (one stage at a lower gain code, the others at maximum) a sweep gives its k.
    The LUT value of that setting is

        LUT = round(k0 - k)          (1 LSB = 0.5 dB)

    which is the attenuation of the setting, so the radio can add it back.

The LUT values are only measured and reported here. They are not left in the radio,
and they are not verified with the AGC free; that is Step 6. Steps 1 to 4 must pass
first.

Sweep range: the window of usable readings (floor + --margin < rssi <= --rssi-max)
is about 18 dB wide. At maximum gain it is at about -87 to -69 dBm at the CMW. A
setting with a nominal attenuation of N LSB moves it up by N / 2 dB. So each sweep
goes from --start to --stop, shifted up by N / 2 dB, which covers the window with a
few points to spare on both sides. The CSEM script sweeps the whole level range and
uses the same kind of window.

What the script does:

    1. board: reset, check that the LUT and gain registers are at their init values,
       infinite LE RX test on the channel
    2. the 10 LUT entries are set to 0, gain locked at maximum, RX restarted
    3. floor (CMW off)
    4. sweep at maximum gain: k0
    5. for each of the 10 settings: set the gain code, sweep, k, set the stage back
       to maximum
    6. sweep at maximum gain again: k0 at the end, to see whether anything drifted.
       The LUT values use the mean of the two k0
    7. LUT and gain registers restored, CMW restored, RX test ended, board reset

Pass criteria:

    - every one of the 12 sweeps has at least --min-points points in the window, a
      slope between --slope-min and --slope-max LSB per dB, and no point in the
      window further than --resid-max LSB from 2 * level + k
    - k0 at the end is within --ref-tol LSB of k0 at the start
    - every LUT value is within --tolerance LSB of the nominal value

Levels are CMW levels. The level at the board is the CMW level minus --path-loss.
The path loss cancels in k0 - k, so the LUT values do not depend on it.

Usage (from the repo root):
    python examples/csem_rssi_cal/cal/step5_lut_sweeps.py [--start dBm] [--stop dBm]
        [--step dB] [--rssi-max LSB] [--path-loss dB] [-c CHANNEL] [common options]

    A negative value needs the "=" form: --start=-92

Output:
    examples/csem_rssi_cal/cal/results/step5/step5_<date>_<time>_points.csv
    examples/csem_rssi_cal/cal/results/step5/step5_<date>_<time>_lut.csv
    logs/csem_rssi_cal_step5_<date>_<time>.log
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

RESULT_DIR = HERE / "results" / "step5"
MAX_LEVEL_DBM = -20.0

# stage, gain register, gain code, code at maximum gain, LUT entry, LUT address, nominal LUT value (LSB)
SETTINGS = (
    ("BQF2", 0x1D3, 2, 3, "lut_4_atten_2", 0x1CA, 12),
    ("BQF2", 0x1D3, 1, 3, "lut_4_atten_1", 0x1C9, 24),
    ("BQF2", 0x1D3, 0, 3, "lut_4_atten_0", 0x1C8, 36),
    ("BQF1", 0x1D2, 2, 3, "lut_3_atten_2", 0x1C6, 12),
    ("BQF1", 0x1D2, 1, 3, "lut_3_atten_1", 0x1C5, 24),
    ("BQF1", 0x1D2, 0, 3, "lut_3_atten_0", 0x1C4, 36),
    ("LNA", 0x1D1, 2, 3, "lut_1_atten_2", 0x1C2, 12),
    ("LNA", 0x1D1, 1, 3, "lut_1_atten_1", 0x1C1, 24),
    ("LNA", 0x1D1, 0, 3, "lut_1_atten_0", 0x1C0, 36),
    ("RF_ATT", 0x1D0, 1, 0, "lut_0_atten_1", 0x1BC, 40),
)


def sweep(radio, cmw, args, name, shift_db, low):
    """One level sweep. Returns a dict with k, slope, the points and the checks."""
    points = []
    level = args.start + shift_db
    while level <= args.stop + shift_db + 1e-9:
        cmw.set_level(round(level, 3))
        mean = c.measure(radio, f"{name}, CMW {level:+.0f} dBm", args)
        points.append({"level": round(level, 3), "mean": mean, "samples": list(c.measure.last_samples)})
        level += args.step
    used = [p for p in points if low < p["mean"] <= args.rssi_max]
    for p in points:
        p["used"] = p in used
    result = {"name": name, "points": points, "n": len(used), "k": None, "slope": None, "resid": None}
    if used:
        result["k"] = statistics.fmean(p["mean"] - 2 * p["level"] for p in used)
        result["resid"] = max(abs(p["mean"] - 2 * p["level"] - result["k"]) for p in used)
        result["first"], result["last"] = used[0]["level"], used[-1]["level"]
    if len(used) > 1:
        result["slope"] = c.slope([p["level"] for p in used], [p["mean"] for p in used])
    result["ok"] = (
        result["n"] >= args.min_points
        and result["slope"] is not None
        and args.slope_min <= result["slope"] <= args.slope_max
        and result["resid"] <= args.resid_max
    )
    if result["k"] is None:
        log.info("  %s: no point in the window", name)
    else:
        log.info(
            "  %s: k = %.2f LSB, %d points (%.0f to %.0f dBm), slope %s LSB per dB, largest distance %.2f LSB -> %s",
            name, result["k"], result["n"], result["first"], result["last"],
            f"{result['slope']:.3f}" if result["slope"] is not None else "-", result["resid"],
            "ok" if result["ok"] else "NOT OK",
        )
    return result


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.set_defaults(tolerance=8.0)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--path-loss", type=float, default=7.9, help="Loss (dB) between the CMW and the board antenna connector. Default: 7.9")
    parser.add_argument("--result-dir", type=Path, default=RESULT_DIR, help=f"Folder for the result files. Default: {RESULT_DIR}")
    parser.add_argument("--start", type=float, default=-92.0, help="First CMW level (dBm) of the sweep at maximum gain. Default: -92")
    parser.add_argument("--stop", type=float, default=-64.0, help="Last CMW level (dBm) of the sweep at maximum gain. Default: -64")
    parser.add_argument("--step", type=float, default=2.0, help="Level step in dB. Default: 2 (as the CSEM script)")
    parser.add_argument("--margin", type=float, default=20.0, help="Window: RSSI more than this (LSB) above the floor. Default: 20 (CSEM)")
    parser.add_argument("--rssi-max", type=float, default=64.0, help="Window: RSSI at most this. Default: 64 (CSEM uses 80)")
    parser.add_argument("--min-points", type=int, default=5, help="Points needed in the window of each sweep. Default: 5")
    parser.add_argument("--slope-min", type=float, default=1.8, help="Lowest accepted slope in LSB per dB. Default: 1.8")
    parser.add_argument("--slope-max", type=float, default=2.2, help="Highest accepted slope in LSB per dB. Default: 2.2")
    parser.add_argument("--resid-max", type=float, default=3.0, help="Largest accepted distance (LSB) of a window point from 2 * level + k. Default: 3")
    parser.add_argument("--ref-tol", type=float, default=2.0, help="Largest accepted change of k0 between start and end (LSB). Default: 2")
    args = parser.parse_args()
    c.check_common_args(args)
    top_level = args.stop + max(s[6] for s in SETTINGS) / 2
    if args.start > args.stop or args.step <= 0 or top_level > MAX_LEVEL_DBM:
        sys.exit(f"need --start <= --stop, --step > 0 and the highest level ({top_level:.0f} dBm) at most {MAX_LEVEL_DBM:.0f} dBm")
    freq_hz = (2402 + 2 * args.channel) * 1e6

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    _, file_handler = c.setup_logging("step5")
    log.info(
        "Step 5: channel %d (%.0f MHz), sweeps of %.0f to %.0f dBm (shifted per setting) in %.0f dB steps, path loss %.1f dB",
        args.channel, freq_hz / 1e6, args.start, args.stop, args.step, args.path_loss,
    )
    checks = {}
    sweeps = []
    rows = []
    cmw = None
    rx = None
    radio = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        log.info("CMW: %s", cmw.idn)
        cmw.save_settings()
        cmw.setup_cw(freq_hz, args.start)

        rx = c.open_rx(args, file_handler)
        radio = c.Radio(rx)
        c.require_success("board reset", rx.reset())
        c.check_init_state(radio)
        c.start_infinite_rx(rx, args.channel)

        log.info("Set the 10 LUT entries to 0:")
        for _, _, _, _, lut_name, lut_reg, _ in SETTINGS:
            radio.write(lut_name, lut_reg, 0x00)
        c.lock_gain(radio)
        if not radio.restart_rx():
            raise RuntimeError("RX did not restart after the gain lock")

        floor = c.measure(radio, "CMW off (floor)", args)
        low = floor + args.margin
        log.info("Floor %.1f LSB. Window: RSSI above %.1f and at most %.0f LSB", floor, low, args.rssi_max)
        cmw.output(True)

        log.info("Sweep at maximum gain (start):")
        ref_start = sweep(radio, cmw, args, "max gain (start)", 0.0, low)
        sweeps.append(ref_start)
        for stage, gain_reg, code, max_code, lut_name, _, nominal in SETTINGS:
            label = f"{stage} code {code}"
            log.info("Sweep %s (%s):", label, lut_name)
            radio.write(f"AGC_{stage}", gain_reg, code)
            result = sweep(radio, cmw, args, label, nominal / 2, low)
            radio.write(f"AGC_{stage}", gain_reg, max_code)
            sweeps.append(result)
            rows.append({"stage": stage, "code": code, "lut": lut_name, "nominal": nominal, "sweep": result})
        log.info("Sweep at maximum gain (end):")
        ref_end = sweep(radio, cmw, args, "max gain (end)", 0.0, low)
        sweeps.append(ref_end)
        cmw.output(False)

        if any(s["k"] is None for s in sweeps):
            raise RuntimeError("a sweep has no point in the window")
        k0 = (ref_start["k"] + ref_end["k"]) / 2
        log.info(
            "k0: start %.2f, end %.2f, change %+.2f LSB (limit %.1f), mean %.2f LSB at the CMW (%.2f at the board)",
            ref_start["k"], ref_end["k"], ref_end["k"] - ref_start["k"], args.ref_tol, k0, k0 + 2 * args.path_loss,
        )
        log.info("  %-13s %-14s %8s %7s %7s %9s %8s %5s %8s %8s", "setting", "LUT entry", "k", "points", "slope", "k0 - k", "LUT", "hex", "nominal", "LUT-nom")
        for r in rows:
            r["atten"] = k0 - r["sweep"]["k"]
            r["value"] = round(r["atten"])
            r["ok"] = 0 <= r["value"] <= c.LUT_MAX and abs(r["value"] - r["nominal"]) <= args.tolerance
            log.info(
                "  %-13s %-14s %8.2f %7d %7.3f %9.2f %8d  0x%02X %8d %+8d",
                f"{r['stage']} code {r['code']}", r["lut"], r["sweep"]["k"], r["sweep"]["n"], r["sweep"]["slope"],
                r["atten"], r["value"], r["value"], r["nominal"], r["value"] - r["nominal"],
            )
        checks["all 12 sweeps are straight in the window"] = all(s["ok"] for s in sweeps)
        checks["k0 did not drift"] = abs(ref_end["k"] - ref_start["k"]) <= args.ref_tol
        checks[f"all 10 LUT values are within {args.tolerance:.0f} LSB of nominal"] = all(r["ok"] for r in rows)

        args.result_dir.mkdir(parents=True, exist_ok=True)
        path = args.result_dir / f"step5_{stamp}_points.csv"
        with open(path, "w", encoding="utf-8") as out:
            out.write("sweep,cmw_dbm,board_dbm,rssi_mean_lsb,rssi_min_lsb,rssi_max_lsb,in_window,rssi_minus_2x_level,samples_hex\n")
            for s in sweeps:
                for p in s["points"]:
                    out.write(
                        f"{s['name']},{p['level']:.1f},{p['level'] - args.path_loss:.1f},{p['mean']:.2f},{min(p['samples'])},{max(p['samples'])},"
                        f"{'yes' if p['used'] else 'no'},{p['mean'] - 2 * p['level']:.2f},{' '.join(f'{v:02X}' for v in p['samples'])}\n"
                    )
        log.info("Result file: %s", path)
        path = args.result_dir / f"step5_{stamp}_lut.csv"
        with open(path, "w", encoding="utf-8") as out:
            out.write("stage,code,lut_entry,k_lsb,points,slope_lsb_per_db,largest_distance_lsb,k0_minus_k_lsb,lut_value,lut_hex,nominal,lut_minus_nominal\n")
            for r in rows:
                s = r["sweep"]
                out.write(
                    f"{r['stage']},{r['code']},{r['lut']},{s['k']:.3f},{s['n']},{s['slope']:.4f},{s['resid']:.2f},"
                    f"{r['atten']:.3f},{r['value']},0x{r['value']:02X},{r['nominal']},{r['value'] - r['nominal']}\n"
                )
            for s in (ref_start, ref_end):
                out.write(f"# {s['name']}: k0_lsb,{s['k']:.3f},points,{s['n']},slope,{s['slope']:.4f},largest_distance_lsb,{s['resid']:.2f}\n")
            out.write(f"# floor_lsb,{floor:.2f}\n# k0_mean_lsb,{k0:.3f}\n# channel,{args.channel}\n")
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
    log.info("Step 5 overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
