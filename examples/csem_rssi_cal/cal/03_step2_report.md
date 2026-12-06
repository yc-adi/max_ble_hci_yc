# 03 Step 2 report: RSSI against the CMW level, AGC free, 5 repeats

Date: 2026-12-02, 14:27 to 14:30. Board: brd2 (rev C, serial adapter `DT03OGQ4`).

## TL;DR

- Step 2 **passes in all 5 runs**: with the AGC free, the RSSI follows the CMW level
  in a straight line.
- Slope: **2.01 to 2.03 LSB per dB** (expected 2.0, accepted 1.8 to 2.2).
- No point is further than **1.7 LSB (0.84 dB)** from the fitted line (limit 4 LSB).
- From -75 dBm up, the readings repeat between runs within 0.7 LSB. From -50 to
  -35 dBm they are identical in all 5 runs.
- For information: the uncalibrated conversion reads **11.1 to 12.4 dB above** the
  level at the board, almost the same at every level.

## 1. What was tested

One thing only: does the RSSI rise by 2 LSB for every dB of input level, when the
radio's AGC picks the gain itself. No gain lock, no LUT change.

Script: `step2_level_sweep.py`, run 5 times with the default options.

How one run goes:

1. The script sets the CMW to an unmodulated carrier (CW) at 2440 MHz, with the
   output off.
2. It resets the board over HCI, checks that the LUT and gain registers are at their
   init values, and starts the infinite LE RX test on channel 19. The receiver is now
   on all the time and the AGC picks the gain itself.
3. It reads the RSSI register 10 times with the CMW off. The mean is the floor.
4. It switches the CMW output on and steps the level from -90 to -30 dBm in 5 dB
   steps. At each level it waits 0.3 s, reads the RSSI register 10 times and takes
   the mean. That gives 13 points of RSSI against level.
5. It fits a straight line through the points that are at least 20 LSB above the
   floor, and checks the slope of the line and how far each point is from it.
6. It switches the CMW off, restores the CMW settings, ends the RX test and resets
   the board. The 13 points go to a CSV file.

The 5 runs were started one after the other, each with its own board reset.

| Item | Value |
|---|---|
| Source | R&S CMW270, GPRF generator, CW, RF1 COM |
| Frequency | 2440 MHz (BLE channel 19) |
| CMW levels | -90 to -30 dBm in 5 dB steps (13 levels) |
| Path loss | 7.9 dB, CMW to the brd2 antenna connector |
| Level at the board | -97.9 to -37.9 dBm |
| Board state | Reset, then infinite LE RX test on channel 19, AGC free |
| Radio registers | Checked at the start of every run: the 10 LUT entries and 6 gain registers are at their init values |
| RSSI read | Register `0x3BC` through `hds-reg`, 10 reads per level, 0.1 s apart, after 0.3 s settling |
| Firmware | Office build `build_controller_rev_c` of 2026-12-01 11:03 |

Each run: RSSI with the CMW off (the floor), then at every level. A straight line is
fitted through the points that are at least 20 LSB above the floor.

Pass criteria:

- at least 5 points are 20 LSB or more above the floor,
- the slope of the line is between 1.8 and 2.2 LSB per dB,
- no used point is further than 4 LSB (2 dB) from the line.

The limits are my choice, not from CSEM or the requirements.

## 2. Results

Units:

- **LSB**: one step of the RSSI register (0 to 255), 1 LSB = 0.5 dB. Not dBm.
- **Mean**: every reading is the mean of 10 integer register reads, so it can have a
  fraction.
- **dBm**: the CMW level and the level at the board are absolute levels.

### 2.1 Per run

| Run | Time | Floor, CMW off (LSB) | Points used | Slope (LSB per dB) | Largest distance from the line | Result |
|---|---|---|---|---|---|---|
| 1 | 14:27:26 | 3.9 | 12 of 13 | 2.031 | +1.00 LSB (+0.50 dB) at -35 dBm | PASS |
| 2 | 14:28:46 | 7.7 | 12 of 13 | 2.019 | -1.67 LSB (-0.84 dB) at -30 dBm | PASS |
| 3 | 14:29:08 | 5.7 | 12 of 13 | 2.027 | -1.47 LSB (-0.74 dB) at -30 dBm | PASS |
| 4 | 14:29:30 | 6.3 | 12 of 13 | 2.012 | +1.30 LSB (+0.65 dB) at -35 dBm | PASS |
| 5 | 14:29:52 | 7.4 | 12 of 13 | 2.022 | +1.31 LSB (+0.65 dB) at -35 dBm | PASS |

The -90 dBm point is not used for the line: its RSSI (about 21 to 25) is less than
20 LSB above the floor.

### 2.2 Per level

RSSI mean of each run in LSB.

| CMW level (dBm) | Level at the board (dBm) | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Single reads, all runs (LSB) | Spread of the 5 means (LSB) |
|---|---|---|---|---|---|---|---|---|
| off | off | 3.9 | 7.7 | 5.7 | 6.3 | 7.4 | 0 to 16 | 3.8 |
| -90 | -97.9 | 20.9 | 24.8 | 24.1 | 21.9 | 21.7 | 9 to 30 | 3.9 |
| -85 | -92.9 | 31.9 | 33.3 | 32.6 | 34.2 | 33.5 | 27 to 39 | 2.3 |
| -80 | -87.9 | 43.6 | 41.7 | 42.1 | 42.6 | 42.3 | 39 to 46 | 1.9 |
| -75 | -82.9 | 52.9 | 53.0 | 52.7 | 53.3 | 52.7 | 51 to 55 | 0.6 |
| -70 | -77.9 | 63.2 | 63.1 | 63.1 | 63.0 | 62.5 | 61 to 64 | 0.7 |
| -65 | -72.9 | 73.0 | 72.9 | 73.0 | 73.0 | 72.9 | 72 to 73 | 0.1 |
| -60 | -67.9 | 82.4 | 82.6 | 82.6 | 82.8 | 82.6 | 82 to 84 | 0.4 |
| -55 | -62.9 | 93.1 | 93.1 | 93.2 | 93.5 | 93.2 | 93 to 94 | 0.4 |
| -50 | -57.9 | 103.0 | 103.0 | 103.0 | 103.0 | 103.0 | 103 | 0.0 |
| -45 | -52.9 | 114.0 | 114.0 | 114.0 | 114.0 | 114.0 | 114 | 0.0 |
| -40 | -47.9 | 124.0 | 124.0 | 124.0 | 124.0 | 124.0 | 124 | 0.0 |
| -35 | -42.9 | 135.0 | 135.0 | 135.0 | 135.0 | 135.0 | 135 | 0.0 |
| -30 | -37.9 | 143.6 | 142.0 | 142.4 | 142.8 | 142.6 | 142 to 144 | 1.6 |

## 3. What the results show

- **The RSSI follows the level in a straight line** over 55 dB (-85 to -30 dBm at the
  CMW), with a slope of 2.01 to 2.03 LSB per dB. The register scale of 0.5 dB per LSB
  is confirmed.
- **The line is clean.** The largest distance of a point from the line is 1.67 LSB
  (0.84 dB), well inside the 4 LSB limit.
- **The readings repeat.** From -75 dBm up the 5 runs agree within 0.7 LSB, apart
  from -30 dBm (1.6 LSB).
- **Weak signals are noisier.** Below -75 dBm at the CMW the single reads spread by
  up to 21 LSB and the run means differ by 2 to 4 LSB. At -90 dBm the signal is close
  to the floor.

## 4. Things to note

1. **Steps of 10 or 11 LSB per 5 dB, not always 10.** For example 103, 114, 124, 135
   from -50 to -35 dBm. The line still fits within 1.7 LSB. This step has not looked
   at whether these small deviations come from the AGC changing gain. That is what
   the later steps are for.
2. **-35 and -30 dBm are the points furthest from the line** in every run: -35 dBm is
   1.0 to 1.3 LSB above it, -30 dBm is 0.6 to 1.7 LSB below it. It is also the only
   strong level where the 5 runs differ (142.0 to 143.6).
3. **Absolute offset, for information only.** With the uncalibrated conversion of the
   CEVA driver (`rssi / 2 - 98`), the RSSI in dBm is 11.1 to 12.4 dB above the level
   at the board (mean of 5 runs per level). It is not a pass criterion here. The
   number depends on the 7.9 dB path loss being right.
4. **CMW network.** Run 1 needed 7 retries (about a minute) to reach the CMW. Runs 2
   to 5 needed none.
5. **One channel, one board.** Channel 19, brd2.

## 5. Changes to the shared code

- `_common.py`: new `check_init_state()`. It reads the 10 LUT entries and the 6 gain
  registers and stops the script if one is not at its init value. An HCI reset does
  not restore these registers, so a killed script could leave them changed (this
  happened before Step 1, see `01_plan.md` section 9).
- `_common.py`: `measure()` now keeps the samples of the last reading, so the scripts
  can save them.

## 6. Files

| File | Content |
|---|---|
| `step2_level_sweep.py` | The script |
| `results/step2/step2_20261202_14*.csv` | One file per run: per level the mean, lowest and highest read, distance from the line, converted dBm, error, and all samples |
| `results/step2/csem_rssi_cal_step2_20261202_14*.log` | The 5 run logs, with the HCI traffic |

### Run commands

Before a run: the board is powered with the firmware loaded, the serial adapter
`DT03OGQ4` is connected, and the CMW answers at 10.20.16.7 port 5025. All commands
are run from the repo root, `/home/yc/ws/max_ble_hci_yc`.

One run with the default options:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step2_level_sweep.py
```

The 5 runs of this report, one after the other:

```bash
for i in 1 2 3 4 5; do
    .venv/bin/python examples/csem_rssi_cal/cal/step2_level_sweep.py
done
```

The same run with the default options written out:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step2_level_sweep.py \
    -c 19 -n 10 --interval 0.1 --settle 0.3 --path-loss 7.9 \
    --start=-90 --stop=-30 --step 5 --margin 20 --min-points 5 \
    --slope-min 1.8 --slope-max 2.2 --max-residual 4
```

Each run writes its log to `logs/csem_rssi_cal_step2_<date>_<time>.log` (git-ignored).
The logs of the 5 runs were copied to `results/step2/` afterwards:

```bash
cp logs/csem_rssi_cal_step2_20261202_*.log examples/csem_rssi_cal/cal/results/step2/
```

A negative value needs the `=` form, for example `--start=-90`. `--help` lists all
options.


## 7. Next

Step 2 is done. Step 3 (proposed, not started): lock the gain at maximum, restart RX
so the lock takes effect, and check that this gives a stable `k0`.
