#! /usr/bin/env python3
"""
rssi_cal.py

RSSI gain-step calibration of the CSEM radio in Granite (HUDSON-1052), after the
CSEM script gf22_rssi_steps_cw_v2.py. See 01_plan.md in this folder.

    CMW270 RF1 COM --> cable --> board RF connector
    host PC --> LAN --> CMW (SCPI socket)      host PC --> UART --> board (HCI)

What a run does:

    1. board reset, infinite LE RX test on the channel
    2. the 10 attenuation LUT entries cleared, gain locked at maximum, RX restarted
       (COMMANDS 0x13, 0x12) so that the lock takes effect
    3. k0: CW level sweep at maximum gain, model rssi = 2 * P + k
    4. 10 sweeps, one gain setting each: LUT value = round(k0 - k)
    5. verification with the AGC free: level sweep with the LUT the board had,
       then with the calibrated LUT
    6. LUT and gain registers restored (unless --keep-lut), CMW off, board reset

Levels are CMW levels. The level at the board is the CMW level minus --path-loss.

Usage (from the repo root):
    python examples/csem_rssi_cal/cal/rssi_cal.py --board NAME [-c CHANNEL]
        [--path-loss dB] [--entries bqf2,bqf1,lna,rfatt] [--no-verify] [--keep-lut]
        [--note TEXT] [sweep options, see --help]

Output:
    examples/csem_rssi_cal/cal/results/<board>_ch<channel>_<date>_<time>.json
    logs/csem_rssi_cal_cal_<date>_<time>.log

Exit code: 0 = PASS or WARN, 1 = FAIL.
"""
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
# _common.py and _cmw.py are in the parent folder.
sys.path.insert(0, str(HERE.parent))

import _common as c  # noqa: E402  pylint: disable=wrong-import-position
from _cmw import DEFAULT_HOST, DEFAULT_PORT, Cmw  # noqa: E402  pylint: disable=wrong-import-position
from _common import log  # noqa: E402  pylint: disable=wrong-import-position

RESULT_DIR = HERE / "results"

# Gain registers (CSEM addresses), 04_from_CSEM_to_CEVA.md section 3.2.
REG_GAIN_LOCK = 0x1CC
REG_LNA2 = 0x1CF
REG_RF_ATT = 0x1D0
REG_LNA = 0x1D1
REG_BQF1 = 0x1D2
REG_BQF2 = 0x1D3
# Maximum gain: every stage at the code that has no LUT entry.
MAX_GAIN = ((REG_LNA2, 1), (REG_RF_ATT, 0), (REG_LNA, 3), (REG_BQF1, 3), (REG_BQF2, 3))
GAIN_NAMES = {
    REG_GAIN_LOCK: "AGC_GAIN_LOCK",
    REG_LNA2: "AGC_LNA2_GAIN",
    REG_RF_ATT: "AGC_RF_ATT",
    REG_LNA: "AGC_LNA_GAIN",
    REG_BQF1: "AGC_BQF1_GAIN",
    REG_BQF2: "AGC_BQF2_GAIN",
}

# The 10 LUT entries, in the order of the CSEM script.
# group, LUT name, LUT address, gain register, gain code, code at maximum gain, nominal value
ENTRIES = (
    ("bqf2", "lut_4_atten_2", 0x1CA, REG_BQF2, 2, 3, 12),
    ("bqf2", "lut_4_atten_1", 0x1C9, REG_BQF2, 1, 3, 24),
    ("bqf2", "lut_4_atten_0", 0x1C8, REG_BQF2, 0, 3, 36),
    ("bqf1", "lut_3_atten_2", 0x1C6, REG_BQF1, 2, 3, 12),
    ("bqf1", "lut_3_atten_1", 0x1C5, REG_BQF1, 1, 3, 24),
    ("bqf1", "lut_3_atten_0", 0x1C4, REG_BQF1, 0, 3, 36),
    ("lna", "lut_1_atten_2", 0x1C2, REG_LNA, 2, 3, 12),
    ("lna", "lut_1_atten_1", 0x1C1, REG_LNA, 1, 3, 24),
    ("lna", "lut_1_atten_0", 0x1C0, REG_LNA, 0, 3, 36),
    ("rfatt", "lut_0_atten_1", 0x1BC, REG_RF_ATT, 1, 0, 40),
)
GROUPS = ("bqf2", "bqf1", "lna", "rfatt")

LUT_MAX = 0x7F
MIN_POINTS = 3
SLOPE_MIN = 1.7
SLOPE_MAX = 2.3
# Sweeps after k0 start this far below the first kept level of the k0 sweep.
START_BACKOFF_DB = 6.0
# Uncalibrated conversion of the CEVA driver: dBm = rssi / 2 - 118 + 20.
CONVERSION_OFFSET_DBM = -98.0


def rssi_dbm(rssi):
    """RSSI register value to dBm, as rf_rssi_convert() with the +20 workaround."""
    return rssi / 2 + CONVERSION_OFFSET_DBM


def read_rssi(radio, count, args):
    """Wait for the level to settle, read the RSSI count times. Returns (mean, samples)."""
    time.sleep(args.settle)
    samples = radio.rssi(count, args.interval)
    return statistics.fmean(samples), samples


def write_gain(radio, reg, value):
    """Write one gain register with readback."""
    radio.write(GAIN_NAMES[reg], reg, value)


def rssi_sweep(radio, cmw, args, label, start_level):
    """One CW level sweep at the current gain setting (CSEM RSSI_SWEEP).

    Returns a dict with the floor, every point, and k, slope and status over the
    kept points. status: "ok", "warn" (slope out of range) or "fail" (too few points).
    """
    cmw.output(False)
    floor, floor_samples = read_rssi(radio, args.n_floor, args)
    low = floor + args.margin
    cmw.set_level(start_level)
    cmw.output(True)

    points = []
    level = start_level
    while level <= args.max_level + 1e-9:
        cmw.set_level(level)
        mean, samples = read_rssi(radio, args.samples, args)
        kept = low < mean <= args.rssi_max
        points.append({"level": level, "rssi": round(mean, 2), "kept": kept, "samples": samples})
        if mean > args.rssi_max:
            break
        level += args.step
    cmw.output(False)

    kept = [p for p in points if p["kept"]]
    result = {
        "label": label,
        "floor": round(floor, 2),
        "floor_samples": floor_samples,
        "window": [round(low, 2), args.rssi_max],
        "n_points": len(kept),
        "k": None,
        "slope": None,
        "status": "ok",
        "message": "",
        "points": points,
    }
    if len(kept) < MIN_POINTS:
        result["status"] = "fail"
        result["message"] = f"only {len(kept)} points in the window {low:.1f} to {args.rssi_max:.0f}"
        if points[-1]["rssi"] <= args.rssi_max:
            result["message"] += f", top of the window not reached at {points[-1]['level']:.0f} dBm"
    else:
        levels = [p["level"] for p in kept]
        means = [p["rssi"] for p in kept]
        result["k"] = round(statistics.fmean(m - 2 * lvl for lvl, m in zip(levels, means)), 3)
        result["slope"] = round(c.slope(levels, means), 3)
        result["first_kept_level"] = levels[0]
        result["last_kept_level"] = levels[-1]
        if not SLOPE_MIN <= result["slope"] <= SLOPE_MAX:
            result["status"] = "warn"
            result["message"] = f"slope {result['slope']:+.2f} LSB per dB is outside {SLOPE_MIN} to {SLOPE_MAX}"

    if result["k"] is None:
        log.info("  %-22s floor %5.1f  %s -> FAIL", label, floor, result["message"])
    else:
        log.info(
            "  %-22s floor %5.1f  %2d points %4.0f to %4.0f dBm  slope %+.2f  k = %7.2f  %s",
            label, floor, len(kept), kept[0]["level"], kept[-1]["level"], result["slope"], result["k"],
            result["message"],
        )
    return result


def calibrate(radio, cmw, args, groups):
    """Sections 4.2 of the plan. Returns (k0 sweep, list of entry results)."""
    log.info("Lock the gain at maximum:")
    write_gain(radio, REG_GAIN_LOCK, 1)
    for reg, value in MAX_GAIN:
        write_gain(radio, reg, value)
    # The gain lock takes effect only at the next RX start. Without this restart the
    # receiver keeps the gain the AGC had when the lock was written (seen on
    # 2026-12-02). Gain codes written after it are applied at once.
    if not radio.restart_rx():
        raise RuntimeError("RX did not restart after the gain lock")

    log.info("Sweeps (levels are CMW levels, RSSI window: floor + %.0f to %.0f):", args.margin, args.rssi_max)
    k0 = rssi_sweep(radio, cmw, args, "k0 (maximum gain)", args.start_level)
    if k0["k"] is None:
        raise RuntimeError(f"k0 sweep failed: {k0['message']}")
    start = max(args.start_level, k0["first_kept_level"] - START_BACKOFF_DB)

    entries = []
    for group, name, lut_reg, gain_reg, code, max_code, nominal in ENTRIES:
        if group not in groups:
            continue
        radio.write(GAIN_NAMES[gain_reg], gain_reg, code)
        sweep = rssi_sweep(radio, cmw, args, f"{name} ({group} code {code})", start)
        radio.write(GAIN_NAMES[gain_reg], gain_reg, max_code)

        entry = {
            "name": name, "group": group, "lut_reg": lut_reg, "gain_reg": gain_reg, "code": code,
            "nominal": nominal, "value": None, "delta": None, "status": sweep["status"],
            "message": sweep["message"], "sweep": sweep,
        }
        if sweep["k"] is not None:
            delta = k0["k"] - sweep["k"]
            value = round(delta)
            entry["delta"] = round(delta, 3)
            if not 0 <= value <= LUT_MAX:
                entry["status"] = "fail"
                entry["message"] = f"k0 - k = {delta:.1f} is outside 0 to {LUT_MAX}"
            else:
                entry["value"] = value
                if abs(value - nominal) > args.nominal_tol and entry["status"] == "ok":
                    entry["status"] = "warn"
                    entry["message"] = f"{value - nominal:+d} LSB from the nominal {nominal}"
        entries.append(entry)
    return k0, entries


def agc_sweep(radio, cmw, args, label):
    """Level sweep with the AGC free. Returns the points and the error statistics."""
    cmw.output(False)
    floor, _ = read_rssi(radio, args.n_floor, args)
    cmw.set_level(args.verify_start)
    cmw.output(True)
    points = []
    level = args.verify_start
    while level <= args.max_level + 1e-9:
        cmw.set_level(level)
        mean, samples = read_rssi(radio, args.samples, args)
        error = rssi_dbm(mean) - (level - args.path_loss)
        points.append({"level": level, "rssi": round(mean, 2), "error_db": round(error, 2),
                       "used": mean > floor + args.margin, "samples": samples})
        level += args.verify_step
    cmw.output(False)

    errors = [p["error_db"] for p in points if p["used"]]
    result = {"label": label, "floor": round(floor, 2), "n_points": len(errors), "points": points,
              "mean_error_db": None, "spread_db": None, "min_error_db": None, "max_error_db": None}
    if errors:
        result.update(
            mean_error_db=round(statistics.fmean(errors), 2),
            spread_db=round(max(errors) - min(errors), 2),
            min_error_db=min(errors),
            max_error_db=max(errors),
        )
        log.info(
            "  %-16s %2d points  error mean %+5.2f dB, min %+5.2f, max %+5.2f, spread %.2f dB",
            label, len(errors), result["mean_error_db"], result["min_error_db"], result["max_error_db"],
            result["spread_db"],
        )
    else:
        log.info("  %-16s no point above the floor", label)
    return result


def write_lut(radio, values):
    """Write LUT entries. values: {LUT address: value}."""
    for _, name, lut_reg, *_ in ENTRIES:
        if lut_reg in values:
            radio.write(name, lut_reg, values[lut_reg])


def verify(radio, cmw, args, original_lut, calibrated_lut):
    """Section 4.3 of the plan: AGC free, original LUT against calibrated LUT."""
    log.info("Verification with the AGC free (error = RSSI in dBm - level at the board):")
    for reg in (REG_GAIN_LOCK, REG_LNA2, REG_RF_ATT, REG_LNA, REG_BQF1, REG_BQF2):
        write_gain(radio, reg, radio.saved[reg])
    radio.restart_rx()
    write_lut(radio, original_lut)
    before = agc_sweep(radio, cmw, args, "original LUT")
    write_lut(radio, {**original_lut, **calibrated_lut})
    after = agc_sweep(radio, cmw, args, "calibrated LUT")
    return {"original_lut": before, "calibrated_lut": after}


def report(k0, entries, verification, args):
    """Log the result table. Returns the overall status."""
    log.info("Result, board %s, channel %d:", args.board, args.channel)
    log.info("  k0 = %.2f at the CMW, %.2f at the board (path loss %.1f dB)", k0["k"], k0["k"] + 2 * args.path_loss, args.path_loss)
    log.info("  %-14s %-12s %7s %8s %8s %6s %7s  %s", "LUT entry", "setting", "nominal", "k0 - k", "value", "dB", "slope", "status")
    for e in entries:
        value = "-" if e["value"] is None else f"{e['value']}"
        in_db = "-" if e["value"] is None else f"{e['value'] / 2:.1f}"
        delta = "-" if e["delta"] is None else f"{e['delta']:.2f}"
        slope = "-" if e["sweep"]["slope"] is None else f"{e['sweep']['slope']:+.2f}"
        log.info(
            "  %-14s %-12s %7d %8s %8s %6s %7s  %s %s",
            e["name"], f"{e['group']} code {e['code']}", e["nominal"], delta, value, in_db, slope,
            e["status"].upper(), e["message"],
        )
    if verification:
        before, after = verification["original_lut"], verification["calibrated_lut"]
        if before["spread_db"] is not None and after["spread_db"] is not None:
            log.info(
                "  Verification: error spread %.2f dB with the original LUT, %.2f dB with the calibrated LUT; mean error %+.2f dB, %+.2f dB",
                before["spread_db"], after["spread_db"], before["mean_error_db"], after["mean_error_db"],
            )
    statuses = [e["status"] for e in entries] + [k0["status"]]
    if "fail" in statuses:
        return "FAIL"
    return "WARN" if "warn" in statuses else "PASS"


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.set_defaults(interval=0.02, settle=0.1)
    parser.add_argument("--board", required=True, help="Board name, used in the result file name")
    parser.add_argument("--note", default="", help="Free text stored in the result file (temperature, supply, cable set)")
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--path-loss", type=float, default=0.0, help="Loss (dB) between the CMW connector and the board. Default: 0")
    parser.add_argument("--cw-offset-khz", type=float, default=0.0, help="CW offset from the channel centre in kHz. Default: 0")
    parser.add_argument("--entries", default=",".join(GROUPS), help=f"Groups to calibrate. Default: {','.join(GROUPS)}")
    parser.add_argument("--start-level", type=float, default=-100.0, help="First CMW level (dBm) of the k0 sweep. Default: -100")
    parser.add_argument("--max-level", type=float, default=-20.0, help="Highest CMW level (dBm) the script may set. Default: -20")
    parser.add_argument("--step", type=float, default=2.0, help="Level step (dB) of the calibration sweeps. Default: 2")
    parser.add_argument("--n-floor", type=int, default=10, help="RSSI reads for the floor (CMW off). Default: 10")
    parser.add_argument("--margin", type=float, default=20.0, help="A point is kept if its RSSI is this far (LSB) above the floor. Default: 20")
    parser.add_argument("--rssi-max", type=float, default=64.0, help="A point is kept if its RSSI is at most this. The sweep stops above it. Default: 64 (CSEM: 80)")
    parser.add_argument("--nominal-tol", type=int, default=8, help="Warn if a value is more than this (LSB) from the nominal value. Default: 8")
    parser.add_argument("--verify", action=c.argparse.BooleanOptionalAction, default=True, help="Run the verification sweeps. Default: on")
    parser.add_argument("--verify-start", type=float, default=-90.0, help="First CMW level (dBm) of the verification sweeps. Default: -90")
    parser.add_argument("--verify-step", type=float, default=2.0, help="Level step (dB) of the verification sweeps. Default: 2")
    parser.add_argument("--keep-lut", action="store_true", help="Leave the calibrated LUT in the radio registers at the end (lost at the next radio init)")
    args = parser.parse_args()
    c.check_common_args(args)
    groups = [item.strip() for item in args.entries.split(",") if item.strip()]
    if not groups or any(g not in GROUPS for g in groups):
        sys.exit(f"--entries must be a list of {', '.join(GROUPS)}, got: {args.entries}")
    if args.start_level > args.max_level or args.verify_start > args.max_level:
        sys.exit("--start-level and --verify-start must not be above --max-level")
    if args.step <= 0 or args.verify_step <= 0:
        sys.exit("--step and --verify-step must be positive")
    freq_hz = (2402 + 2 * args.channel) * 1e6 + args.cw_offset_khz * 1e3

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path, file_handler = c.setup_logging("cal")
    log.info("board %s, channel %d, CW %.3f MHz, path loss %.1f dB, groups %s", args.board, args.channel, freq_hz / 1e6, args.path_loss, groups)

    run = {
        "board": args.board, "channel": args.channel, "frequency_hz": freq_hz, "date": stamp,
        "note": args.note, "path_loss_db": args.path_loss, "log": str(log_path),
        "parameters": {k: v for k, v in vars(args).items() if k not in ("board", "note")},
        "status": "FAIL", "error": "",
    }
    cmw = None
    rx = None
    radio = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        run["cmw"] = cmw.idn
        log.info("CMW: %s, generator path: %s", cmw.idn, cmw.routing())
        cmw.save_settings()
        cmw.setup_cw(freq_hz, args.start_level)

        rx = c.open_rx(args, file_handler)
        radio = c.Radio(rx)
        c.require_success("board reset", rx.reset())
        c.start_infinite_rx(rx, args.channel)

        original_lut = {lut_reg: radio.read(lut_reg) for _, _, lut_reg, *_ in ENTRIES}
        run["original_lut"] = {name: original_lut[lut_reg] for _, name, lut_reg, *_ in ENTRIES}
        log.info("LUT before the run: %s", run["original_lut"])
        log.info("Clear the 10 LUT entries:")
        write_lut(radio, {lut_reg: 0 for lut_reg in original_lut})

        k0, entries = calibrate(radio, cmw, args, groups)
        run["k0"] = {**k0, "k_board": round(k0["k"] + 2 * args.path_loss, 3)}
        run["entries"] = entries
        calibrated = {e["lut_reg"]: e["value"] for e in entries if e["value"] is not None}
        run["lut"] = {e["name"]: e["value"] for e in entries}

        verification = None
        if args.verify:
            verification = verify(radio, cmw, args, original_lut, calibrated)
            run["verification"] = verification
        run["status"] = report(k0, entries, verification, args)

        if args.keep_lut:
            log.info("--keep-lut: the calibrated LUT stays in the radio registers")
            write_lut(radio, {**original_lut, **calibrated})
            for lut_reg in original_lut:
                radio.saved.pop(lut_reg, None)
    except Exception as err:  # pylint: disable=broad-except
        run["error"] = f"{type(err).__name__}: {err}"
        log.error("%s", run["error"])
    finally:
        if cmw is not None:
            cmw.close()
        if radio is not None:
            radio.restore()
        if rx is not None:
            c.stop_all(None, rx)
            rx.port.close()

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    result_path = RESULT_DIR / f"{args.board}_ch{args.channel}_{stamp}.json"
    result_path.write_text(json.dumps(run, indent=1) + "\n")
    log.info("Result file: %s", result_path)
    log.info("Overall: %s", run["status"])
    sys.exit(1 if run["status"] == "FAIL" else 0)


if __name__ == "__main__":
    main()
