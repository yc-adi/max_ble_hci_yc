#!/usr/bin/env python
"""
verify.py

Verify a LUT on one board, with the AGC free, as the product uses the receiver.

Per channel:
    1. level sweep with the LUT as found in the radio (the firmware default)
    2. the LUT under test is written to the radio, same level sweep
RX is restarted at every level, so the AGC picks the gain for that level, as it does
at the start of a packet. (Without it the AGC only lowers the gain during the RX
test, and weak levels read low after a strong one.)

    error = rssi_reg - 2 * level        (LSB, 0.5 dB per LSB)
An ideal receiver gives the same error at every level. The script reports, around
the mean of the error: the RMS, the largest distance, and the slope of rssi_reg
against the level. A wrong LUT value shows as a step where the AGC changes the gain.
The mean itself is the absolute offset, which the LUT does not correct; it is
reported per channel.

If the LUT as found is already the LUT under test, only one sweep is made.

Not covered: the RF attenuator (switch) entry is used by the AGC only at levels
above the default --stop of -20 dBm.

The board registers are put back at the end. Nothing is stored on the board.

Output, in --out-dir (default: data/ next to this file):
    <sn>/verify_<sn>_<time>_ch<channel>.csv   every reading
    <sn>/verify_<sn>_<time>.log               log with the HCI traffic
    verify.csv                                one row per channel and run

Examples:
    python verify.py --sn "HUD_R1_REVC_#027" --path-loss 7.9
    python verify.py --sn "HUD_R1_REVC_#027" --path-loss 7.9 --lut 35,38,26,13,35,23,11,35,23,12

Exit code 0 if every check passes, 1 otherwise.
"""
import argparse
import json
import math
import statistics
import sys
from pathlib import Path

import board as b
from board import ENTRIES, log
from cmw import DEFAULT_HOST, DEFAULT_PORT, Cmw

CSV_NAME = "verify.csv"
CSV_HEADER = (
    ["time", "sn", "bd_addr", "channel", "freq_mhz", "path_loss_db", "lut_source", "floor_lsb", "levels_used",
     "offset_lsb", "abs_offset_db", "rms_found_lsb", "rms_lsb", "largest_distance_lsb", "at_dbm", "slope_lsb_per_db"]
    + list(b.ENTRY_NAMES)
    + ["result", "file"]
)


def sweep(dut, cmw, levels, name):
    """rssi_reg mean at every level, RX restarted before each reading."""
    log.info("Sweep %s:", name)
    out = []
    for level in levels:
        cmw.set_level(level)
        dut.restart_rx()
        mean = dut.rssi(f"{name}, CMW {level:+.0f} dBm")
        out.append((mean, list(dut.last_samples)))
    return out


def stats(levels, readings, used):
    """Mean and spread of error = rssi_reg - 2 * level over the used levels."""
    err = [readings[i][0] - 2 * levels[i] for i in used]
    offset = statistics.fmean(err)
    dev = [e - offset for e in err]
    worst = max(range(len(dev)), key=lambda i: abs(dev[i]))
    return {
        "offset": offset,
        "rms": math.sqrt(statistics.fmean(d * d for d in dev)),
        "worst": dev[worst],
        "worst_level": levels[used[worst]],
        "slope": b.slope([levels[i] for i in used], [readings[i][0] for i in used]),
    }


def verify_channel(dut, cmw, args, channel, lut, levels, path):
    """Both sweeps on one channel. Returns the result dict of the channel."""
    freq = b.channel_mhz(channel)
    log.info("Channel %d (%d MHz)", channel, freq)
    cmw.setup_cw(freq * 1e6, levels[0])
    dut.reset()
    found = dut.check_start_state()
    dut.start_rx_test(channel)
    try:
        dut.restart_rx()
        floor = dut.rssi("CMW off (floor)")
        cmw.output(True)
        sweep_found = None
        if found != lut:
            sweep_found = sweep(dut, cmw, levels, "LUT as found")
            log.info("Write the LUT under test:")
            dut.write_lut(lut)
        else:
            log.info("The LUT as found is the LUT under test: one sweep")
        sweep_new = sweep(dut, cmw, levels, "LUT under test")
        cmw.output(False)
    finally:
        cmw.output(False)
        dut.restore()
        dut.stop_rx_test()

    used = [i for i in range(len(levels)) if sweep_new[i][0] > floor + args.margin]
    res = {"channel": channel, "freq_mhz": freq, "floor": floor, "found": found, "n": len(used), "checks": {}, "file": path.name}
    if len(used) < 5:
        res["checks"]["at least 5 levels above the floor"] = False
        return res
    new = stats(levels, sweep_new, used)
    old = stats(levels, sweep_found, used) if sweep_found is not None else None
    res.update({"new": new, "old": old, "abs_offset_db": b.abs_offset_db(new["offset"], args.path_loss)})
    log.info("Channel %d: floor %.1f LSB, levels used %.0f to %.0f dBm (%d levels)", channel, floor, levels[used[0]], levels[used[-1]], len(used))
    log.info("  %-16s %9s %8s %18s %8s", "LUT", "mean", "RMS", "largest distance", "slope")
    for label, r in (("as found", old), ("under test", new)):
        if r is not None:
            log.info("  %-16s %9.2f %8.2f %+8.2f at %+4.0f %8.3f", label, r["offset"], r["rms"], r["worst"], r["worst_level"], r["slope"])
    log.info("  mean = mean of (rssi_reg - 2 * level); RMS and largest distance are around the mean, in LSB")
    log.info("  Absolute offset: the driver's dBm reads %.1f dB above the level at the board (not corrected by the LUT)", res["abs_offset_db"])

    res["checks"][f"RMS of the error at most {args.rms_max:.2f} LSB"] = new["rms"] <= args.rms_max
    res["checks"][f"no level further than {args.err_max:.1f} LSB from the mean"] = abs(new["worst"]) <= args.err_max
    res["checks"][f"slope {args.slope_min:.2f} to {args.slope_max:.2f} LSB per dB"] = args.slope_min <= new["slope"] <= args.slope_max
    if old is not None:
        res["checks"][f"RMS not more than {args.worse_tol:.2f} LSB above the LUT as found"] = new["rms"] <= old["rms"] + args.worse_tol

    with open(path, "w", encoding="utf-8") as out:
        out.write("cmw_dbm,board_dbm,used,rssi_reg_found,rssi_reg_test,err_found_lsb,err_test_lsb,samples_found_hex,samples_test_hex\n")
        for i, level in enumerate(levels):
            f = sweep_found[i] if sweep_found is not None else None
            t = sweep_new[i]
            out.write(
                f"{level:.1f},{level - args.path_loss:.1f},{'yes' if i in used else 'no'},"
                + (f"{f[0]:.2f}" if f else "") + f",{t[0]:.2f},"
                + (f"{f[0] - 2 * level:.2f}" if f else "") + f",{t[0] - 2 * level:.2f},"
                + (" ".join(f"{v:02X}" for v in f[1]) if f else "") + "," + " ".join(f"{v:02X}" for v in t[1]) + "\n"
            )
        out.write(f"# sn,{args.sn}\n# channel,{channel}\n# floor_lsb,{floor:.2f}\n")
        out.write(f"# lut_found,{' '.join(str(v) for v in found)}\n# lut_test,{' '.join(str(v) for v in lut)}\n")
    log.info("Result file: %s", path)
    return res


def main():
    """MAIN"""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    b.add_common_options(parser)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--lut-file", type=Path, default=None, help="LUT under test, a default_lut.json of make_lut.py. Default: default_lut.json in --out-dir")
    parser.add_argument("--lut", type=b.int_list, default=None, help="LUT under test as 10 values, in the order " + ", ".join(b.ENTRY_NAMES) + ". Overrides --lut-file")
    parser.add_argument("--start", type=float, default=-90.0, help="First CMW level in dBm. Default: -90")
    parser.add_argument("--stop", type=float, default=-20.0, help="Last CMW level in dBm. Default: -20")
    parser.add_argument("--step", type=float, default=1.0, help="Level step in dB. Default: 1")
    parser.add_argument("--margin", type=float, default=20.0, help="A level is used when rssi_reg is more than this (LSB) above the floor. Default: 20")
    limits = parser.add_argument_group("pass limits")
    limits.add_argument("--rms-max", type=float, default=1.0, help="Largest accepted RMS of the error in LSB. Default: 1.0")
    limits.add_argument("--err-max", type=float, default=3.0, help="Largest accepted distance of one level from the mean error in LSB. Default: 3.0")
    limits.add_argument("--slope-min", type=float, default=1.9, help="Lowest accepted slope in LSB per dB. Default: 1.9")
    limits.add_argument("--slope-max", type=float, default=2.1, help="Highest accepted slope in LSB per dB. Default: 2.1")
    limits.add_argument("--worse-tol", type=float, default=0.1, help="The RMS may be this much (LSB) above the RMS with the LUT as found. Default: 0.1")
    args = parser.parse_args()
    b.check_common_options(args)
    if args.start > args.stop or args.step <= 0 or args.stop > args.max_level:
        sys.exit(f"need --start <= --stop, --step > 0 and --stop at most --max-level ({args.max_level:.0f} dBm)")
    if args.lut is not None:
        lut, source = args.lut, "command line"
    else:
        lut_file = args.lut_file or args.out_dir / "default_lut.json"
        if not lut_file.exists():
            sys.exit(f"{lut_file} not found. Run make_lut.py first, or give --lut or --lut-file.")
        with open(lut_file, encoding="utf-8") as src:
            data = json.load(src)["lut"]
        lut, source = [data[name] for name in b.ENTRY_NAMES], lut_file.name
    if len(lut) != len(ENTRIES) or any(not 0 <= v <= b.LUT_MAX for v in lut):
        sys.exit(f"the LUT needs {len(ENTRIES)} values of 0 to {b.LUT_MAX}")
    levels = []
    level = args.start
    while level <= args.stop + 1e-9:
        levels.append(round(level, 3))
        level += args.step

    stamp = b.stamp_now()
    sn_dir = args.out_dir / b.safe_name(args.sn)
    base = f"verify_{b.safe_name(args.sn)}_{stamp}"
    handler = b.setup_logging(sn_dir / f"{base}.log")
    log.info("Verification of board %s, channels %s, %.0f to %.0f dBm, path loss %.1f dB", args.sn, args.channels, args.start, args.stop, args.path_loss)
    log.info("LUT under test (%s): %s", source, " ".join(str(v) for v in lut))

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
            results.append(verify_channel(dut, cmw, args, channel, lut, levels, sn_dir / f"{base}_ch{channel}.csv"))
    except Exception as err:  # pylint: disable=broad-except
        error = f"{type(err).__name__}: {err}"
        log.error("%s", error)
    finally:
        if cmw is not None:
            cmw.close()
        if dut is not None:
            dut.restore()
            dut.close()

    complete = error is None and len(results) == len(args.channels) and all("new" in r for r in results)
    passed = complete and all(all(r["checks"].values()) for r in results)
    for r in results:
        for name, ok in r["checks"].items():
            log.info("Result channel %d, %s: %s", r["channel"], name, "PASS" if ok else "FAIL")
    if complete:
        offsets = [r["abs_offset_db"] for r in results]
        log.info("Absolute offset per channel: %s dB; highest minus lowest %.1f dB", ", ".join(f"ch {r['channel']}: {r['abs_offset_db']:+.1f}" for r in results), max(offsets) - min(offsets))
    else:
        log.info("The verification did not complete")
    log.info("Verification of %s: %s", args.sn, "PASS" if passed else "FAIL")

    for r in results:
        new, old = r.get("new"), r.get("old")
        ok = bool(r["checks"]) and all(r["checks"].values())
        b.append_csv(args.out_dir / CSV_NAME, CSV_HEADER, [
            stamp, args.sn, bd_addr, r["channel"], r["freq_mhz"], f"{args.path_loss:.2f}", source, f"{r['floor']:.2f}", r["n"],
            f"{new['offset']:.3f}" if new else "", f"{r['abs_offset_db']:.2f}" if new else "", f"{old['rms']:.3f}" if old else "",
            f"{new['rms']:.3f}" if new else "", f"{new['worst']:.2f}" if new else "", f"{new['worst_level']:.0f}" if new else "",
            f"{new['slope']:.4f}" if new else "",
        ] + [str(v) for v in lut] + ["PASS" if ok else "FAIL", f"{sn_dir.name}/{r['file']}"])
    log.info("Verification table: %s", args.out_dir / CSV_NAME)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
