#!/usr/bin/env python
"""
make_lut.py

Make the default LUT from the boards that were calibrated with calibrate.py.

Reads boards.csv, takes the row "all" (mean over the channels) of the latest passing
run of each board, and averages each of the 10 factors over the boards. The default
LUT value is the rounded mean. No board or instrument is needed.

Output, in --out-dir (default: data/ next to this file):
    default_lut.json   the LUT, for verify.py, with the boards and the statistics
    default_lut.h      C snippet with the 10 values for the firmware
    default_lut.csv    one row per entry: value, mean, lowest, highest, boards
    console            the table, the error of the default LUT on each board, and
                       k0 per channel

Examples:
    python make_lut.py
    python make_lut.py --sn "HUD_R1_REVC_#016,HUD_R1_REVC_#027"

Exit code 0 if a LUT was written and every check passes, 1 otherwise.
"""
import argparse
import csv
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

import board as b
from board import ENTRIES

CSV_NAME = "boards.csv"


def load_rows(path):
    """Rows of boards.csv as dicts."""
    if not path.exists():
        sys.exit(f"{path} not found. Run calibrate.py first, or give --out-dir.")
    with open(path, newline="", encoding="utf-8") as src:
        return list(csv.DictReader(src))


def main():
    """MAIN"""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=b.DEFAULT_OUT_DIR, help=f"Folder with boards.csv, also for the output. Default: {b.DEFAULT_OUT_DIR}")
    parser.add_argument("--sn", default="", help="Serial numbers to use, comma separated. Default: every board in boards.csv")
    parser.add_argument("--include-failed", action="store_true", help="Also use runs that did not pass")
    limits = parser.add_argument_group("pass limits")
    limits.add_argument("--min-boards", type=int, default=2, help="Boards needed for a default LUT. Default: 2")
    limits.add_argument("--board-err-max", type=float, default=1.5, help="Largest accepted distance (LSB) between a default LUT value and the factor measured on any board. Default: 1.5")
    args = parser.parse_args()

    rows = [r for r in load_rows(args.out_dir / CSV_NAME) if r["channel"] == "all"]
    wanted = [s.strip() for s in args.sn.split(",") if s.strip()]
    latest = {}
    for r in rows:  # file order is time order, the last one wins
        if wanted and r["sn"] not in wanted:
            continue
        if r["result"] != "PASS" and not args.include_failed:
            continue
        if not r[f"att_{ENTRIES[0].name}"]:
            continue
        latest[r["sn"]] = r
    for sn in wanted:
        if sn not in latest:
            print(f"Warning: no usable run of {sn} in boards.csv")
    if not latest:
        sys.exit("No usable board in boards.csv")
    boards = sorted(latest)
    atten = {sn: [float(latest[sn][f"att_{e.name}"]) for e in ENTRIES] for sn in boards}

    mean = [statistics.fmean(atten[sn][i] for sn in boards) for i in range(len(ENTRIES))]
    low = [min(atten[sn][i] for sn in boards) for i in range(len(ENTRIES))]
    high = [max(atten[sn][i] for sn in boards) for i in range(len(ENTRIES))]
    lut = [b.to_lut(m) for m in mean]

    print(f"Default LUT from {len(boards)} board(s): {', '.join(boards)}")
    print(f"  {'setting':<14} {'LUT entry':<14} {'mean':>7} {'lowest':>7} {'highest':>8} {'LUT':>5} {'hex':>5} {'nominal':>8} {'change':>7}")
    for e, m, lo, hi, v in zip(ENTRIES, mean, low, high, lut):
        print(f"  {e.label:<14} {e.name:<14} {m:7.2f} {lo:7.2f} {hi:8.2f} {v:5d}  0x{v:02X} {e.nominal:8d} {v - e.nominal:+7d}")

    print("Error of the default LUT on each board (LUT value minus measured factor, LSB):")
    worst = 0.0
    for sn in boards:
        err = [v - a for v, a in zip(lut, atten[sn])]
        worst = max(worst, max(abs(x) for x in err))
        print(f"  {sn:<22} " + " ".join(f"{x:+5.2f}" for x in err) + f"   largest {max(abs(x) for x in err):.2f}")

    # k0 per board and channel, from the per-channel rows of the same runs.
    k0 = {}
    with open(args.out_dir / CSV_NAME, newline="", encoding="utf-8") as src:
        for r in csv.DictReader(src):
            if r["sn"] in latest and r["time"] == latest[r["sn"]]["time"] and r["channel"] != "all" and r["k0_lsb"]:
                k0.setdefault(r["sn"], {})[int(r["channel"])] = (float(r["k0_lsb"]), float(r["abs_offset_db"]))
    print("k0 (mean of rssi_reg - 2 * CMW level at maximum gain) and how far the driver's dBm reads above the level at the board:")
    for sn in boards:
        for ch, (k, off) in sorted(k0.get(sn, {}).items()):
            print(f"  {sn:<22} channel {ch:2d}: k0 = {k:7.2f} LSB, offset {off:+.1f} dB")
    print("  The LUT does not correct this offset.")

    checks = {
        f"at least {args.min_boards} boards": len(boards) >= args.min_boards,
        f"default LUT within {args.board_err_max:.1f} LSB of every board": worst <= args.board_err_max,
    }

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "default_lut.json"
    with open(json_path, "w", encoding="utf-8") as out:
        json.dump({
            "made": now, "unit": "LSB, 0.5 dB per LSB", "boards": boards,
            "lut": dict(zip(b.ENTRY_NAMES, lut)),
            "mean": dict(zip(b.ENTRY_NAMES, [round(m, 3) for m in mean])),
            "lowest": dict(zip(b.ENTRY_NAMES, low)), "highest": dict(zip(b.ENTRY_NAMES, high)),
            "per_board": {sn: dict(zip(b.ENTRY_NAMES, atten[sn])) for sn in boards},
            "k0_lsb": {sn: {str(ch): k for ch, (k, _) in sorted(v.items())} for sn, v in k0.items()},
            "largest_board_error_lsb": round(worst, 3), "checks": checks,
        }, out, indent=1)
    csv_path = args.out_dir / "default_lut.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["lut_entry", "csem_addr", "setting", "lut_value", "lut_hex", "mean", "lowest", "highest", "nominal", "boards"])
        for e, m, lo, hi, v in zip(ENTRIES, mean, low, high, lut):
            writer.writerow([e.name, f"0x{e.lut_reg:03X}", e.label, v, f"0x{v:02X}", f"{m:.3f}", f"{lo:.3f}", f"{hi:.3f}", e.nominal, len(boards)])
    h_path = args.out_dir / "default_lut.h"
    with open(h_path, "w", encoding="utf-8") as out:
        out.write(
            "/* RSSI attenuation LUT (DIG_RX_TOP AGC_ATTEN_LUT_0, _1, _3, _4), 0.5 dB units.\n"
            " * Made by make_lut.py on " + now + " from " + str(len(boards)) + " board(s): " + ", ".join(boards) + ".\n"
            " *\n"
            " * Each line is the byte address of the radio register and the value. The driver\n"
            " * (rf_icytrxdm.c) does not write these registers today, so they keep their reset\n"
            " * values. To make this LUT the default, write the table in the radio init, after\n"
            " * the other register tables:\n"
            " *\n"
            " *     for (i = 0; i < RF_ICYDM_RSSI_LUT_SIZE; i++) {\n"
            " *         rf_icydm_reg_wr(rf_icydm_rssi_lut[i].addr, rf_icydm_rssi_lut[i].value);\n"
            " *     }\n"
            " */\n"
            f"#define RF_ICYDM_RSSI_LUT_SIZE {len(lut)}\n\n"
            "static const struct {\n    uint16_t addr;\n    uint8_t value;\n} rf_icydm_rssi_lut[RF_ICYDM_RSSI_LUT_SIZE] = {\n"
            + "".join(f"    {{0x{e.lut_reg:03X}, 0x{v:02X}}}, /* {e.name}, {e.label}: {v} (reset value {e.nominal}) */\n" for e, v in zip(ENTRIES, lut))
            + "};\n"
        )
    for path in (json_path, csv_path, h_path):
        print(f"Written: {path}")
    for name, ok in checks.items():
        print(f"Result {name}: {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    main()
