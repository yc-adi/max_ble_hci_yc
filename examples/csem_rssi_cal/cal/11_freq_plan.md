# 11 Plan: calibration at three frequencies

Date: 2026-12-02. Board: brd2 (rev C). Follows Steps 1 to 6 (`02` to `07`), which
were all done on channel 19.

## 1. Questions to answer

1. **If we calibrate at different frequencies, do we get close calibration factors?**
2. **If we use the calibration factors from f1, do they work at f2 and f3, and how
   good is the result?**

## 2. Frequencies

| Name | BLE RF channel | Frequency | Why |
|---|---|---|---|
| f1 | 19 | 2440 MHz | Middle of the band; the channel of Steps 1 to 6 |
| f2 | 39 | 2480 MHz | Top edge, 40 MHz from f1 |
| f3 | 0 | 2402 MHz | Bottom edge, 38 MHz from f1 |

The band edges are the largest distance from f1, so a change with frequency shows
most there. The RF attenuator and the LNA work at RF and can change with frequency.
BQF1 and BQF2 work at baseband and should not; they are a consistency check.

## 3. Decisions taken (2026-12-02)

- f2 = channel 39 and f3 = channel 0 are agreed.
- The input level is **not** raised. The highest CMW level stays at -20 dBm
  (-27.9 dBm at the board).
- There is no target accuracy yet. I judge against **1 LSB (0.5 dB)**, the
  resolution of the LUT, and against the run-to-run repeatability of 0.5 LSB seen in
  Step 5. This yardstick is my choice.
- Path loss 7.9 dB at all three frequencies. It cancels in the LUT values. It does
  enter the absolute offset `k0`.
- Board brd2 only.

## 4. Tests

### Part A: saturation check at f2 and f3 (Step 3 script, 1 run each)

One thing: is the receiver, with the gain locked at maximum, still straight up to
RSSI 64 at the new frequency? The window limit of 64 was chosen from channel 19.

- `step3_gain_lock.py -c 39` and `-c 0`, default options.
- Pass: the Step 3 criteria (flat top, at least 5 points in the window, slope 1.8 to
  2.2 LSB per dB).
- If the saturation level is clearly lower than 75, the window limit has to be
  lowered before Part B.

### Part B: the 10 LUT values at f1, f2, f3 (Step 5 script, 5 runs each)

Answers question 1.

- `step5_lut_sweeps.py -c 19`, `-c 39`, `-c 0`, default options.
- The runs are **interleaved**: f1, f2, f3, f1, f2, f3, and so on, 15 runs in all.
  `k0` moved by 0.6 dB during the afternoon; interleaving keeps such a drift from
  looking like a frequency effect.
- f1 is measured again, so that all three sets come from the same session.
- Each run must pass the Step 5 criteria.
- Per frequency: the measured attenuation `k0 - k` of each setting (mean of 5 runs),
  the spread of the 5 runs, and the rounded LUT value.
- Comparison: f2 minus f1 and f3 minus f1 for each of the 10 settings.

Answer to question 1:

- "close" if every difference is at most 1 LSB,
- reported next to the run-to-run spread, so a difference can be told from noise.

By-product: `k0` at the three frequencies, which is how the absolute offset changes
across the band (with the path loss taken as flat).

### Part C: verification at f2 and f3 with three LUTs (Step 6 script, 5 runs each)

Answers question 2.

- `step6_verify.py -c 39` and `-c 0`, with four sweeps per run instead of three:
  1. default LUT,
  2. LUT of f1 (measured in Part B),
  3. LUT of the same frequency (measured in Part B),
  4. default LUT again, to see how well a sweep repeats.
- The script gets a second LUT option for this (`--lut2`). Without it, it behaves as
  before.
- AGC free, RX restarted at every level, -90 to -20 dBm in 1 dB steps, as in Step 6.
- The runs are interleaved: f2, f3, f2, f3, and so on, 10 runs in all.
- Per sweep: RMS of `rssi - 2 * level` around its mean, largest distance from the
  mean, and the mean per AGC gain range.

Answer to question 2:

- the f1 LUT "works" at f2 (f3) if its RMS is smaller than with the default LUT, and
  within 0.2 LSB of the RMS with the own-frequency LUT,
- "performance" is reported as the RMS and the highest minus lowest of the gain-range
  means, for the three LUTs side by side.

In addition, without the AGC: the error made by using the f1 value at f2 (f3) is the
difference of the two measured attenuations from Part B. This covers all 10 entries.

## 5. Known limits

1. **The RF attenuator entry is not exercised in Part C.** The AGC does not use it up
   to -20 dBm at the CMW, and the level is not raised. For this entry question 2 is
   answered only through the Part B numbers.
2. **Which gain setting the AGC uses in which level range is not known** (no readback
   found). Part C checks the combinations the AGC uses, not each entry.
3. **One board.** Whether another board gives the same factors is not covered.
4. **Carrier, not packets**, as in Steps 1 to 6.

## 6. Output

| Folder | Content |
|---|---|
| `results/freq1_repeat/` | Channel 19: Step 5 files of the 5 runs of Part B |
| `results/freq2/` | Channel 39: Step 3 (Part A), Step 5 (Part B), Step 6 (Part C), CSV files and logs |
| `results/freq3/` | Channel 0: the same |

Report: `12_freq_report.md`. After that, `09_ppt_outline_plan.md` and the PPT are
updated with the new results.

## 7. Time

| Part | Runs | Time |
|---|---|---|
| A | 2 | about 3 minutes |
| B | 15 | about 70 minutes |
| C | 10 | about 80 minutes |
