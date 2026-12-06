#! /usr/bin/env python3
"""
step4_gain_settings.py

Step 4 of the calibration bring-up: does each of the 10 gain settings lower the RSSI
by a plausible amount?

    With the gain locked, one stage at a time is set to a lower gain code. The other
    stages stay at maximum. The RSSI must drop by about the nominal attenuation of
    that setting (12, 24 or 36 LSB for the LNA and BQF stages, 40 LSB for the RF
    attenuator; 1 LSB = 0.5 dB).

This is a quick check with one reading per setting, not the calibration. The full
sweeps are Step 5. Steps 1 to 3 must pass first.

Why not one fixed level for everything: with the gain locked, the usable RSSI range
is only about floor + 20 to 64 LSB (Step 3), which is less than the largest drop
(about 37 LSB). So the script raises the CMW level for each setting by the nominal
attenuation, so that every reading lands near the same RSSI (--target-rssi). The
drop is then

    drop = (2 * level + k0) - rssi

where 2 * level + k0 is what maximum gain would read at that level, and k0 comes
from reference readings at maximum gain in the same run.

What the script does:

    1. board: reset, check that the LUT and gain registers are at their init values,
       infinite LE RX test on the channel
    2. the 10 LUT entries are set to 0, so that the RSSI shows the real gain drop
    3. gain locked at maximum, RX restarted
    4. floor (CMW off), then reference readings at maximum gain at --ref-levels:
       k0 = mean of (rssi - 2 * level)
    5. for each of the 10 settings: set the gain code, set the CMW level, read the
       RSSI without an RX restart, restart RX, read again, set the stage back to
       maximum
    6. reference readings again, to see whether anything drifted
    7. LUT and gain registers restored, CMW restored, RX test ended, board reset

Pass criteria:

    - for each setting, the reading (after the RX restart) is inside the usable
      range, and the drop is within --tolerance LSB of the nominal value
    - k0 at the end is within --ref-tol LSB of k0 at the start

For information: the difference between the reading without and after the restart.

Levels are CMW levels. The level at the board is the CMW level minus --path-loss.

Usage (from the repo root):
    python examples/csem_rssi_cal/cal/step4_gain_settings.py [--target-rssi LSB]
        [--tolerance LSB] [--path-loss dB] [-c CHANNEL] [common options]

Output:
    examples/csem_rssi_cal/cal/results/step4/step4_<date>_<time>.csv
    logs/csem_rssi_cal_step4_<date>_<time>.log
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

RESULT_DIR = HERE / "results" / "step4"
MAX_LEVEL_DBM = -20.0

# stage, gain register, gain code, code at maximum gain, LUT entry, LUT address, nominal drop (LSB)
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


def reference(radio, cmw, args, label):
    """k0 from readings at maximum gain: mean of (rssi - 2 * level)."""
    values = []
    for level in args.ref_levels:
        cmw.set_level(level)
        mean = c.measure(radio, f"{label}: max gain, CMW {level:+.0f} dBm", args)
        values.append(mean - 2 * level)
    return statistics.fmean(values)


def main():
    """MAIN"""
    parser = c.make_parser(__doc__, with_tx=False)
    parser.set_defaults(tolerance=8.0)
    parser.add_argument("--cmw-host", default=DEFAULT_HOST, help=f"CMW IP address. Default: {DEFAULT_HOST}")
    parser.add_argument("--cmw-port", type=int, default=DEFAULT_PORT, help=f"CMW SCPI socket port. Default: {DEFAULT_PORT}")
    parser.add_argument("--path-loss", type=float, default=7.9, help="Loss (dB) between the CMW and the board antenna connector. Default: 7.9")
    parser.add_argument("--result-dir", type=Path, default=RESULT_DIR, help=f"Folder for the result file. Default: {RESULT_DIR}")
    parser.add_argument("--ref-levels", type=lambda t: [float(v) for v in t.split(",")], default=[-76.0, -74.0, -72.0], help="CMW levels (dBm) of the reference readings at maximum gain. Default: -76,-74,-72")
    parser.add_argument("--target-rssi", type=float, default=46.0, help="RSSI (LSB) each setting should read if its drop is nominal. Default: 46 (middle of the usable range)")
    parser.add_argument("--margin", type=float, default=20.0, help="Usable range: RSSI more than this (LSB) above the floor. Default: 20")
    parser.add_argument("--rssi-max", type=float, default=64.0, help="Usable range: RSSI at most this. Default: 64")
    parser.add_argument("--ref-tol", type=float, default=2.0, help="Largest accepted change of k0 between start and end (LSB). Default: 2")
    args = parser.parse_args()
    c.check_common_args(args)
    freq_hz = (2402 + 2 * args.channel) * 1e6

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    _, file_handler = c.setup_logging("step4")
    log.info(
        "Step 4: channel %d (%.0f MHz), path loss %.1f dB, target RSSI %.0f LSB, tolerance %.0f LSB",
        args.channel, freq_hz / 1e6, args.path_loss, args.target_rssi, args.tolerance,
    )
    checks = {}
    rows = []
    cmw = None
    rx = None
    radio = None
    try:
        cmw = Cmw(args.cmw_host, args.cmw_port)
        log.info("CMW: %s", cmw.idn)
        cmw.save_settings()
        cmw.setup_cw(freq_hz, args.ref_levels[0])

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

        log.info("Floor and reference at maximum gain (RSSI in LSB, mean of %d reads):", args.samples)
        floor = c.measure(radio, "CMW off (floor)", args)
        low = floor + args.margin
        cmw.output(True)
        k0_start = reference(radio, cmw, args, "start")
        log.info("Floor %.1f LSB, usable range above %.1f up to %.0f LSB, k0 = %.2f LSB", floor, low, args.rssi_max, k0_start)

        log.info("The 10 gain settings:")
        for stage, gain_reg, code, max_code, lut_name, _, nominal in SETTINGS:
            level = round((args.target_rssi + nominal - k0_start) / 2, 1)
            if level > MAX_LEVEL_DBM:
                raise RuntimeError(f"{stage} code {code}: level {level} dBm is above {MAX_LEVEL_DBM} dBm")
            label = f"{stage} code {code}"
            cmw.set_level(level)
            radio.write(f"AGC_{stage}", gain_reg, code)
            no_restart = c.measure(radio, f"{label}, {level:+.1f} dBm, no restart", args)
            radio.restart_rx()
            reading = c.measure(radio, f"{label}, {level:+.1f} dBm, after restart", args)
            samples = list(c.measure.last_samples)
            radio.write(f"AGC_{stage}", gain_reg, max_code)
            expected_max_gain = 2 * level + k0_start
            rows.append({
                "stage": stage, "code": code, "lut": lut_name, "level": level, "nominal": nominal,
                "max_gain": expected_max_gain, "no_restart": no_restart, "reading": reading,
                "drop": expected_max_gain - reading, "samples": samples,
                "in_range": low < reading <= args.rssi_max,
            })
        radio.restart_rx()
        k0_end = reference(radio, cmw, args, "end")
        cmw.output(False)

        log.info("  %-13s %-14s %9s %9s %9s %8s %8s %9s %9s  %s", "setting", "LUT entry", "CMW dBm", "max gain", "reading", "drop", "nominal", "drop-nom", "no rest.", "result")
        for r in rows:
            r["ok"] = r["in_range"] and abs(r["drop"] - r["nominal"]) <= args.tolerance
            log.info(
                "  %-13s %-14s %9.1f %9.1f %9.1f %8.1f %8d %+9.1f %+9.1f  %s%s",
                f"{r['stage']} code {r['code']}", r["lut"], r["level"], r["max_gain"], r["reading"], r["drop"],
                r["nominal"], r["drop"] - r["nominal"], r["no_restart"] - r["reading"],
                "PASS" if r["ok"] else "FAIL", "" if r["in_range"] else " (reading outside the usable range)",
            )
        log.info("  max gain = what maximum gain would read at that level (2 * level + k0); no rest. = reading without restart minus reading after restart")
        log.info("k0 at the start %.2f, at the end %.2f, change %+.2f LSB (limit %.1f)", k0_start, k0_end, k0_end - k0_start, args.ref_tol)
        worst_restart = max(rows, key=lambda r: abs(r["no_restart"] - r["reading"]))
        log.info(
            "For information: largest difference without / after the RX restart is %+.1f LSB (%s code %d)",
            worst_restart["no_restart"] - worst_restart["reading"], worst_restart["stage"], worst_restart["code"],
        )
        checks[f"all 10 settings drop the RSSI by the nominal value +/- {args.tolerance:.0f} LSB"] = all(r["ok"] for r in rows)
        checks["the reference did not drift"] = abs(k0_end - k0_start) <= args.ref_tol

        args.result_dir.mkdir(parents=True, exist_ok=True)
        path = args.result_dir / f"step4_{stamp}.csv"
        with open(path, "w", encoding="utf-8") as out:
            out.write("stage,code,lut_entry,cmw_dbm,board_dbm,max_gain_rssi_lsb,reading_no_restart_lsb,reading_lsb,drop_lsb,nominal_lsb,drop_minus_nominal_lsb,in_range,result,samples_hex\n")
            for r in rows:
                out.write(
                    f"{r['stage']},{r['code']},{r['lut']},{r['level']:.1f},{r['level'] - args.path_loss:.1f},{r['max_gain']:.2f},"
                    f"{r['no_restart']:.2f},{r['reading']:.2f},{r['drop']:.2f},{r['nominal']},{r['drop'] - r['nominal']:.2f},"
                    f"{'yes' if r['in_range'] else 'no'},{'PASS' if r['ok'] else 'FAIL'},{' '.join(f'{v:02X}' for v in r['samples'])}\n"
                )
            out.write(f"# floor_lsb,{floor:.2f}\n# k0_start_lsb,{k0_start:.3f}\n# k0_end_lsb,{k0_end:.3f}\n")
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
    passed = len(checks) == 2 and all(checks.values())
    if len(checks) < 2:
        log.info("The checks did not run")
    log.info("Step 4 overall: %s", "PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
