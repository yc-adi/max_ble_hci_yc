# 12 Report: calibration at three frequencies

Date: 2026-12-02, 21:35 to 00:05. Board: brd2 (rev C). Plan: `11_freq_plan.md`.

## 1. Answers

**Question 1: if we calibrate at different frequencies, do we get close calibration
factors? Yes.** All 10 values agree within 1 LSB (0.5 dB) between 2440 MHz and the
two band edges.

- The six baseband values (BQF1, BQF2) do not change with frequency: at most 0.2 LSB,
  which is below the run-to-run spread.
- The LNA values are 0.8 LSB (0.4 dB) lower at 2480 MHz than at 2440 MHz. This is a
  real frequency effect; it is above the spread on all three LNA settings.
- The RF attenuator value is 0.85 LSB higher at 2402 MHz than at 2440 MHz, and
  1.05 LSB apart between the two band edges.
- After rounding, the LUT of f2 differs from the LUT of f1 in 2 entries and the LUT of
  f3 in 2 entries, each by 1.

**Question 2: does the LUT of f1 work at f2 and f3? Yes. It is better than the default
LUT at both, and close to the LUT measured at the same frequency.**

| AGC free, -90 to -20 dBm, mean of 5 runs | Default LUT | LUT of f1 | Own-frequency LUT |
|---|---|---|---|
| f2 (ch 39): RMS of the error (LSB) | 0.79 | 0.62 | 0.53 |
| f2 (ch 39): highest minus lowest gain-range mean (LSB) | 1.56 | 0.96 | 0.40 |
| f3 (ch 0): RMS of the error (LSB) | 0.87 | 0.54 | 0.52 |
| f3 (ch 0): highest minus lowest gain-range mean (LSB) | 1.90 | 0.41 | 0.37 |

- At f3 the LUT of f1 is as good as the own LUT.
- At f2 the LUT of f1 leaves one step of 1 LSB (0.5 dB) between -31 and -23 dBm, which
  the own LUT removes. This is the LNA difference found in question 1.
- The RF attenuator entry is not covered by this check (section 6).

**A larger frequency effect than the LUT is the absolute offset.** With the same LUT,
channel 39 reads about 2 LSB (1 dB) lower than channel 0, and 1.7 LSB lower than
channel 19. The LUT cannot correct this; it is one offset per frequency.

## 2. What was run

| Part | Script | Channels | Runs | Result |
|---|---|---|---|---|
| A | `step3_gain_lock.py` | 39, 0 | 1 and 2 | ch 39 PASS; ch 0 FAIL on one check (section 3) |
| B | `step5_lut_sweeps.py` | 19, 39, 0, interleaved | 5 each | 15 of 15 PASS |
| C | `step6_verify.py` with `--lut2` | 39, 0, interleaved | 5 each | 10 of 10 PASS |

No CMW dropout in any run. Path loss 7.9 dB taken at all three frequencies.

## 3. Part A: saturation check at f2 and f3

| Channel | Frequency | `k0` (LSB) | Saturation level (LSB) | Slope (LSB per dB) | Result |
|---|---|---|---|---|---|
| 39 | 2480 MHz | 199.11 | 75.2 | 1.980 | PASS |
| 0 | 2402 MHz | 200.98, 201.10 | 75 | 1.993, 1.961 | FAIL: flat-top check |

- Both frequencies saturate at RSSI 75, as channel 19 does. The window limit of 64
  holds.
- **Channel 0 observation:** with the gain locked at maximum, the reading is 75 from
  -52 to -32 dBm but 69 to 70 at -30 dBm. Seen in both runs, in every read. The level
  is 14 dB above the highest level the calibration uses with this gain, so Parts B and
  C are not affected. I did not look for the cause.

## 4. Part B: the 10 values at three frequencies (question 1)

Measured attenuation `k0 - k` in LSB, mean of 5 runs. "Spread" is highest minus lowest
of the 5 runs.

| Entry | f1 ch 19 | spread | f2 ch 39 | spread | f3 ch 0 | spread | f2 - f1 | f3 - f1 |
|---|---|---|---|---|---|---|---|---|
| BQF2 code 2 (`lut_4_atten_2`) | 11.58 | 0.34 | 11.63 | 0.45 | 11.67 | 0.19 | +0.05 | +0.09 |
| BQF2 code 1 (`lut_4_atten_1`) | 23.28 | 0.47 | 23.39 | 0.23 | 23.31 | 0.15 | +0.11 | +0.03 |
| BQF2 code 0 (`lut_4_atten_0`) | 35.05 | 0.25 | 35.15 | 0.22 | 34.85 | 0.10 | +0.10 | -0.20 |
| BQF1 code 2 (`lut_3_atten_2`) | 11.20 | 0.54 | 11.27 | 0.36 | 11.23 | 0.20 | +0.07 | +0.02 |
| BQF1 code 1 (`lut_3_atten_1`) | 22.79 | 0.51 | 22.85 | 0.15 | 22.79 | 0.13 | +0.06 | 0.00 |
| BQF1 code 0 (`lut_3_atten_0`) | 34.54 | 0.38 | 34.70 | 0.25 | 34.73 | 0.21 | +0.15 | +0.19 |
| LNA code 2 (`lut_1_atten_2`) | 13.53 | 0.54 | 12.76 | 0.27 | 13.46 | 0.17 | **-0.78** | -0.08 |
| LNA code 1 (`lut_1_atten_1`) | 26.31 | 0.40 | 25.48 | 0.26 | 26.05 | 0.25 | **-0.84** | -0.26 |
| LNA code 0 (`lut_1_atten_0`) | 38.37 | 0.29 | 37.60 | 0.36 | 37.95 | 0.13 | **-0.77** | -0.43 |
| RF attenuator (`lut_0_atten_1`) | 35.27 | 0.42 | 35.07 | 0.44 | 36.12 | 0.26 | -0.20 | **+0.85** |

Largest difference to f1: 0.84 LSB (0.42 dB). Largest difference between any two
frequencies: 1.05 LSB (RF attenuator, f3 against f2). The plan's limit for "close" was
1 LSB against f1; it is met.

The f1 values of this session agree with Step 5 of the afternoon within 0.1 LSB
(for example LNA 13.59, 26.39, 38.42 then; 13.53, 26.31, 38.37 now).

### Rounded LUT per frequency

| Entry | Default | f1 | f2 | f3 |
|---|---|---|---|---|
| `lut_0_atten_1` (RF attenuator) | 40 | 35 | 35 | **36** |
| `lut_1_atten_0` (LNA code 0) | 36 | 38 | 38 | 38 |
| `lut_1_atten_1` (LNA code 1) | 24 | 26 | **25** | 26 |
| `lut_1_atten_2` (LNA code 2) | 12 | 14 | **13** | **13** |
| `lut_3_atten_0/1/2` (BQF1) | 36 / 24 / 12 | 35 / 23 / 11 | 35 / 23 / 11 | 35 / 23 / 11 |
| `lut_4_atten_0/1/2` (BQF2) | 36 / 24 / 12 | 35 / 23 / 12 | 35 / 23 / 12 | 35 / 23 / 12 |

LNA code 2 at f1 is 13.53 and at f3 13.46: the two round to different values although
they differ by only 0.08 LSB.

### Error per entry when the f1 LUT is used at f2 and f3

Error = LUT value minus measured attenuation at that frequency, in LSB. No AGC is
involved; this covers all 10 entries, including the RF attenuator.

| Entry | f1 LUT at f2 | own LUT at f2 | f1 LUT at f3 | own LUT at f3 |
|---|---|---|---|---|
| RF attenuator | -0.07 | -0.07 | **-1.12** | -0.12 |
| LNA code 0 | +0.40 | +0.40 | +0.05 | +0.05 |
| LNA code 1 | +0.52 | -0.48 | -0.05 | -0.05 |
| LNA code 2 | **+1.24** | +0.24 | +0.54 | -0.46 |
| BQF1 code 0 / 1 / 2 | +0.30 / +0.15 / -0.27 | same | +0.27 / +0.21 / -0.23 | same |
| BQF2 code 0 / 1 / 2 | -0.15 / -0.39 / +0.37 | same | +0.15 / -0.31 / +0.33 | same |

- An own-frequency LUT is within 0.5 LSB on every entry, which is the rounding limit.
- The f1 LUT is within 0.6 LSB on 8 entries at each frequency. The two exceptions are
  LNA code 2 at f2 (+1.24 LSB = 0.6 dB) and the RF attenuator at f3 (-1.12 LSB =
  0.6 dB).
- For comparison, the default LUT is off by 4.7 LSB on the RF attenuator and by 2.4 LSB
  on LNA code 0 at f1.

### `k0` per frequency (absolute offset, gain locked at maximum)

| Channel | Mean of 5 runs (LSB) | Lowest | Highest |
|---|---|---|---|
| 19 (2440 MHz) | 200.72 | 200.54 | 200.86 |
| 39 (2480 MHz) | 199.01 | 198.89 | 199.15 |
| 0 (2402 MHz) | 201.09 | 201.06 | 201.13 |

Channel 39 is 1.7 LSB (0.85 dB) below channel 19 and 2.1 LSB (1.0 dB) below channel 0.
This assumes the path loss is the same 7.9 dB at all three frequencies; a cable or
CMW difference of this size across 80 MHz would look the same.

## 5. Part C: verification with the AGC free (question 2)

Four sweeps per run: default LUT, LUT of f1, own-frequency LUT, default LUT again.
-90 to -20 dBm at the CMW in 1 dB steps, RX restarted at every level. The error is
`rssi - 2 * level`; RMS and largest distance are taken around the mean of the sweep.
Mean of 5 runs; the range in brackets is lowest to highest run.

### f2, channel 39 (2480 MHz)

| Sweep | Mean of the error (LSB) | RMS (LSB) | Largest distance in any run (LSB) |
|---|---|---|---|
| Default LUT | 199.95 | 0.79 (0.73 to 0.85) | 2.64 |
| LUT of f1 | 199.23 | 0.62 (0.59 to 0.68) | 2.05 |
| Own LUT (f2) | 199.11 | 0.53 (0.49 to 0.57) | 1.47 |
| Default LUT again | 200.00 | 0.79 (0.78 to 0.81) | 2.59 |

| Mean of the error per level range (LSB) | -86 to -69 | -68 to -48 | -47 to -33 | -32 to -20 | Highest minus lowest |
|---|---|---|---|---|---|
| Default LUT | 199.30 | 199.92 | 200.85 | 200.00 | 1.56 |
| LUT of f1 | 199.38 | 198.95 | 198.95 | 199.89 | 0.96 |
| Own LUT (f2) | 199.31 | 198.95 | 198.95 | 199.30 | 0.40 |

### f3, channel 0 (2402 MHz)

| Sweep | Mean of the error (LSB) | RMS (LSB) | Largest distance in any run (LSB) |
|---|---|---|---|
| Default LUT | 202.03 | 0.87 (0.84 to 0.90) | 2.06 |
| LUT of f1 | 201.26 | 0.54 (0.51 to 0.57) | 1.91 |
| Own LUT (f3) | 201.17 | 0.52 (0.48 to 0.55) | 1.82 |
| Default LUT again | 201.98 | 0.87 (0.81 to 0.92) | 2.96 |

| Mean of the error per level range (LSB) | -86 to -69 | -68 to -48 | -47 to -33 | -32 to -20 | Highest minus lowest |
|---|---|---|---|---|---|
| Default LUT | 201.47 | 202.10 | 203.26 | 201.45 | 1.90 |
| LUT of f1 | 201.45 | 201.07 | 201.25 | 201.38 | 0.41 |
| Own LUT (f3) | 201.38 | 201.03 | 201.23 | 201.12 | 0.37 |

For reference, f1 (channel 19) in Step 6: RMS 0.91 with the default LUT, 0.62 with the
LUT of f1.

### Against the criteria of the plan

| Criterion | f2 | f3 |
|---|---|---|
| RMS with the f1 LUT smaller than with the default LUT | 0.62 < 0.79: yes | 0.54 < 0.87: yes |
| RMS with the f1 LUT within 0.2 LSB of the own LUT | 0.09: yes | 0.02: yes |

### Where the f1 LUT and the own LUT read differently

- **f2:** the same from -90 to -32 dBm. From -31 to -23 dBm the own LUT reads 1 LSB
  lower (the two LNA entries that differ). From -22 to -20 dBm the same again.
- **f3:** the same from -90 to -33 dBm. From -32 to -28 dBm the own LUT reads up to
  1 LSB lower. From -27 to -20 dBm the same again.
- So the top level range holds two gain states, with the change near -22 dBm at f2 and
  near -27 dBm at f3. Which gain codes they are cannot be read back. At f3 the upper
  state reads the same with both LUTs although they differ in two entries (+1 on the
  RF attenuator, -1 on LNA code 2); the two differences cancelling is one possible
  reading, and it would mean the RF attenuator is in use there. This is not confirmed.

## 6. Limits

1. **RF attenuator in Part C:** not confirmed as exercised (level kept at -20 dBm). For
   this entry the answer to question 2 rests on Part B: the f1 value is 1.1 LSB
   (0.6 dB) off at f3.
2. **Gain-range boundaries** in the tables are those found on channel 19. Which gain
   codes the AGC uses in each range is not known.
3. **Yardstick:** "close" = 1 LSB and "works" = within 0.2 LSB RMS are my choice. There
   is no target accuracy yet.
4. **Path loss** taken as 7.9 dB at all frequencies. This matters for `k0`, not for the
   LUT values.
5. **One board, one evening, carrier only.**
6. The **channel 0 reading at -30 dBm with the gain locked** (section 3) is not
   explained.

## 7. What this suggests

- One LUT for the whole band, measured at mid-band, is within about 0.6 dB per entry
  and gives almost the full improvement at the band edges.
- If a per-frequency correction is wanted, the absolute offset (1 dB across the band)
  is the larger term, before the LUT.
- If only one LUT is kept, the mean of the three frequencies would halve the worst
  entry error. I did not test such a LUT.

## 8. Files

| Folder | Content |
|---|---|
| `results/freq1_repeat/` | Channel 19: 5 Step 5 runs (`_points.csv`, `_lut.csv`, logs) |
| `results/freq2/` | Channel 39: 1 Step 3 run, 5 Step 5 runs, 5 Step 6 runs, logs |
| `results/freq3/` | Channel 0: 2 Step 3 runs, 5 Step 5 runs, 5 Step 6 runs, logs |

The Step 6 CSV files of this test have the extra columns `rssi_d_second_lsb`,
`err_d_lsb`, `samples_d_hex` for the own-frequency LUT.

### Run commands

Preconditions as in `07_step6_report.md` (firmware loaded, CMW reachable, run from
`/home/yc/ws/max_ble_hci_yc`).

```
cd /home/yc/ws/max_ble_hci_yc
R=examples/csem_rssi_cal/cal/results

# Part A
.venv/bin/python examples/csem_rssi_cal/cal/step3_gain_lock.py -c 39 --result-dir $R/freq2
.venv/bin/python examples/csem_rssi_cal/cal/step3_gain_lock.py -c 0  --result-dir $R/freq3

# Part B: 5 rounds, interleaved
for round in 1 2 3 4 5; do
  .venv/bin/python examples/csem_rssi_cal/cal/step5_lut_sweeps.py -c 19 --result-dir $R/freq1_repeat
  .venv/bin/python examples/csem_rssi_cal/cal/step5_lut_sweeps.py -c 39 --result-dir $R/freq2
  .venv/bin/python examples/csem_rssi_cal/cal/step5_lut_sweeps.py -c 0  --result-dir $R/freq3
done

# Part C: 5 rounds, interleaved. --lut is the LUT of f1, --lut2 the own-frequency LUT.
F1=35,38,26,14,35,23,11,35,23,12
for round in 1 2 3 4 5; do
  .venv/bin/python examples/csem_rssi_cal/cal/step6_verify.py -c 39 --lut $F1 \
      --lut2 35,38,25,13,35,23,11,35,23,12 --result-dir $R/freq2
  .venv/bin/python examples/csem_rssi_cal/cal/step6_verify.py -c 0 --lut $F1 \
      --lut2 36,38,26,13,35,23,11,35,23,12 --result-dir $R/freq3
done

# Logs
cp logs/csem_rssi_cal_step[356]_20261202_2[1-3]*.log <the folder of the same channel>
```

LUT order in `--lut` and `--lut2`: `lut_0_atten_1`, `lut_1_atten_0/1/2`,
`lut_3_atten_0/1/2`, `lut_4_atten_0/1/2`.
