# 06 Step 5 report: the 10 LUT values from level sweeps, 5 repeats

Date: 2026-12-02, 16:50 to 17:15. Board: brd2 (rev C, serial adapter `DT03OGQ4`).

## TL;DR

- Step 5 **passes in all 5 runs**: all 60 sweeps are straight in the window, `k0`
  does not drift, and all LUT values are within 8 LSB of nominal.
- **Proposed LUT values** (from the mean of the 5 runs, default in brackets):
  BQF2 12 / 23 / 35 (12 / 24 / 36), BQF1 11 / 23 / 35 (12 / 24 / 36),
  LNA 14 / 26 / 38 (12 / 24 / 36), RF attenuator 35 (40).
- The measured attenuation repeats between runs within **0.5 LSB (0.25 dB)**.
- In 5 of the 10 entries the rounded value differs by 1 LSB between runs, because
  the attenuation is close to a half (for example 11.4 to 11.7).
- The values are **measured only**. They are not written to the radio for use and
  not verified with the AGC free. That is Step 6.

## 1. What was tested

One thing only: measure the attenuation of each of the 10 gain settings with a level
sweep, and turn it into a LUT value. This is the CSEM method:

```
rssi = 2 * level + k        (gain locked, LUT cleared, straight part)
LUT  = round(k0 - k)        (k0 = k at maximum gain; 1 LSB = 0.5 dB)
```

Script: `step5_lut_sweeps.py`, run 5 times with the default options.

How one run goes:

1. The script sets the CMW to an unmodulated carrier (CW) at 2440 MHz.
2. It resets the board over HCI, checks that the LUT and gain registers are at their
   init values, and starts the infinite LE RX test on channel 19.
3. It writes 0 to the 10 LUT entries, locks the gain at maximum and restarts RX, as
   in Steps 3 and 4.
4. It reads the floor (CMW off). The window of usable readings is from floor + 20 to
   64 LSB.
5. It sweeps the level at maximum gain: 15 levels in 2 dB steps, 10 reads at each.
   `k0` is the mean of `rssi - 2 * level` over the points in the window.
6. For each of the 10 settings it writes the gain code, runs the same kind of sweep,
   takes `k`, and sets the stage back to maximum.
7. It sweeps at maximum gain again. The `k0` used for the LUT values is the mean of
   the first and the last sweep.
8. It restores the LUT and gain registers and the CMW, ends the RX test and resets
   the board.

One run is 12 sweeps of 15 levels (180 readings) and takes about 4.5 minutes.

**Sweep range.** The window is about 18 dB wide. At maximum gain it lies at about
-87 to -69 dBm at the CMW. A setting with a nominal attenuation of N LSB moves it up
by N / 2 dB. So each sweep is shifted up by N / 2 dB and covers the window with a
few points to spare on both sides. The CSEM script sweeps the whole level range and
then uses a window in the same way; the shifted sweep only saves time.

| Item | Value |
|---|---|
| Source | R&S CMW270, GPRF generator, CW, RF1 COM, 2440 MHz (BLE channel 19) |
| CMW levels | Maximum gain: -92 to -64 dBm. Nominal 12: -86 to -58. Nominal 24: -80 to -52. Nominal 36: -74 to -46. RF attenuator: -72 to -44. Step 2 dB |
| Path loss | 7.9 dB, CMW to the brd2 antenna connector. It cancels in `k0 - k`, so the LUT values do not depend on it |
| Window | RSSI above floor + 20 LSB and at most 64 LSB (CSEM uses 80, which is in saturation on this board, see Step 3) |
| RSSI read | Register `0x3BC` through `hds-reg`, 10 reads per level, 0.1 s apart, after 0.3 s settling |
| Firmware | Office build `build_controller_rev_c` of 2026-12-01 11:03 |

Pass criteria (my choice, not from CSEM or the requirements):

- each of the 12 sweeps has at least 5 points in the window, a slope between 1.8 and
  2.2 LSB per dB, and no window point further than 3 LSB from `2 * level + k`,
- `k0` of the last sweep is within 2 LSB of `k0` of the first,
- every LUT value is within 8 LSB of the nominal value.

## 2. Results

Units: **LSB** is one step of the RSSI register (1 LSB = 0.5 dB).

### 2.1 Attenuation and LUT value per setting

The run columns are `k0 - k` in LSB, before rounding.

| Setting | LUT entry | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean (LSB) | Spread of the 5 runs (LSB) | Rounded per run | Proposed LUT value | Default | Change (LSB) | Change (dB) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BQF2 code 2 | `lut_4_atten_2` | 11.68 | 11.69 | 11.39 | 11.62 | 11.56 | 11.59 | 0.30 | 12, 12, 11, 12, 12 | 12 (`0x0C`) | 12 | 0 | 0 |
| BQF2 code 1 | `lut_4_atten_1` | 23.39 | 23.14 | 23.01 | 23.48 | 23.28 | 23.26 | 0.47 | 23 in all | 23 (`0x17`) | 24 | -1 | -0.5 |
| BQF2 code 0 | `lut_4_atten_0` | 35.16 | 34.89 | 34.87 | 35.13 | 35.10 | 35.03 | 0.29 | 35 in all | 35 (`0x23`) | 36 | -1 | -0.5 |
| BQF1 code 2 | `lut_3_atten_2` | 11.53 | 11.21 | 11.11 | 11.41 | 11.18 | 11.29 | 0.42 | 12, 11, 11, 11, 11 | 11 (`0x0B`) | 12 | -1 | -0.5 |
| BQF1 code 1 | `lut_3_atten_1` | 22.71 | 22.93 | 22.67 | 22.77 | 22.82 | 22.78 | 0.26 | 23 in all | 23 (`0x17`) | 24 | -1 | -0.5 |
| BQF1 code 0 | `lut_3_atten_0` | 34.83 | 34.58 | 34.36 | 34.68 | 34.58 | 34.60 | 0.48 | 35, 35, 34, 35, 35 | 35 (`0x23`) | 36 | -1 | -0.5 |
| LNA code 2 | `lut_1_atten_2` | 13.82 | 13.33 | 13.33 | 13.78 | 13.69 | 13.59 | 0.50 | 14, 13, 13, 14, 14 | 14 (`0x0E`) | 12 | +2 | +1.0 |
| LNA code 1 | `lut_1_atten_1` | 26.43 | 26.37 | 26.24 | 26.44 | 26.49 | 26.39 | 0.26 | 26 in all | 26 (`0x1A`) | 24 | +2 | +1.0 |
| LNA code 0 | `lut_1_atten_0` | 38.60 | 38.23 | 38.32 | 38.44 | 38.52 | 38.42 | 0.37 | 39, 38, 38, 38, 39 | 38 (`0x26`) | 36 | +2 | +1.0 |
| RF attenuator code 1 | `lut_0_atten_1` | 35.34 | 35.23 | 35.23 | 35.32 | 35.13 | 35.25 | 0.21 | 35 in all | 35 (`0x23`) | 40 | -5 | -2.5 |

"Proposed LUT value" is the mean of the 5 runs, rounded.

### 2.2 Per run

| Run | Time | Floor (LSB) | `k0` first sweep (LSB) | `k0` last sweep (LSB) | Change (LSB) | `k0` used (LSB) | Result |
|---|---|---|---|---|---|---|---|
| 1 | 16:50:54 | 4.2 | 201.03 | 200.83 | -0.20 | 200.93 | PASS |
| 2 | 16:56:37 | 2.7 | 200.75 | 200.79 | +0.04 | 200.77 | PASS |
| 3 | 17:01:11 | 6.1 | 200.58 | 200.75 | +0.17 | 200.67 | PASS |
| 4 | 17:05:44 | 6.0 | 200.80 | 200.95 | +0.15 | 200.88 | PASS |
| 5 | 17:10:18 | 5.5 | 200.73 | 200.87 | +0.14 | 200.80 | PASS |

### 2.3 Quality of the sweeps (all 5 runs)

| Sweep | Points in the window | Slope (LSB per dB) | Largest distance of a window point from `2 * level + k` (LSB) |
|---|---|---|---|
| Maximum gain (10 sweeps) | 10 or 11 | 1.928 to 2.034 | 1.60 |
| BQF2 (15 sweeps) | 9 or 10 | 1.977 to 2.028 | 0.74 |
| BQF1 (15 sweeps) | 9 or 10 | 1.987 to 2.051 | 1.04 |
| LNA (15 sweeps) | 9 to 11 | 1.971 to 2.042 | 1.51 |
| RF attenuator (5 sweeps) | 9 to 11 | 1.948 to 2.024 | 1.54 |

Limits: at least 5 points, slope 1.8 to 2.2, distance at most 3 LSB.

## 3. What the results show

- **The method works on this board.** Every sweep gives a straight line with a slope
  of about 2 LSB per dB, and the attenuation of each setting repeats within 0.5 LSB
  over 5 runs with 5 board resets.
- **The sweeps agree with the single readings of Step 4.** The largest difference of
  the means is 0.7 LSB (BQF2 code 0: 35.0 here, 35.7 in Step 4).
- **Six entries change by 1 LSB (0.5 dB) or less** from the default: all of BQF2 and
  BQF1.
- **The LNA entries go up by 2 LSB (1 dB).** The LNA attenuates more than nominal.
- **The RF attenuator entry goes down by 5 LSB (2.5 dB)**: 17.6 dB measured against
  the nominal 20 dB. This is the largest correction.
- **`k0` is stable within a run** (change of 0.20 LSB at most) and between the runs
  (200.67 to 200.93).

## 4. Things to note

1. **Rounding.** For 5 entries the attenuation is near a half, so single runs round
   to different values (for example BQF2 code 2: 11.4 to 11.7 gives 11 or 12). The
   difference is 1 LSB (0.5 dB), which is the resolution of the LUT. Taking the mean
   of several runs before rounding gives a stable value. A single run is good to
   1 LSB.
2. **`k0` is about 1.3 LSB lower than in Step 3** (200.8 now, 202.1 to 202.4 at
   14:41 to 14:46). Step 4 already showed the change: 202.2 in runs 1 to 3, 200.9 to
   201.1 in runs 4 and 5 (14:59). So the absolute level of the receiver moved by
   about 0.6 dB during the afternoon. I did not look for the cause (temperature is a
   guess). The LUT values are not affected, because `k0` and `k` are measured in the
   same run. The absolute offset of the RSSI is affected.
3. **The top of the window at maximum gain bends slightly.** At maximum gain,
   `rssi - 2 * level` is about 201.0 up to -72 dBm, then 200.5 to 200.8 at -70 dBm
   and 199.8 to 200.2 at -68 dBm (RSSI about 60 to 64). Above the window it falls
   further (198.2 at -64 dBm). So the last two window points pull `k0` down by about
   0.2 LSB. With reduced gain the sweeps stay straight up to RSSI 73. A lower
   `--rssi-max` for the maximum gain sweep (about 58) would remove this. It is below
   the LUT resolution, so I left it.
4. **The RF attenuator sweep bends in the same way above its window**: 165.5 in the
   window, 163.0 to 164.0 from -48 dBm up (RSSI 68 to 75). These points are outside
   the window and not used.
5. **The low end is noisy.** Below about RSSI 30 the points scatter by up to 2 LSB
   (10 reads per point). The window starts at floor + 20, so with a floor of 2.7 to
   6.1 the first window point is at RSSI 23 to 27.
6. **CMW network.** Run 1 needed 7 retries (about a minute) to reach the CMW. Runs 2
   to 5 needed none.
7. **One channel, one board.** Channel 19, brd2. Whether the values hold on other
   channels or boards is not tested.
8. **Not verified yet.** These values make the gain steps consistent with the model
   `rssi = 2 * level + k`. Whether the RSSI with the AGC free is better with them
   than with the default LUT is Step 6.

## 5. Files

| File | Content |
|---|---|
| `step5_lut_sweeps.py` | The script |
| `results/step5/step5_20261202_*_lut.csv` | One file per run: per setting `k`, points, slope, largest distance, `k0 - k`, the LUT value, nominal; `k0` of both reference sweeps and the floor |
| `results/step5/step5_20261202_*_points.csv` | One file per run: all 180 sweep points with the mean, lowest and highest read, whether the point is in the window, and all samples |
| `results/step5/csem_rssi_cal_step5_20261202_*.log` | The 5 run logs, with the HCI traffic |

### Run commands

Before a run: the board is powered with the firmware loaded, the serial adapter
`DT03OGQ4` is connected, and the CMW answers at 10.20.16.7 port 5025. All commands
are run from the repo root, `/home/yc/ws/max_ble_hci_yc`.

One run with the default options:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step5_lut_sweeps.py
```

The 5 runs of this report, one after the other:

```bash
for i in 1 2 3 4 5; do
    .venv/bin/python examples/csem_rssi_cal/cal/step5_lut_sweeps.py
done
```

The same run with the default options written out:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step5_lut_sweeps.py \
    -c 19 -n 10 --interval 0.1 --settle 0.3 --path-loss 7.9 \
    --start=-92 --stop=-64 --step 2 --margin 20 --rssi-max 64 \
    --min-points 5 --slope-min 1.8 --slope-max 2.2 --resid-max 3 \
    --ref-tol 2 --tolerance 8
```

Each run writes its log to `logs/csem_rssi_cal_step5_<date>_<time>.log` (git-ignored).
The logs of the 5 runs were copied to `results/step5/` afterwards:

```bash
cp logs/csem_rssi_cal_step5_20261202_*.log examples/csem_rssi_cal/cal/results/step5/
```

A negative value needs the `=` form, for example `--start=-90`. `--help` lists all
options.

## 6. Next

Step 5 is done. Step 6 (proposed, not started): with the AGC free, sweep the level
with the default LUT and with the LUT values of this step, and compare how straight
the RSSI is across the gain changes.
