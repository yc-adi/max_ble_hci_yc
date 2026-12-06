# 15 Summary of the two boards: brd016 and brd027

Date: 2026-12-03.

| Name | Serial number | Results |
|---|---|---|
| brd016 | HUD_R1_REVC_#016 | Reports 02 to 08 and 12, and the PPT. It is called "brd2" there |
| brd027 | HUD_R1_REVC_#027 | `14_brd027_results.md` |

Same bench, same cable, same scripts and pass limits for both. All values are in LSB
of `rssi_reg` (0.5 dB per LSB) unless a unit is given.

## TL;DR

- **The CSEM method works on both boards** and gives the same factors run after run
  (within 0.5 LSB).
- **The two boards are close.** The factors differ by 0.0 to 0.8 LSB (0.4 dB at
  most). The difference is in the RF attenuator (switch) and LNA entries; the BQF1
  and BQF2 entries are the same within 0.3 LSB.
- **One LUT can serve both boards and the whole band.** Proposed default:
  **36, 38, 26, 13, 35, 23, 11, 35, 23, 12** (today 40, 36, 24, 12, 36, 24, 12, 36,
  24, 12). It is within 0.5 LSB of brd016 and 0.8 LSB of brd027.
- **Checked on brd027 with the AGC free:** the proposed default gives an RMS error of
  0.52 to 0.79 LSB on the three channels, against 0.87 to 1.00 with today's values.
  It was not run on brd016, which is off the bench.
- **Per-board calibration brings little more:** on brd027, RMS 0.56 with its own LUT
  against 0.64 with the LUT of brd016.
- **The absolute offset is not solved by the LUT.** The driver reads 9.0 to 10.4 dB
  above the level at the board, depending on board and channel.
- **Two boards are a small sample.** The proposed default should be confirmed on
  more boards with `src/verify.py`.

## 1. Factors of the two boards

Measured attenuation `k0 - k`, gain locked, mean of 5 runs.

### 1.1 Channel 19 (2440 MHz)

| Setting | LUT entry | Today | brd016 | brd027 | brd027 minus brd016 |
|---|---|---|---|---|---|
| RF attenuator (switch) code 1 | `lut_0_atten_1` | 40 | 35.27 | 35.82 | +0.55 |
| LNA code 0 | `lut_1_atten_0` | 36 | 38.37 | 39.27 | +0.90 |
| LNA code 1 | `lut_1_atten_1` | 24 | 26.31 | 27.18 | +0.87 |
| LNA code 2 | `lut_1_atten_2` | 12 | 13.53 | 14.29 | +0.76 |
| BQF1 code 0 | `lut_3_atten_0` | 36 | 34.54 | 34.74 | +0.20 |
| BQF1 code 1 | `lut_3_atten_1` | 24 | 22.79 | 23.07 | +0.28 |
| BQF1 code 2 | `lut_3_atten_2` | 12 | 11.20 | 11.51 | +0.31 |
| BQF2 code 0 | `lut_4_atten_0` | 36 | 35.05 | 35.07 | +0.02 |
| BQF2 code 1 | `lut_4_atten_1` | 24 | 23.28 | 23.31 | +0.03 |
| BQF2 code 2 | `lut_4_atten_2` | 12 | 11.58 | 11.63 | +0.05 |

Rounded: brd016 35, 38, 26, 14, 35, 23, 11, 35, 23, 12; brd027 36, 39, 27, 14, 35,
23, 12, 35, 23, 12. Four entries differ by 1.

### 1.2 Mean of the three channels (0, 19, 39)

| Setting | brd016 | brd027 | brd027 minus brd016 | Mean of the boards |
|---|---|---|---|---|
| RF attenuator (switch) code 1 | 35.49 | 36.09 | +0.60 | 35.79 |
| LNA code 0 | 37.97 | 38.76 | +0.79 | 38.37 |
| LNA code 1 | 25.95 | 26.70 | +0.75 | 26.32 |
| LNA code 2 | 13.25 | 13.80 | +0.55 | 13.53 |
| BQF1 code 0 | 34.66 | 34.74 | +0.08 | 34.70 |
| BQF1 code 1 | 22.81 | 23.05 | +0.24 | 22.93 |
| BQF1 code 2 | 11.23 | 11.51 | +0.28 | 11.37 |
| BQF2 code 0 | 35.02 | 35.04 | +0.02 | 35.03 |
| BQF2 code 1 | 23.33 | 23.30 | -0.03 | 23.32 |
| BQF2 code 2 | 11.63 | 11.65 | +0.02 | 11.64 |

### 1.3 Change across the band (highest minus lowest of the three channels)

| Stage | brd016 | brd027 |
|---|---|---|
| RF attenuator (switch) | 1.05 | 1.02 |
| LNA, 3 codes | 0.77 to 0.83 | 0.73 to 0.85 |
| BQF1, 3 codes | 0.06 to 0.19 | 0.02 to 0.22 |
| BQF2, 3 codes | 0.09 to 0.30 | 0.07 to 0.12 |

The two boards show the same pattern: the LNA entries are highest on channel 19, the
RF attenuator (switch) entry is highest on channel 0, the filter stages do not move.

## 2. Verification with the AGC free

RMS of `rssi_reg - 2 * level` around its mean, about -87 to -20 dBm, mean of 5 runs.

| Board | Channel | Today's LUT | Own LUT of channel 19 | Own LUT of that channel | LUT of brd016 |
|---|---|---|---|---|---|
| brd016 | 19 | 0.91 | 0.62 | | |
| brd016 | 39 | 0.79 | 0.62 | 0.53 | |
| brd016 | 0 | 0.87 | 0.54 | 0.52 | |
| brd027 | 19 | 0.95 | 0.56 | | 0.64 |
| brd027 | 39 | 0.80 | 0.51 | 0.53 | |
| brd027 | 0 | 0.82 | 0.50 | 0.51 | |

The brd016 values are the mean of the per-run RMS; the brd027 values are the RMS of
the mean curve of the 5 runs, which comes out about 0.05 LSB lower. The comparison
within a row is not affected.

Steps between the gain ranges of the AGC (highest minus lowest range mean), channel
19:

| Board | Today's LUT | Own LUT | LUT of brd016 |
|---|---|---|---|
| brd016 | 2.04 | 0.31 | |
| brd027 | 3.15 | 0.50 | 1.51 |

The 1.51 comes from one range, -27 to -20 dBm, where the LUT of brd016 reads 1 LSB
low on brd027.

## 3. Absolute offset

`k0` with the gain locked at maximum, and how far the driver's dBm value
(`rssi_reg / 2 - 98`) reads above the level at the board (path loss 7.9 dB).

| Channel | brd016 `k0` | brd016 offset (dB) | brd027 `k0` | brd027 offset (dB) |
|---|---|---|---|---|
| 0 (2402 MHz) | 201.09 | +10.4 | 199.70 | +9.8 |
| 19 (2440 MHz) | 200.72 | +10.3 | 199.70 | +9.8 |
| 39 (2480 MHz) | 199.01 | +9.4 | 198.21 | +9.0 |

- The offset is about 10 dB on both boards. Half of it comes from the constant in the
  driver (98 where about 108 would fit).
- brd027 reads 0.4 to 0.7 dB lower than brd016.
- Both boards read 0.7 to 1.0 dB lower on channel 39 than on channels 0 and 19.
- The path loss of 7.9 dB was assumed for brd027 and for all three frequencies. An
  error in it moves these numbers one to one.

## 4. Proposed default LUT

Made by `src/make_lut.py` from the two boards (rounded mean of the board values):

| LUT entry | Address | Setting | Today | Proposed | Error on brd016 | Error on brd027 |
|---|---|---|---|---|---|---|
| `lut_0_atten_1` | 0x1BC | RF attenuator (switch) code 1 | 40 | 36 | +0.51 | -0.28 |
| `lut_1_atten_0` | 0x1C0 | LNA code 0 | 36 | 38 | +0.03 | -0.84 |
| `lut_1_atten_1` | 0x1C1 | LNA code 1 | 24 | 26 | +0.05 | -0.70 |
| `lut_1_atten_2` | 0x1C2 | LNA code 2 | 12 | 13 | -0.25 | -0.71 |
| `lut_3_atten_0` | 0x1C4 | BQF1 code 0 | 36 | 35 | +0.34 | +0.21 |
| `lut_3_atten_1` | 0x1C5 | BQF1 code 1 | 24 | 23 | +0.19 | -0.04 |
| `lut_3_atten_2` | 0x1C6 | BQF1 code 2 | 12 | 11 | -0.23 | -0.45 |
| `lut_4_atten_0` | 0x1C8 | BQF2 code 0 | 36 | 35 | -0.02 | -0.09 |
| `lut_4_atten_1` | 0x1C9 | BQF2 code 1 | 24 | 23 | -0.33 | -0.30 |
| `lut_4_atten_2` | 0x1CA | BQF2 code 2 | 12 | 12 | +0.37 | +0.34 |

Error = proposed value minus the factor of the board (mean of the three channels).
For brd027 the factors are those of one `calibrate.py` run; they agree with section
1.2 within 0.2 LSB.

- **LNA code 2 is on the rounding edge.** The mean of the two boards is 13.48 with
  the `calibrate.py` run of brd027 and 13.53 with the bring-up runs, so it rounds to
  13 or 14. Either value is within 0.8 LSB of both boards. More boards will settle
  it.
- **Today's values are up to 4.5 LSB off** (RF attenuator (switch)) and 1 to 3 LSB
  off on the LNA entries, on both boards and in the same direction.

Check of the proposed LUT on brd027 with the AGC free (`src/verify.py`, one run):

| Channel | RMS, today's LUT | RMS, proposed LUT | Result |
|---|---|---|---|
| 0 | 0.91 | 0.56 | PASS |
| 19 | 1.00 | 0.79 | PASS |
| 39 | 0.87 | 0.52 | PASS |

**Firmware.** The driver (`rf_icytrxdm.c`) does not write these 10 registers; they
keep their reset values. To make the proposed LUT the default, the 10 writes have to
be added to the radio init. `src/data/default_lut.h` holds the table and the loop.

## 5. Conclusions

1. **The method is repeatable and portable.** Same scripts, same limits, second
   board, same quality of result.
2. **A fixed default LUT is enough for the LUT part.** Board to board (0.8 LSB) and
   across the band (1.0 LSB) the factors move less than the 2 to 4.5 LSB by which
   today's RF attenuator (switch) and LNA code 0 and 1 values are off. A per-board LUT would need storage on the board and gains
   about 0.1 LSB of RMS.
3. **The LUT only straightens the RSSI.** It removes the steps of 1 to 1.6 dB
   between the gain ranges. It does not move the reading as a whole.
4. **The 10 dB absolute offset is the larger error** for anyone who uses the RSSI as
   dBm. It needs its own decision: a new constant in the driver, and whether to
   correct per channel (1 dB across the band) or per board (0.5 dB between these
   two).

## 6. Open points

1. **Two boards only.** Run `src/calibrate.py` on more boards and `src/make_lut.py`
   again; run `src/verify.py` on boards that were not used for the LUT.
2. **brd016 is in the board table from the bring-up results**, not from a
   `calibrate.py` run. It is marked "imported" in `src/data/boards.csv`. A
   `calibrate.py` run on brd016 would replace it.
3. **The proposed LUT was not verified on brd016.**
4. **RF attenuator (switch) entry.** Measured with the gain locked on both boards
   (35.3 and 35.8 on channel 19). Not confirmed with the AGC free: I do not know that
   the AGC uses it up to -20 dBm at the CMW, the highest level used.
5. **Reading above saturation on brd027.** With the gain locked at maximum, the
   reading on channel 19 falls back from 75 to 68 or to about 50 LSB at high levels.
   brd016 stayed at 75. Not understood; it is outside the levels the calibration
   uses.
6. **Path loss.** Measured once for the cable (7.9 dB), not per frequency and not
   again for brd027.
7. **Firmware of brd027.** I used the firmware that was on the board and did not
   compare it with the build on brd016.
8. **Absolute offset**, conclusion 4.
9. **Reports 02 to 12 and the PPT still say "brd2"** for brd016.
