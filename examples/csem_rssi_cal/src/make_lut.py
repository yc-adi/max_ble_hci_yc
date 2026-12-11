#!/usr/bin/env python
"""
make_lut.py

Make the default LUT from the boards that were calibrated with calibrate.py.

Reads the boards.csv of every calibration data folder named in the --src list file,
takes the row "all" (mean over the channels) of the latest passing run of each board,
and averages each of the 10 factors over the boards. The default LUT value is the
rounded mean. No board or instrument is needed.

The --src list file is a text file with one calibration data folder per line (the
--out-dir of calibrate.py), for example:
    /home/yc/ws/max_ble_hci_yc/examples/csem_rssi_cal/src/data_066
    data_067
Empty lines and lines that start with # are skipped. A folder that is not an absolute
path is taken from the folder of the list file. If a board is in more than one
folder, the folder that comes later in the list wins.

Output, in the folder of the list file:
    default_lut.json   the LUT, with the boards and the statistics
    default_lut.h      C snippet with the 10 values for the firmware
    default_lut.csv    one row per entry: value, mean, lowest, highest, boards
    console            the table, the error of the default LUT on each board, and
                       k0 per channel

Examples:
    python make_lut.py --src revc_boards.txt
    python make_lut.py --src revc_boards.txt --sn "HUD_R1_REVC_#016,HUD_R1_REVC_#027"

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
        sys.exit(f"{path} not found. Check the folder in the --src list file, or run calibrate.py first.")
    with open(path, newline="", encoding="utf-8") as src:
        return list(csv.DictReader(src))


def load_folders(list_file):
    """Calibration data folders named in the list file, in file order."""
    if not list_file.is_file():
        sys.exit(f"{list_file} not found. It is a text file with one calibration data folder per line.")
    folders = []
    with open(list_file, encoding="utf-8") as src:
        for line in src:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            folder = Path(line).expanduser()
            if not folder.is_absolute():
                folder = list_file.parent / folder
            if not folder.is_dir():
                sys.exit(f"{folder} (from {list_file}) is not a folder")
            if folder not in folders:
                folders.append(folder)
    if not folders:
        sys.exit(f"{list_file} names no folder")
    return folders


def main():
    """MAIN"""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--src", type=Path, required=True, help="Calibration data folder list file: a text file, each line is a calibration output folder (the --out-dir of calibrate.py) with its boards.csv. The output is written to the folder of this file")
    parser.add_argument("--sn", default="", help="Serial numbers to use, comma separated. Default: every board in the folders")
    parser.add_argument("--include-failed", action="store_true", help="Also use runs that did not pass")
    limits = parser.add_argument_group("pass limits")
    limits.add_argument("--min-boards", type=int, default=2, help="Boards needed for a default LUT. Default: 2")
    limits.add_argument("--board-err-max", type=float, default=1.5, help="Largest accepted distance (LSB) between a default LUT value and the factor measured on any board. Default: 1.5")
    args = parser.parse_args()

    list_file = args.src.resolve()
    out_dir = list_file.parent
    folders = load_folders(list_file)
    print(f"Calibration data folders from {list_file}:")
    all_rows = []
    for folder in folders:
        folder_rows = load_rows(folder / CSV_NAME)
        print(f"  {folder}: {len(set(r['sn'] for r in folder_rows))} board(s)")
        for r in folder_rows:
            r["folder"] = str(folder)
        all_rows += folder_rows
    rows = [r for r in all_rows if r["channel"] == "all"]
    wanted = [s.strip() for s in args.sn.split(",") if s.strip()]
    latest = {}
    for r in rows:  # list order, then file order (time order); the last one wins
        if wanted and r["sn"] not in wanted:
            continue
        if r["result"] != "PASS" and not args.include_failed:
            continue
        if not r[f"att_{ENTRIES[0].name}"]:
            continue
        latest[r["sn"]] = r
    for sn in wanted:
        if sn not in latest:
            print(f"Warning: no usable run of {sn} in the folders")
    if not latest:
        failed = sorted(set(r["sn"] for r in rows if r["result"] != "PASS"))
        hint = f" Runs that did not pass: {', '.join(failed)}. They are used with --include-failed." if failed and not args.include_failed else ""
        sys.exit("No usable board in the folders." + hint)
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
    for r in all_rows:
        if r["sn"] in latest and r["folder"] == latest[r["sn"]]["folder"] and r["time"] == latest[r["sn"]]["time"] and r["channel"] != "all" and r["k0_lsb"]:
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
    json_path = out_dir / "default_lut.json"
    with open(json_path, "w", encoding="utf-8") as out:
        json.dump({
            "made": now, "unit": "LSB, 0.5 dB per LSB", "boards": boards,
            "src": str(list_file), "folders": {sn: latest[sn]["folder"] for sn in boards}, "runs": {sn: latest[sn]["time"] for sn in boards},
            "lut": dict(zip(b.ENTRY_NAMES, lut)),
            "mean": dict(zip(b.ENTRY_NAMES, [round(m, 3) for m in mean])),
            "lowest": dict(zip(b.ENTRY_NAMES, low)), "highest": dict(zip(b.ENTRY_NAMES, high)),
            "per_board": {sn: dict(zip(b.ENTRY_NAMES, atten[sn])) for sn in boards},
            "k0_lsb": {sn: {str(ch): k for ch, (k, _) in sorted(v.items())} for sn, v in k0.items()},
            "largest_board_error_lsb": round(worst, 3), "checks": checks,
        }, out, indent=1)
    csv_path = out_dir / "default_lut.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["lut_entry", "csem_addr", "setting", "lut_value", "lut_hex", "mean", "lowest", "highest", "nominal", "boards"])
        for e, m, lo, hi, v in zip(ENTRIES, mean, low, high, lut):
            writer.writerow([e.name, f"0x{e.lut_reg:03X}", e.label, v, f"0x{v:02X}", f"{m:.3f}", f"{lo:.3f}", f"{hi:.3f}", e.nominal, len(boards)])
    h_path = out_dir / "default_lut.h"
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
    print("For verify.py: --lut " + ",".join(str(v) for v in lut))
    for name, ok in checks.items():
        print(f"Result {name}: {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    main()
