# 14 Results of brd027 (HUD_R1_REVC_#027)

Date: 2026-12-03, 14:20 to 18:30. Board: brd027, serial number HUD_R1_REVC_#027.

Board naming: the board called "brd2" in reports 02 to 12 and in the PPT is
**brd016** (HUD_R1_REVC_#016). This file holds every result of **brd027**. The
comparison of the two boards is in `15_brd016_brd027_summary.md`.

## TL;DR

- **The method works on brd027 as it did on brd016.** Steps 1, 2, 4, 5 and 6 pass in
  every run. Step 3 gives the right `k0` but fails its own check in 4 of 5 runs, for
  a reason that does not touch the calibration (section 3.3).
- **LUT of brd027, channel 19: 36, 39, 27, 14, 35, 23, 12, 35, 23, 12**
  (default 40, 36, 24, 12, 36, 24, 12, 36, 24, 12).
- **With the AGC free the calibrated LUT gives a straighter RSSI on all three
  channels:** RMS of the error 0.95 to 0.56 LSB on channel 19, 0.80 to 0.51 on
  channel 39, 0.82 to 0.50 on channel 0.
- **The LUT of brd016 also works on brd027:** RMS 0.64 LSB on channel 19, against
  0.56 with the board's own LUT and 0.95 with the default LUT.
- **The factors change little with frequency:** at most 0.9 LSB between the three
  channels, the same picture as on brd016.
- **Absolute offset:** the driver reads 9.8 dB (channels 19 and 0) and 9.0 dB
  (channel 39) above the level at the board. Not corrected by the LUT.
- **New on this board:** with the gain locked at maximum, the reading on channel 19
  falls back above saturation (75 to about 50 LSB in one run, 75 to 68 in three
  runs). brd016 stayed at 75.

## 1. Setup

| Item | Value |
|---|---|
| Board | brd027, HUD_R1_REVC_#027. BD address read over HCI: 00:E0:22:A0:0F:E2 (may be a firmware default) |
| Firmware | The one already on the board. I did not load it and did not compare it with the build used on brd016 |
| Serial adapter | Same adapter as for brd016 (`DT03OGQ4`), 921600 baud, flow control, 2 stop bits |
| Source | R&S CMW270, GPRF generator, CW, RF1 COM |
| Channels | 19 (2440 MHz), 39 (2480 MHz), 0 (2402 MHz) |
| Path loss | 7.9 dB, **assumed**: same cable as for brd016, same value at the three frequencies. Not measured again |
| Highest CMW level | -20 dBm |
| Scripts and limits | The same scripts and pass limits as on brd016, no change |
| `rssi_reg` | Raw value of the RSSI register 0x3BC, 0.5 dB per LSB. Mean of 10 reads per reading |

The scripts print the board as "brd2" in their logs. That is only the name of the
serial port role in the scripts; the board on the bench was brd027.

## 2. What was run

| Step | Script | Channel | Runs | Result |
|---|---|---|---|---|
| 1 Signal check | `step1_signal_check.py` | 19 | 5 | 5 PASS |
| 2 Level sweep, AGC free | `step2_level_sweep.py` | 19 | 5 | 5 PASS |
| 3 Gain lock and `k0` | `step3_gain_lock.py` | 19 | 5 | 1 PASS, 4 FAIL (section 3.3) |
| 3 Gain lock and `k0` | `step3_gain_lock.py` | 39, 0 | 1 each | 2 PASS |
| 4 Gain settings | `step4_gain_settings.py` | 19 | 5 | 5 PASS |
| 5 LUT calibration | `step5_lut_sweeps.py` | 19, 39, 0, interleaved | 5 each | 15 PASS |
| 6 Verification, AGC free | `step6_verify.py` with `--lut2` | 19, 39, 0, interleaved | 5 each | 15 PASS |

## 3. Results

### 3.1 Step 1: signal check (channel 19)

| Run | CMW off (LSB) | CMW on, -50 dBm (LSB) | Rise (LSB) | Result |
|---|---|---|---|---|
| 1 | 5.2 | 100.0 | +94.8 | PASS |
| 2 | 8.3 | 100.0 | +91.7 | PASS |
| 3 | 7.3 | 102.2 | +94.9 | PASS |
| 4 | 10.5 | 102.0 | +91.5 | PASS |
| 5 | 8.1 | 102.1 | +94.0 | PASS |

The reading at -50 dBm is 100 in runs 1 and 2 and 102 in runs 3 to 5. I did not look
for the cause. brd016 read 103.

### 3.2 Step 2: level sweep with the AGC free, default LUT (channel 19)

| Run | Floor (LSB) | Fitted line | Result |
|---|---|---|---|
| 1 | 7.9 | `rssi_reg` = 2.003 * level + 202.78 | PASS |
| 2 | 8.6 | 2.023 * level + 203.67 | PASS |
| 3 | 11.4 | 2.035 * level + 204.25 | PASS |
| 4 | 9.9 | 2.013 * level + 203.26 | PASS |
| 5 | 10.7 | 2.027 * level + 203.94 | PASS |

The slope is 2.00 to 2.04 LSB per dB: 0.5 dB per LSB, as on brd016. Every point is
within 4 LSB of the line.

### 3.3 Step 3: gain lock and `k0`

| Run | Channel | `k0` (LSB) | Points | Slope | Top of the sweep, -40 to -30 dBm | Result |
|---|---|---|---|---|---|---|
| 1 | 19 | (163.85, wrong) | 18 | 0.17 | about 50 LSB | FAIL: slope |
| 2 | 19 | 199.48 | 9 | 1.97 | 75, flat | PASS |
| 3 | 19 | 199.67 | 9 | 2.00 | 75, then 70, 69, 68 from -34 dBm | FAIL: not flat |
| 4 | 19 | 199.76 | 10 | 1.96 | 75, then 70, 69, 67 | FAIL: not flat |
| 5 | 19 | 199.54 | 9 | 2.06 | 75, then 70, 69, 68 | FAIL: not flat |
| 1 | 39 | 198.27 | 11 | 1.96 | 79 | PASS |
| 1 | 0 | 199.95 | 11 | 1.95 | 79 | PASS |

**The gain lock works on brd027.** At -40 dBm the reading is 121 to 123 LSB with the
AGC free and 50 to 80 LSB after the lock and the RX restart, in every run. `k0` is
199.5 to 199.8 LSB in the four runs with a clean window.

**Why 4 runs fail.** On channel 19 the locked reading does not stay at 75 LSB above
saturation:

- Run 1: from -46 dBm up the reading drops from 76 to 45 to 52 LSB. These readings
  are inside the window (above floor + 20, at most 64), so the script used them and
  got a wrong `k0`.
- Runs 3 to 5: from -34 dBm up the reading drops from 75 to 70, 69, 68. The script
  checks that the top of the sweep is flat within 4 LSB; the change is 7.5 to 7.9.

The calibration sweeps of Step 5 stop at -64 dBm at maximum gain, far below these
levels, so Step 5 is not affected. I do not know why the reading falls back, and why
run 1 differs from runs 3 to 5. The final code (`src/calibrate.py`) now ignores
every reading after the first one above the window.

Saturation level: 75 LSB on channel 19, 79 on channels 39 and 0. The window limit of
64 holds on all three.

### 3.4 Step 4: each gain setting lowers the RSSI (channel 19)

One reading per setting, mean of 5 runs.

| Setting | LUT entry | Nominal (LSB) | Drop, mean (LSB) | Lowest to highest | Result |
|---|---|---|---|---|---|
| BQF2 code 2 | `lut_4_atten_2` | 12 | 11.56 | 11.17 to 12.17 | 5 PASS |
| BQF2 code 1 | `lut_4_atten_1` | 24 | 23.22 | 22.70 to 23.77 | 5 PASS |
| BQF2 code 0 | `lut_4_atten_0` | 36 | 35.38 | 34.77 to 35.70 | 5 PASS |
| BQF1 code 2 | `lut_3_atten_2` | 12 | 11.28 | 11.07 to 11.47 | 5 PASS |
| BQF1 code 1 | `lut_3_atten_1` | 24 | 23.18 | 22.87 to 23.50 | 5 PASS |
| BQF1 code 0 | `lut_3_atten_0` | 36 | 34.42 | 34.07 to 34.90 | 5 PASS |
| LNA code 2 | `lut_1_atten_2` | 12 | 14.04 | 13.70 to 14.47 | 5 PASS |
| LNA code 1 | `lut_1_atten_1` | 24 | 27.18 | 26.97 to 27.47 | 5 PASS |
| LNA code 0 | `lut_1_atten_0` | 36 | 39.28 | 39.10 to 39.37 | 5 PASS |
| RF attenuator (switch) code 1 | `lut_0_atten_1` | 40 | 36.02 | 35.70 to 36.27 | 5 PASS |

### 3.5 Step 5: LUT calibration on three channels

Measured attenuation `k0 - k` in LSB, mean of 5 runs. The 5 runs of one entry differ
by 0.5 LSB at most.

| Setting | LUT entry | Default | Ch 19 (2440) | Ch 39 (2480) | Ch 0 (2402) | Highest minus lowest |
|---|---|---|---|---|---|---|
| RF attenuator (switch) code 1 | `lut_0_atten_1` | 40 | 35.82 | 35.71 | 36.73 | 1.02 |
| LNA code 0 | `lut_1_atten_0` | 36 | 39.27 | 38.53 | 38.49 | 0.78 |
| LNA code 1 | `lut_1_atten_1` | 24 | 27.18 | 26.46 | 26.45 | 0.73 |
| LNA code 2 | `lut_1_atten_2` | 12 | 14.29 | 13.44 | 13.68 | 0.85 |
| BQF1 code 0 | `lut_3_atten_0` | 36 | 34.74 | 34.85 | 34.63 | 0.22 |
| BQF1 code 1 | `lut_3_atten_1` | 24 | 23.07 | 23.06 | 23.01 | 0.06 |
| BQF1 code 2 | `lut_3_atten_2` | 12 | 11.51 | 11.52 | 11.50 | 0.02 |
| BQF2 code 0 | `lut_4_atten_0` | 36 | 35.07 | 35.06 | 35.00 | 0.07 |
| BQF2 code 1 | `lut_4_atten_1` | 24 | 23.31 | 23.36 | 23.24 | 0.12 |
| BQF2 code 2 | `lut_4_atten_2` | 12 | 11.63 | 11.72 | 11.60 | 0.12 |

Rounded LUT per channel, in the order of the table:

| Channel | LUT |
|---|---|
| 19 (2440 MHz) | 36, 39, 27, 14, 35, 23, 12, 35, 23, 12 |
| 39 (2480 MHz) | 36, 39, 26, 13, 35, 23, 12, 35, 23, 12 |
| 0 (2402 MHz) | 37, 38, 26, 14, 35, 23, 12, 35, 23, 12 |

`k0` and absolute offset, mean of 5 runs. The offset is how far the driver's dBm
value (`rssi_reg / 2 - 98`) reads above the level at the board: `k0 / 2 - 98 + 7.9`.

| Channel | `k0` (LSB) | The 5 runs | Offset (dB) |
|---|---|---|---|
| 19 | 199.70 | 199.60 to 199.87 | +9.8 |
| 39 | 198.21 | 198.19 to 198.25 | +9.0 |
| 0 | 199.70 | 199.50 to 199.86 | +9.8 |

`k0` changed by 0.39 LSB at most between the start and the end of a run (limit 2.0).

### 3.6 Step 6: verification with the AGC free

Sweep from -90 to -20 dBm in 1 dB steps, RX restarted at every level.
`err = rssi_reg - 2 * level`. Offset is the mean of `err`; RMS and largest distance
are of `err` around the offset. Computed on the mean of the 5 runs; "default" is the
mean of the two default sweeps of each run.

| Channel | LUT | Offset (LSB) | RMS (LSB) | Largest distance (LSB) |
|---|---|---|---|---|
| 19 | default | 200.43 | 0.95 | 2.43 |
| 19 | brd027, channel 19 | 199.93 | 0.56 | 1.87 |
| 19 | brd016, channel 19 (35, 38, 26, 14, 35, 23, 11, 35, 23, 12) | 199.65 | 0.64 | 2.05 |
| 39 | default | 199.09 | 0.80 | 2.09 |
| 39 | brd027, channel 19 | 198.49 | 0.51 | 1.31 |
| 39 | brd027, channel 39 | 198.43 | 0.53 | 1.45 |
| 0 | default | 200.60 | 0.82 | 1.80 |
| 0 | brd027, channel 19 | 200.05 | 0.50 | 1.07 |
| 0 | brd027, channel 0 | 199.95 | 0.51 | 1.05 |

RMS per run (LSB):

| Channel | LUT | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 |
|---|---|---|---|---|---|---|
| 19 | default (first sweep) | 1.06 | 1.02 | 1.03 | 1.04 | 1.00 |
| 19 | brd027, channel 19 | 0.63 | 0.55 | 0.58 | 0.48 | 0.58 |
| 19 | brd016, channel 19 | 0.79 | 0.68 | 0.68 | 0.64 | 0.75 |
| 39 | default (first sweep) | 0.86 | 0.85 | 0.87 | 0.86 | 0.86 |
| 39 | brd027, channel 19 | 0.54 | 0.57 | 0.55 | 0.61 | 0.62 |
| 39 | brd027, channel 39 | 0.69 | 0.60 | 0.60 | 0.73 | 0.55 |
| 0 | default (first sweep) | 0.85 | 0.75 | 0.92 | 0.98 | 0.89 |
| 0 | brd027, channel 19 | 0.54 | 0.56 | 0.54 | 0.58 | 0.56 |
| 0 | brd027, channel 0 | 0.60 | 0.54 | 0.57 | 0.54 | 0.58 |

Mean of `err` per level range (LSB). The ranges are where the difference between the
calibrated and the default LUT is constant, so where the AGC holds one gain setting.
The borders move by 1 or 2 dB between the channels.

| Channel | LUT | -86 to -68 dBm | -66 to -40 | -39 to -32 | -31 to -28 | -27 to -20 | Highest minus lowest |
|---|---|---|---|---|---|---|---|
| 19 | default | 200.18 | 200.78 | 201.75 | 199.77 | 198.60 | 3.15 |
| 19 | brd027, channel 19 | 200.15 | 199.79 | 199.75 | 199.65 | 199.75 | 0.50 |
| 19 | brd016, channel 19 | 200.11 | 199.52 | 199.75 | 199.75 | 198.60 | 1.51 |
| 39 | default | 198.65 | 199.36 | 200.38 | 199.00 | 197.95 | 2.42 |
| 39 | brd027, channel 19 | 198.56 | 198.34 | 198.38 | 198.50 | 198.99 | 0.65 |
| 39 | brd027, channel 39 | 198.65 | 198.35 | 198.38 | 197.80 | 198.38 | 0.85 |
| 0 | default | 200.18 | 200.94 | 201.75 | 200.25 | 199.36 | 2.39 |
| 0 | brd027, channel 19 | 200.10 | 199.93 | 199.75 | 200.26 | 200.42 | 0.67 |
| 0 | brd027, channel 0 | 200.19 | 199.92 | 199.75 | 200.29 | 199.53 | 0.76 |

## 4. What the results show

1. **The calibrated LUT removes the steps between the gain ranges.** With the default
   LUT the ranges differ by 2.4 to 3.2 LSB (1.2 to 1.6 dB). With the LUT of channel
   19 they agree within 0.5 to 0.7 LSB on all three channels.
2. **One LUT per board is enough.** On channels 39 and 0 the LUT of channel 19 is as
   good as the LUT measured on that channel (RMS 0.51 against 0.53, 0.50 against
   0.51).
3. **The LUT of brd016 on brd027 is better than the default, and a little worse than
   the board's own LUT.** RMS 0.64 against 0.56 and 0.95. The remaining difference is
   1 LSB in two level ranges (-46 to -40 dBm and -27 to -20 dBm).
4. **The default LUT is further off on brd027 than on brd016.** RMS 0.95 against 0.91
   LSB; the gain ranges differ by 3.2 LSB against 2.0.
5. **The frequency dependence is in the RF attenuator (switch) and LNA entries**, up
   to 1.0 LSB. The BQF1 and BQF2 entries are the same on the three channels within
   0.2 LSB.

## 5. Things to note

1. **Path loss is assumed**, 7.9 dB. It does not change the LUT values. It changes
   the absolute offset one to one.
2. **Step 3 check and the reading above saturation**, section 3.3. Not understood.
3. **RF attenuator (switch) entry.** Measured with the gain locked (35.8 LSB on
   channel 19). Not confirmed with the AGC free. In the top range (-27 to -20 dBm)
   the brd027 LUT and the brd016 LUT differ by 1 LSB, so that range uses at least one
   of the four entries in which the two LUTs differ (RF attenuator (switch), LNA code
   0, LNA code 1, BQF1 code 2). Which one, I cannot tell from these data.
4. **Step 1 reading** of 100 in two runs and 102 in three, not explained.
5. **Step 2 and Step 6 offsets differ** (line constant 203 to 204 in Step 2, offset
   200.4 in Step 6). Step 2 does not restart RX at each level; Step 6 does. The same
   difference is in the brd016 results.

## 6. Final code on this board

The scripts in `../src` were run on brd027 after the steps above.

| Script | Run | Result |
|---|---|---|
| `calibrate.py` | 15:46, 3 channels, 14.5 minutes | FAIL: one sweep on channel 19 not straight (one noisy point at -90 dBm, 5.0 LSB from the line, limit 3). The factors were right |
| `calibrate.py` | 16:01, after the fix below | PASS, all 10 checks |
| `make_lut.py` | brd016 (imported) and brd027 | PASS: default LUT 36, 38, 26, 13, 35, 23, 11, 35, 23, 12 |
| `verify.py` | 18:11, default LUT, 3 channels, 11.5 minutes | PASS, all 12 checks |

**Fix after the first run.** The lower edge of the window was floor + 20 LSB only.
The floor reading moves between about 1 and 11 LSB from run to run, so with a low
floor reading a noisy point came into the window. `calibrate.py` now also requires
`rssi_reg` above 30 (`--rssi-min`).

**`calibrate.py`, second run**, factors in LSB, mean of the three channels:

| Setting | `calibrate.py` | Bring-up (section 3.5, mean of the 3 channels) | LUT of the board |
|---|---|---|---|
| RF attenuator (switch) code 1 | 36.28 | 36.09 | 36 |
| LNA code 0 | 38.84 | 38.76 | 39 |
| LNA code 1 | 26.70 | 26.70 | 27 |
| LNA code 2 | 13.71 | 13.80 | 14 |
| BQF1 code 0 | 34.79 | 34.74 | 35 |
| BQF1 code 1 | 23.04 | 23.05 | 23 |
| BQF1 code 2 | 11.45 | 11.51 | 11 |
| BQF2 code 0 | 35.09 | 35.04 | 35 |
| BQF2 code 1 | 23.30 | 23.30 | 23 |
| BQF2 code 2 | 11.66 | 11.65 | 12 |

One run of `calibrate.py` agrees with the mean of 5 bring-up runs within 0.2 LSB.
`k0`: 199.78 (channel 0), 199.73 (19), 198.18 (39) LSB.

**`verify.py` with the default LUT of the two boards** (one run):

| Channel | RMS, LUT as found (LSB) | RMS, default LUT of the two boards (LSB) | Largest distance (LSB) | Slope | Offset (dB) |
|---|---|---|---|---|---|
| 0 | 0.91 | 0.56 | 1.19 | 1.985 | +9.8 |
| 19 | 1.00 | 0.79 | 2.45 at -85 dBm | 1.972 | +9.7 |
| 39 | 0.87 | 0.52 | 1.32 | 1.987 | +9.0 |

"LUT as found" is the LUT in the radio registers before the script writes anything:
40, 36, 24, 12, 36, 24, 12, 36, 24, 12.

## 7. Files

| File | Content |
|---|---|
| `results/brd027/step1/` | Console output of the 5 runs, logs |
| `results/brd027/step2/`, `step3/`, `step4/` | One CSV per run, logs |
| `results/brd027/step5/` | Channel 19: per run `_lut.csv` and `_points.csv`; Step 6 files are in `step6/` |
| `results/brd027/freq2/` | Channel 39: Step 3, Step 5 and Step 6 files, logs |
| `results/brd027/freq3/` | Channel 0: Step 3, Step 5 and Step 6 files, logs |
| `../src/data/` | Output of the final code: `boards.csv`, `default_lut.*`, `verify.csv`, `HUD_R1_REVC__027/` |

## 8. Commands

Run from the repository root (`max_ble_hci_yc`).

```bash
C=examples/csem_rssi_cal/cal
R=$C/results/brd027

# Steps 1 to 4, 5 times each, channel 19
.venv/bin/python $C/step1_signal_check.py
.venv/bin/python $C/step2_level_sweep.py --result-dir $R/step2
.venv/bin/python $C/step3_gain_lock.py --result-dir $R/step3
.venv/bin/python $C/step4_gain_settings.py --result-dir $R/step4

# Step 3 once on channels 39 and 0
.venv/bin/python $C/step3_gain_lock.py -c 39 --result-dir $R/freq2
.venv/bin/python $C/step3_gain_lock.py -c 0 --result-dir $R/freq3

# Step 5, 5 rounds over the three channels
.venv/bin/python $C/step5_lut_sweeps.py -c 19 --result-dir $R/step5
.venv/bin/python $C/step5_lut_sweeps.py -c 39 --result-dir $R/freq2
.venv/bin/python $C/step5_lut_sweeps.py -c 0 --result-dir $R/freq3

# Step 6, 5 rounds over the three channels
F1=36,39,27,14,35,23,12,35,23,12
.venv/bin/python $C/step6_verify.py -c 19 --lut $F1 --lut2 35,38,26,14,35,23,11,35,23,12 --result-dir $R/step6
.venv/bin/python $C/step6_verify.py -c 39 --lut $F1 --lut2 36,39,26,13,35,23,12,35,23,12 --result-dir $R/freq2
.venv/bin/python $C/step6_verify.py -c 0 --lut $F1 --lut2 37,38,26,14,35,23,12,35,23,12 --result-dir $R/freq3
```
