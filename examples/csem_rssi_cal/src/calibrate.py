#!/usr/bin/env python
"""
calibrate.py

Measure the 10 RSSI calibration factors (attenuation LUT values) of one board with
the R&S CMW270 as a CW source.

Method (CSEM), per channel:
    1. gain locked at maximum, the 10 LUT entries cleared, RX restarted
    2. level sweep at maximum gain:        rssi_reg = 2 * level + k0
    3. for each of the 10 gain codes, one stage set to that code, the others at
       maximum, a level sweep shifted up by the nominal attenuation:
                                           rssi_reg = 2 * level + k
       the factor of that code is k0 - k (LSB, 0.5 dB per LSB)
    4. level sweep at maximum gain again; k0 is the mean of the two
Only readings in the window are used: rssi_reg above floor + margin and above
rssi-min, and at most rssi-max.

The factors of the board are the mean over the channels, rounded.

The board registers are put back at the end. Nothing is stored on the board.

Output, in --out-dir (default: data/ next to this file):
    <sn>/cal_<sn>_<time>.json   all numbers of the run, with every reading
    <sn>/cal_<sn>_<time>.log    log with the HCI traffic
    boards.csv                  one row per channel plus one row "all" per run:
                                serial number, k0, the 10 measured factors, the 10
                                LUT values, PASS or FAIL

Example:
    python calibrate.py --sn "HUD_R1_REVC_#027" --path-loss 7.9

Exit code 0 if every check passes, 1 otherwise.
"""
import argparse
import json
import statistics
import sys

import board as b
from board import ENTRIES, log
from cmw import DEFAULT_HOST, DEFAULT_PORT, Cmw

CSV_NAME = "boards.csv"
CSV_HEADER = (
    ["time", "sn", "bd_addr", "channel", "freq_mhz", "path_loss_db", "floor_lsb", "k0_lsb", "k0_change_lsb", "abs_offset_db"]
    + [f"att_{name}" for name in b.ENTRY_NAMES]
    + [f"{name}" for name in b.ENTRY_NAMES]
    + ["result", "file"]
)


def sweep(dut, cmw, args, name, shift_db, low):
    """One level sweep. Returns a dict with k, slope, the points and ok."""
    points = []
    level = args.start + shift_db
    while level <= args.stop + shift_db + 1e-9:
        cmw.set_level(round(level, 3))
        mean = dut.rssi(f"{name}, CMW {level:+.0f} dBm")
        points.append({"level": round(level, 3), "mean": round(mean, 2), "samples": list(dut.last_samples)})
        level += args.step
    # Above saturation the reading can fall back into the window (seen on board #027,
    # channel 19: about 50 LSB above -46 dBm). So nothing is used from the first
    # reading above the window on.
    first_high = next((i for i, p in enumerate(points) if p["mean"] > args.rssi_max), len(points))
    used = [p for p in points[:first_high] if low < p["mean"]]
    for p in points:
        p["used"] = p in used
    res = {"name": name, "points": points, "n": len(used), "k": None, "slope": None, "resid": None}
    if used:
        res["k"] = statistics.fmean(p["mean"] - 2 * p["level"] for p in used)
        res["resid"] = max(abs(p["mean"] - 2 * p["level"] - res["k"]) for p in used)
    if len(used) > 1:
        res["slope"] = b.slope([p["level"] for p in used], [p["mean"] for p in used])
    res["ok"] = (
        res["n"] >= args.min_points
        and res["slope"] is not None
        and args.slope_min <= res["slope"] <= args.slope_max
        and res["resid"] <= args.resid_max
    )
    if res["k"] is None:
        log.info("  %s: no point in the window", name)
    else:
        log.info(
            "  %s: k = %.2f LSB, %d points, slope %s LSB per dB, largest distance %.2f LSB -> %s",
            name, res["k"], res["n"], f"{res['slope']:.3f}" if res["slope"] is not None else "-", res["resid"], "ok" if res["ok"] else "NOT OK",
        )
    return res


def calibrate_channel(dut, cmw, args, channel):
    """All sweeps on one channel. Returns the result dict of the channel."""
    freq = b.channel_mhz(channel)
    log.info("Channel %d (%d MHz)", channel, freq)
    cmw.setup_cw(freq * 1e6, args.start)
    dut.reset()
    dut.check_start_state()
    dut.start_rx_test(channel)
    try:
        log.info("Set the 10 LUT entries to 0:")
        dut.write_lut([0] * len(ENTRIES))
        dut.lock_gain_max()

        floor = dut.rssi("CMW off (floor)")
        low = max(floor + args.margin, args.rssi_min)
        log.info("Floor %.1f LSB. Window: rssi_reg above %.1f and at most %.0f LSB", floor, low, args.rssi_max)
        cmw.output(True)
        log.info("Sweep at maximum gain (start):")
        ref_start = sweep(dut, cmw, args, "max gain (start)", 0.0, low)
        sweeps = []
        for entry in ENTRIES:
            log.info("Sweep %s (%s):", entry.label, entry.name)
            dut.write(f"AGC_{entry.stage}", entry.gain_reg, entry.code)
            sweeps.append(sweep(dut, cmw, args, entry.label, entry.nominal / 2, low))
            dut.write(f"AGC_{entry.stage}", entry.gain_reg, entry.max_code)
        log.info("Sweep at maximum gain (end):")
        ref_end = sweep(dut, cmw, args, "max gain (end)", 0.0, low)
        cmw.output(False)
    finally:
        cmw.output(False)
        dut.restore()
        dut.stop_rx_test()

    res = {"channel": channel, "freq_mhz": freq, "floor": round(floor, 2), "sweeps": [ref_start] + sweeps + [ref_end], "checks": {}}
    if any(s["k"] is None for s in res["sweeps"]):
        res["checks"]["every sweep has points in the window"] = False
        return res
    k0 = (ref_start["k"] + ref_end["k"]) / 2
    res["k0"] = k0
    res["k0_change"] = ref_end["k"] - ref_start["k"]
    res["abs_offset_db"] = b.abs_offset_db(k0, args.path_loss)
    res["atten"] = [k0 - s["k"] for s in sweeps]
    res["lut"] = [b.to_lut(a) for a in res["atten"]]
    log.info(
        "Channel %d: k0 start %.2f, end %.2f, change %+.2f LSB (limit %.1f), mean %.2f LSB; the driver reads %.1f dB above the level at the board",
        channel, ref_start["k"], ref_end["k"], res["k0_change"], args.ref_tol, k0, res["abs_offset_db"],
    )
    log.info("  %-14s %-14s %9s %6s %8s %8s", "setting", "LUT entry", "k0 - k", "LUT", "nominal", "LUT-nom")
    for entry, atten, value in zip(ENTRIES, res["atten"], res["lut"]):
        log.info("  %-14s %-14s %9.2f %6d %8d %+8d", entry.label, entry.name, atten, value, entry.nominal, value - entry.nominal)
    res["checks"]["every sweep is straight in the window"] = all(s["ok"] for s in res["sweeps"])
    res["checks"]["k0 did not drift"] = abs(res["k0_change"]) <= args.ref_tol
    res["checks"][f"every LUT value is within {args.tolerance:.0f} LSB of nominal"] = all(
        0 <= v <= b.LUT_MAX and abs(v - e.nominal) <= args.tolerance for e, v in zip(ENTRIES, res["lut"])
    )
    return res


def csv_row(args, stamp, bd_addr, channel, freq, floor, k0, change, atten, lut, passed, file_name):
    """One row of boards.csv."""
    fmt = lambda v, digits: "" if v is None else f"{v:.{digits}f}"  # noqa: E731
    return (
        [stamp, args.sn, bd_addr, channel, freq, f"{args.path_loss:.2f}", fmt(floor, 2), fmt(k0, 3), fmt(change, 3),
         "" if k0 is None else f"{b.abs_offset_db(k0, args.path_loss):.2f}"]
        + ([f"{a:.3f}" for a in atten] if atten else [""] * len(ENTRIES))
        + ([str(v) for v in lut] if lut else [""] * len(ENTRIES))
        + ["PASS" if passed else "FAIL", file_name]
    )


def main():
    """MAIN"""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    b.add_common_options(parser)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--start", type=float, default=-92.0, help="First CMW level (dBm) of the sweep at maximum gain. Default: -92")
    parser.add_argument("--stop", type=float, default=-64.0, help="Last CMW level (dBm) of the sweep at maximum gain. Default: -64")
    parser.add_argument("--step", type=float, default=2.0, help="Level step in dB. Default: 2")
    parser.add_argument("--margin", type=float, default=20.0, help="Window: rssi_reg more than this (LSB) above the floor. Default: 20")
    parser.add_argument("--rssi-min", type=float, default=30.0, help="Window: rssi_reg above this, whatever the floor reading is. Default: 30 (the floor reading itself moves between about 1 and 11 LSB)")
    parser.add_argument("--rssi-max", type=float, default=64.0, help="Window: rssi_reg at most this. Default: 64 (the receiver saturates at about 75)")
    limits = parser.add_argument_group("pass limits")
    limits.add_argument("--min-points", type=int, default=5, help="Points needed in the window of each sweep. Default: 5")
    limits.add_argument("--slope-min", type=float, default=1.8, help="Lowest accepted slope in LSB per dB. Default: 1.8")
    limits.add_argument("--slope-max", type=float, default=2.2, help="Highest accepted slope in LSB per dB. Default: 2.2")
    limits.add_argument("--resid-max", type=float, default=3.0, help="Largest accepted distance (LSB) of a window point from 2 * level + k. Default: 3")
    limits.add_argument("--ref-tol", type=float, default=2.0, help="Largest accepted change of k0 between the start and the end of a channel (LSB). Default: 2")
    limits.add_argument("--tolerance", type=float, default=8.0, help="Largest accepted distance of a LUT value from its nominal value (LSB). Default: 8")
    limits.add_argument("--chan-spread-max", type=float, default=2.0, help="Largest accepted difference of one factor between the channels (LSB). Default: 2")
    args = parser.parse_args()
    b.check_common_options(args)
    top_level = args.stop + max(e.nominal for e in ENTRIES) / 2
    if args.start > args.stop or args.step <= 0 or top_level > args.max_level:
        sys.exit(f"need --start <= --stop, --step > 0 and the highest level ({top_level:.0f} dBm) at most --max-level ({args.max_level:.0f} dBm)")

    stamp = b.stamp_now()
    sn_dir = args.out_dir / b.safe_name(args.sn)
    base = f"cal_{b.safe_name(args.sn)}_{stamp}"
    handler = b.setup_logging(sn_dir / f"{base}.log")
    log.info("Calibration of board %s, channels %s, path loss %.1f dB", args.sn, args.channels, args.path_loss)

    results = []
    bd_addr = ""
    cmw = None
    dut = None
    error = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        log.info("CMW: %s", cmw.idn)
        cmw.save_settings()
        dut = b.Board(args, handler)
        dut.reset()
        bd_addr = dut.bd_addr()
        log.info("BD address: %s", bd_addr or "not read")
        for channel in args.channels:
            results.append(calibrate_channel(dut, cmw, args, channel))
    except Exception as err:  # pylint: disable=broad-except
        error = f"{type(err).__name__}: {err}"
        log.error("%s", error)
    finally:
        if cmw is not None:
            cmw.close()
        if dut is not None:
            dut.restore()
            dut.close()

    # Board result: mean over the channels.
    complete = error is None and len(results) == len(args.channels) and all("atten" in r for r in results)
    summary = {"checks": {}}
    if complete:
        atten = [statistics.fmean(r["atten"][i] for r in results) for i in range(len(ENTRIES))]
        spread = [max(r["atten"][i] for r in results) - min(r["atten"][i] for r in results) for i in range(len(ENTRIES))]
        summary.update({"atten": atten, "lut": [b.to_lut(a) for a in atten], "chan_spread": spread, "k0": statistics.fmean(r["k0"] for r in results)})
        log.info("Board %s, mean of channels %s:", args.sn, args.channels)
        log.info("  %-14s %-14s %9s %8s %6s %8s", "setting", "LUT entry", "k0 - k", "spread", "LUT", "nominal")
        for entry, a, s, v in zip(ENTRIES, atten, spread, summary["lut"]):
            log.info("  %-14s %-14s %9.2f %8.2f %6d %8d", entry.label, entry.name, a, s, v, entry.nominal)
        for r in results:
            log.info("  channel %2d: k0 = %.2f LSB, the driver reads %.1f dB above the level at the board", r["channel"], r["k0"], r["abs_offset_db"])
        summary["checks"][f"no factor differs by more than {args.chan_spread_max:.1f} LSB between the channels"] = max(spread) <= args.chan_spread_max
    passed = complete and all(all(r["checks"].values()) for r in results) and all(summary["checks"].values())

    for r in results:
        for name, ok in r["checks"].items():
            log.info("Result channel %d, %s: %s", r["channel"], name, "PASS" if ok else "FAIL")
    for name, ok in summary["checks"].items():
        log.info("Result %s: %s", name, "PASS" if ok else "FAIL")
    if not complete:
        log.info("The calibration did not complete")
    log.info("Calibration of %s: %s", args.sn, "PASS" if passed else "FAIL")

    json_path = sn_dir / f"{base}.json"
    with open(json_path, "w", encoding="utf-8") as out:
        json.dump({
            "sn": args.sn, "bd_addr": bd_addr, "time": stamp, "path_loss_db": args.path_loss, "channels": args.channels,
            "entries": list(b.ENTRY_NAMES), "passed": passed, "error": error, "summary": summary, "per_channel": results,
            "options": {k: (str(v) if not isinstance(v, (int, float, list, str, bool, type(None))) else v) for k, v in vars(args).items()},
        }, out, indent=1)
    log.info("Result file: %s", json_path)
    rel = f"{sn_dir.name}/{base}.json"
    csv_path = args.out_dir / CSV_NAME
    for r in results:
        ok = bool(r["checks"]) and all(r["checks"].values())
        b.append_csv(csv_path, CSV_HEADER, csv_row(args, stamp, bd_addr, r["channel"], r["freq_mhz"], r["floor"], r.get("k0"), r.get("k0_change"), r.get("atten"), r.get("lut"), ok, rel))
    b.append_csv(csv_path, CSV_HEADER, csv_row(args, stamp, bd_addr, "all", "", None, summary.get("k0"), None, summary.get("atten"), summary.get("lut"), passed, rel))
    log.info("Board table: %s", csv_path)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
