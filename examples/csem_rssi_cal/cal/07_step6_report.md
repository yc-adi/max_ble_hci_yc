# 07 Step 6 report: verification with the AGC free, 5 repeats

Date: 2026-12-02, 17:50 to 18:20. Board: brd2 (rev C, serial adapter `DT03OGQ4`).

## TL;DR

- Step 6 **passes in all 5 runs**: with the LUT of Step 5 the RSSI is straighter
  across the level range than with the default LUT.
- How much `rssi - 2 * level` varies over -87 to -20 dBm (RMS around its mean):
  **0.91 LSB with the default LUT, 0.62 LSB with the calibrated LUT** (0.45 and
  0.31 dB). Largest distance from the mean: 2.4 LSB against 1.9 LSB.
- The default LUT shows steps between the gain ranges of the AGC (201.2, 201.7,
  202.9, 200.8 LSB). With the calibrated LUT the four ranges agree within
  **0.3 LSB** (201.0, 200.7, 200.9, 200.9).
- **The improvement is small on this board**, because the default LUT was already
  within 1.2 dB.
- **The RF attenuator entry was not exercised.** It has the largest correction
  (-5 LSB), but the AGC did not use that setting up to -20 dBm at the CMW.
- **Found on the way:** with the AGC free, the receiver only lowers its gain. After
  a strong level it reads weak levels wrong until RX is restarted. The first two
  attempts failed for this reason (section 5).

## 1. What was tested

One thing only: with the AGC free, does the RSSI follow the level in a straighter
line with the calibrated LUT than with the default LUT. The gain is not locked.

The radio adds the LUT value of the gain setting in use back to the RSSI. If a LUT
value does not match the real attenuation, the RSSI jumps where the AGC changes the
gain. So the error

```
err = rssi - 2 * level
```

should be the same at every level.

Script: `step6_verify.py`, run 5 times with the default options.

How one run goes:

1. The script sets the CMW to an unmodulated carrier (CW) at 2440 MHz.
2. It resets the board over HCI, checks that the LUT and gain registers are at their
   init values, and starts the infinite LE RX test on channel 19. The AGC is free.
3. It reads the floor (CMW off).
4. Sweep A, default LUT: 71 levels from -90 to -20 dBm in 1 dB steps. At each level
   it sets the CMW, restarts RX (`COMMANDS` `0x13`, then `0x12`), waits 0.3 s and
   reads the RSSI 10 times.
5. It writes the 10 calibrated LUT values.
6. Sweep B, calibrated LUT: the same 71 levels.
7. It writes the 10 default LUT values back.
8. Sweep C, default LUT again: the same 71 levels. This shows how well a sweep
   repeats.
9. It restores the CMW, ends the RX test and resets the board.

One run is 213 readings and takes about 5.5 minutes.

**Why RX is restarted at every level.** With the AGC free, the receiver lowers its
gain when the level rises, but does not raise it again when the level falls. The
restart lets the AGC pick the gain for the level in front of it, as it does at the
start of a packet. See section 5.

| Item | Value |
|---|---|
| Source | R&S CMW270, GPRF generator, CW, RF1 COM, 2440 MHz (BLE channel 19) |
| CMW levels | -90 to -20 dBm in 1 dB steps (71 levels) |
| Path loss | 7.9 dB, CMW to the brd2 antenna connector |
| Level at the board | -97.9 to -27.9 dBm |
| Levels used | Where the RSSI is more than 20 LSB above the floor: from -87 or -86 dBm up (66 to 68 levels) |
| Default LUT | BQF2 12 / 24 / 36, BQF1 12 / 24 / 36, LNA 12 / 24 / 36, RF attenuator 40 |
| Calibrated LUT | BQF2 12 / 23 / 35, BQF1 11 / 23 / 35, LNA 14 / 26 / 38, RF attenuator 35 (Step 5) |
| RSSI read | Register `0x3BC` through `hds-reg`, 10 reads per level, 0.1 s apart, after 0.3 s settling |
| Firmware | Office build `build_controller_rev_c` of 2026-12-01 11:03 |

Pass criteria (my choice, not from CSEM or the requirements):

- sweeps A and C (both default LUT) differ by at most 1 LSB on average,
- the RMS of `err` around its mean is smaller with the calibrated LUT than with the
  default LUT (mean of A and C),
- with the calibrated LUT no level is further than 3 LSB from the mean.

## 2. Results

Units: **LSB** is one step of the RSSI register (1 LSB = 0.5 dB). "Offset" is the
mean of `err` over the used levels. "RMS", "largest distance" and "span" (highest
minus lowest) describe how `err` varies around the offset.

### 2.1 Per run

| Run | Time | Floor (LSB) | RMS default, A / C (LSB) | RMS calibrated, B (LSB) | Largest distance default, A / C (LSB) | Largest distance calibrated (LSB) | Span default, A / C (LSB) | Span calibrated (LSB) | A against C, mean difference (LSB) | Result |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 17:50:52 | 6.5 | 0.87 / 0.94 | 0.67 | +2.35 / +2.39 | +1.58 | 4.1 / 4.2 | 3.1 | 0.35 | PASS |
| 2 | 17:56:48 | 7.4 | 0.93 / 0.93 | 0.66 | +2.39 / +2.34 | +1.94 | 4.0 / 4.3 | 2.9 | 0.23 | PASS |
| 3 | 18:02:33 | 9.7 | 0.93 / 0.89 | 0.57 | +2.35 / +2.23 | -1.22 | 4.0 / 4.0 | 2.4 | 0.22 | PASS |
| 4 | 18:08:19 | 7.8 | 0.88 / 0.84 | 0.60 | +2.31 / +2.24 | -1.70 | 4.0 / 4.0 | 3.0 | 0.15 | PASS |
| 5 | 18:14:04 | 7.5 | 0.86 / 0.94 | 0.61 | +2.30 / +2.33 | +1.35 | 4.0 / 4.5 | 2.5 | 0.29 | PASS |
| Mean | | | 0.91 | 0.62 | | | 4.1 | 2.8 | 0.25 | |

- With the default LUT the largest distance is always at -33 or -39 dBm.
- With the calibrated LUT it is always at -85 or -80 dBm, in the noisy part near the
  floor.

Offset (mean of 5 runs): 201.67 LSB with the default LUT, 200.87 LSB with the
calibrated LUT.

### 2.2 Per level range

The calibrated LUT changes the reading by a fixed amount in each of four level
ranges. These are the ranges in which the AGC uses one gain setting. The values are
the mean of `err` over the 5 runs; "default" is the mean of sweeps A and C.

| CMW level (dBm) | Level at the board (dBm) | `err` default (LSB) | `err` calibrated (LSB) | Calibrated minus default (LSB) |
|---|---|---|---|---|
| -86 to -69 | -93.9 to -76.9 | 201.24 | 201.04 | about 0 (noisy readings) |
| -68 to -48 | -75.9 to -55.9 | 201.71 | 200.73 | -1 |
| -47 to -33 | -54.9 to -40.9 | 202.86 | 200.89 | -2 |
| -32 to -20 | -39.9 to -27.9 | 200.82 | 200.89 | 0 |
| Highest minus lowest | | 2.04 | 0.31 | |

From -66 dBm up, the difference between the two LUTs is the same in every run to
within 0.3 LSB at most levels: exactly -1, -2 or 0.

## 3. What the results show

- **The calibrated LUT removes the steps between the gain ranges.** With the default
  LUT the four ranges differ by 2.0 LSB (1 dB); the range from -47 to -33 dBm reads
  highest. With the calibrated LUT they agree within 0.3 LSB (0.15 dB).
- **The RMS goes from 0.91 to 0.62 LSB**, in every run. The largest distance from
  the mean goes from 2.4 to 1.9 LSB at most.
- **What is left is not from the LUT.** The remaining 0.6 LSB is the integer step of
  the register (the reading alternates, for example 200, 201, 201, 200 at
  consecutive levels) and the noise below about -75 dBm.
- **The sweeps repeat.** Sweeps A and C differ by 0.25 LSB on average.
- **Steps 5 and 6 agree.** The corrections seen here (-1, -2, 0 LSB) are sums of the
  Step 5 changes (-1 for the BQF entries, +2 for the LNA entries).

## 4. Things to note

1. **Small gain on this board.** The default LUT was already within 2.4 LSB
   (1.2 dB). The calibration improves the straightness by about 1 dB at most, in the
   range from -47 to -33 dBm.
2. **The RF attenuator entry is not verified.** Its correction is -5 LSB (2.5 dB),
   the largest of the 10. No level range shows a change of that size, so the AGC
   did not use the RF attenuator up to -20 dBm at the CMW (-27.9 dBm at the board).
   The scripts stop at -20 dBm, which is my limit, to be safe for the board input.
   The CMW can go to 0 dBm. Testing higher needs a decision on the safe input level.
3. **Which gain setting belongs to which range is not known.** I found no register
   that shows the gain the AGC has chosen (the gain registers read 3 with the AGC
   free). The ranges are identified only by the size of the correction. So not all
   of the 10 entries are verified one by one; only the sums that the AGC uses.
4. **The absolute offset is not corrected by the LUT.** With the conversion
   `rssi / 2 - 98` and the 7.9 dB path loss, the RSSI reads about 10.3 dB above the
   level at the board with the calibrated LUT (10.7 dB with the default). This
   needs a separate offset correction.
5. **Carrier, not packets.** The test uses a CW carrier and the infinite RX test,
   with an RX restart at each level. The RSSI of real packets is not tested.
6. **CMW network.** Runs 1 to 5 needed no retry. The first failed attempt needed 4.
7. **One channel, one board.** Channel 19, brd2.

## 5. Found on the way: the AGC does not raise the gain again

The first two attempts of this step failed all three checks. Sweep A was fine, but
sweeps B and C read 5 to 25 LSB low and noisy below about -60 dBm, with either LUT.

A diagnostic (no register written, levels from -90 to -20 dBm in 5 dB steps) showed
the cause. The values are `rssi - 2 * level` in LSB:

| Sweep | -85 dBm | -80 dBm | -75 dBm | -70 dBm | -65 dBm | -60 dBm | -50 dBm | -20 dBm |
|---|---|---|---|---|---|---|---|---|
| 1, upwards after a fresh start | 200.4 | 200.6 | 201.3 | 201.3 | 202.0 | 201.8 | 202.0 | 200.0 |
| 2, upwards again, nothing changed | 199.8 | 184.4 | 174.1 | 179.7 | 190.1 | 197.2 | 198.5 | 200.0 |
| 3, downwards from -20 dBm | 200.3 | 187.3 | 180.2 | 176.5 | 190.2 | 196.0 | 198.2 | 200.0 |
| 4, upwards after the CMW was off for 2 s | 195.6 | 191.9 | 185.8 | 184.9 | 191.2 | 195.2 | 198.0 | 200.0 |
| 5, upwards after `end_test` and `rx_test` | 202.4 | 200.6 | 201.7 | 201.3 | 202.0 | 201.9 | 202.0 | 200.0 |
| 6, upwards after an RX restart at -90 dBm | 201.7 | 201.4 | 202.1 | 201.8 | 201.6 | 201.9 | 202.0 | 200.0 |

- Once the level has been at -20 dBm, the receiver stays at reduced gain. Weak
  levels then read low, and the 10 reads of one level spread by up to 48 LSB.
- Switching the signal off does not bring the gain back.
- A new RX test, or an RX restart at a low level, does.

In the first attempt the RX restart came right after sweep A, with the CMW still at
-20 dBm, so the AGC settled for that level. The fix is the restart at every level.

This also means: **Step 2 was valid only because it swept upwards after a fresh
start.** Any AGC-free reading taken after a stronger level, without a restart, is
suspect.

## 6. Files

| File | Content |
|---|---|
| `step6_verify.py` | The script |
| `results/step6/step6_20261202_*.csv` | One file per run: per level the RSSI of the three sweeps, `err` of each, calibrated minus default, all samples; the summary of each sweep |
| `results/step6/csem_rssi_cal_step6_20261202_*.log` | The 5 run logs, with the HCI traffic |
| `results/step6/method_trials/` | The two failed attempts (17:36 with an RX restart after the LUT write, 17:42 without) and the diagnostic log (17:48) |

### Run commands

Before a run: the board is powered with the firmware loaded, the serial adapter
`DT03OGQ4` is connected, and the CMW answers at 10.20.16.7 port 5025. All commands
are run from the repo root, `/home/yc/ws/max_ble_hci_yc`.

One run with the default options:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step6_verify.py
```

The 5 runs of this report, one after the other:

```bash
for i in 1 2 3 4 5; do
    .venv/bin/python examples/csem_rssi_cal/cal/step6_verify.py
done
```

The same run with the default options written out:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step6_verify.py \
    -c 19 -n 10 --interval 0.1 --settle 0.3 --path-loss 7.9 \
    --start=-90 --stop=-20 --step 1 --level-restart \
    --lut 35,38,26,14,35,23,11,35,23,12 \
    --margin 20 --repeat-tol 1 --err-max 3
```

The order of `--lut` is `lut_0_atten_1`, `lut_1_atten_0/1/2`, `lut_3_atten_0/1/2`,
`lut_4_atten_0/1/2`.

The failed attempts (section 5, kept in `results/step6/method_trials/`):

- 17:42, no RX restart at all. This can be repeated with:

  ```bash
  .venv/bin/python examples/csem_rssi_cal/cal/step6_verify.py --no-level-restart
  ```

- 17:36, one RX restart after each LUT write and none per level. The script was
  changed after this attempt, so there is no option for it any more.
- 17:48, the diagnostic. It was a throw-away script in the session scratchpad and
  is not in the repo; its log is in `method_trials/`.

Each run writes its log to `logs/csem_rssi_cal_step6_<date>_<time>.log` (git-ignored).
The logs of the 5 runs were copied to `results/step6/` afterwards:

```bash
cp logs/csem_rssi_cal_step6_20261202_*.log examples/csem_rssi_cal/cal/results/step6/
```

A negative value needs the `=` form, for example `--start=-90`. `--help` lists all
options.

## 7. Next

Steps 1 to 6 are done. Open points, none started:

- the RF attenuator entry with the AGC free (needs a higher level, see 4.2),
- other channels and other boards,
- the absolute offset (about 10 dB),
- where the calibrated LUT is to be stored and loaded (firmware side),
- `rssi_cal.py`, the one-script version, is still not validated against these steps.
