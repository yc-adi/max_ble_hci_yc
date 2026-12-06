# 04 Step 3 report: gain lock at maximum gain and `k0`, 5 repeats

Date: 2026-12-02, 14:41 to 14:46. Board: brd2 (rev C, serial adapter `DT03OGQ4`).

## TL;DR

- Step 3 **passes in all 5 runs**: the gain lock works, and it gives a stable `k0`.
- **`k0` = 202.08 to 202.40 LSB** at the CMW (mean 202.21). The 5 runs differ by
  0.32 LSB, which is 0.16 dB.
- **The lock takes effect only after an RX restart.** At -40 dBm the RSSI stays at
  124 after the lock is written, and drops to 75 after the restart, in all 5 runs.
- With the gain locked the receiver **saturates at an RSSI of about 75 to 79**. The
  straight part ends near an RSSI of 62.
- **The CSEM upper limit of 80 does not work on this board.** The RSSI never goes
  above 80, so the CSEM sweep would not stop and would give `k0` = 181.9, which is
  20 LSB (10 dB) wrong. The window used here ends at 64.

## 1. What was tested

One thing only: lock the gain at maximum and measure the constant `k0` of
`rssi = 2 * level + k0`. The LUT is not changed, and no gain code other than the
maximum is used.

Script: `step3_gain_lock.py`, run 5 times with the default options.

How one run goes:

1. The script sets the CMW to an unmodulated carrier (CW) at 2440 MHz.
2. It resets the board over HCI, checks that the LUT and gain registers are at their
   init values, and starts the infinite LE RX test on channel 19.
3. Probe at -40 dBm at the CMW, for information: it reads the RSSI with the AGC free,
   then writes the gain lock and reads again, then restarts RX (`COMMANDS` = `0x13`,
   then `0x12`) and reads a third time.
4. It reads the RSSI with the CMW off. The mean of 10 reads is the floor.
5. It steps the CMW from -100 to -30 dBm in 2 dB steps (36 levels). At each level it
   waits 0.3 s and takes the mean of 10 RSSI reads.
6. It takes the points in the window (RSSI more than 20 LSB above the floor, and at
   most 64) and computes `k0` = mean of `rssi - 2 * level`, and the slope of a line
   through them.
7. It writes the gain registers back to their old values, switches the CMW off, ends
   the RX test and resets the board.

| Item | Value |
|---|---|
| Source | R&S CMW270, GPRF generator, CW, RF1 COM |
| Frequency | 2440 MHz (BLE channel 19) |
| CMW levels | -100 to -30 dBm in 2 dB steps (the CSEM step) |
| Path loss | 7.9 dB, CMW to the brd2 antenna connector |
| Gain lock | `0x1CC` = 1 (lock), `0x1CF` = 1 (LNA2), `0x1D0` = 0 (RF attenuator off), `0x1D1` = `0x1D2` = `0x1D3` = 3 (LNA, BQF1, BQF2 at maximum) |
| RSSI read | Register `0x3BC` through `hds-reg`, 10 reads per level, 0.1 s apart, after 0.3 s settling |
| Firmware | Office build `build_controller_rev_c` of 2026-12-01 11:03 |

Pass criteria (my choice, not from CSEM or the requirements):

- the lock is in effect: the RSSI changes by at most 4 LSB over the top 10 dB of the
  sweep (-40 to -30 dBm), where the AGC-free receiver of Step 2 rose by 20 LSB,
- at least 5 points are in the window,
- the slope over the window is between 1.8 and 2.2 LSB per dB.

## 2. Results

Units: **LSB** is one step of the RSSI register (1 LSB = 0.5 dB). Readings are the
mean of 10 integer reads. `k0` is in LSB too.

### 2.1 Per run

| Run | Time | Floor (LSB) | Points in the window | Window levels (dBm at the CMW) | Slope (LSB per dB) | `k0` at the CMW (LSB) | `k0` at the board (LSB) | RSSI at the top, -40 to -30 dBm (LSB) | Result |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 14:41:49 | 6.3 | 9 | -86 to -70 | 2.023 | 202.08 | 217.88 | 74.7, changes by 1.0 | PASS |
| 2 | 14:42:50 | 8.7 | 9 | -86 to -70 | 1.973 | 202.36 | 218.16 | 74.6, changes by 1.3 | PASS |
| 3 | 14:43:52 | 6.6 | 9 | -86 to -70 | 2.072 | 202.09 | 217.89 | 74.7, changes by 0.8 | PASS |
| 4 | 14:44:53 | 8.0 | 9 | -86 to -70 | 2.018 | 202.12 | 217.92 | 74.8, changes by 0.8 | PASS |
| 5 | 14:45:54 | 9.2 | 9 | -86 to -70 | 1.947 | 202.40 | 218.20 | 74.8, changes by 0.6 | PASS |

`k0` over the 5 runs: mean 202.21, lowest 202.08, highest 202.40, spread 0.32 LSB
(0.16 dB).

"`k0` at the board" is `k0` + 2 x 7.9, because the board receives 7.9 dB less than
the CMW level.

### 2.2 The lock needs an RX restart (probe at -40 dBm at the CMW)

| Run | AGC free (LSB) | Lock written, no restart (LSB) | After the RX restart (LSB) |
|---|---|---|---|
| 1 to 5 | 124.0 | 124.0 | 75.0 |

The three readings are the same in every run. Writing the lock registers changes
nothing by itself. After the restart the receiver is at maximum gain and saturated.

### 2.3 Per level, mean of the 5 runs

| CMW level (dBm) | Level at the board (dBm) | RSSI mean of 5 runs (LSB) | Run means (LSB) | Single reads (LSB) | In the window | RSSI minus 2 x level |
|---|---|---|---|---|---|---|
| off | off | 7.8 | 6.3 to 9.2 | 0 to 18 | no | |
| -100 | -107.9 | 10.4 | 4.5 to 14.4 | 0 to 22 | no | 210.4 |
| -98 | -105.9 | 9.6 | 7.5 to 10.8 | 0 to 21 | no | 205.6 |
| -96 | -103.9 | 12.2 | 9.5 to 14.4 | 0 to 25 | no | 204.2 |
| -94 | -101.9 | 14.6 | 11.6 to 17.9 | 0 to 25 | no | 202.6 |
| -92 | -99.9 | 18.3 | 16.1 to 21.4 | 4 to 30 | no | 202.3 |
| -90 | -97.9 | 23.7 | 21.6 to 27.1 | 9 to 34 | no | 203.7 |
| -88 | -95.9 | 25.5 | 24.8 to 26.4 | 18 to 31 | no | 201.5 |
| -86 | -93.9 | 30.3 | 29.5 to 32.0 | 24 to 36 | yes | 202.3 |
| -84 | -91.9 | 34.2 | 33.2 to 34.6 | 30 to 39 | yes | 202.2 |
| -82 | -89.9 | 37.6 | 36.4 to 39.1 | 33 to 42 | yes | 201.6 |
| -80 | -87.9 | 42.4 | 41.9 to 42.9 | 39 to 45 | yes | 202.4 |
| -78 | -85.9 | 46.3 | 45.9 to 46.9 | 43 to 49 | yes | 202.3 |
| -76 | -83.9 | 50.4 | 50.0 to 50.8 | 48 to 52 | yes | 202.4 |
| -74 | -81.9 | 54.4 | 54.2 to 54.5 | 52 to 55 | yes | 202.4 |
| -72 | -79.9 | 58.0 | 57.7 to 58.3 | 57 to 60 | yes | 202.0 |
| -70 | -77.9 | 62.2 | 62.0 to 62.8 | 61 to 63 | yes | 202.2 |
| -68 | -75.9 | 65.8 | 65.6 to 66.0 | 64 to 66 | no | 201.8 |
| -66 | -73.9 | 69.0 | 68.8 to 69.1 | 67 to 70 | no | 201.0 |
| -64 | -71.9 | 72.0 | 72.0 to 72.0 | 72 | no | 200.0 |
| -62 | -69.9 | 75.3 | 75.0 to 75.5 | 75 to 76 | no | 199.3 |
| -60 | -67.9 | 78.8 | 78.6 to 79.0 | 78 to 79 | no | 198.8 |
| -58 | -65.9 | 79.0 | 78.8 to 79.3 | 78 to 81 | no | 195.0 |
| -56 | -63.9 | 76.8 | 76.6 to 77.0 | 76 to 78 | no | 188.8 |
| -54 | -61.9 | 78.0 | 77.8 to 78.2 | 75 to 79 | no | 186.0 |
| -52 | -59.9 | 75.4 | 75.2 to 75.7 | 75 to 76 | no | 179.4 |
| -50 | -57.9 | 75.6 | 75.6 to 75.7 | 75 to 76 | no | 175.6 |
| -46 | -53.9 | 75.4 | 75.3 to 75.6 | 75 to 76 | no | 167.4 |
| -40 | -47.9 | 75.0 | 75.0 to 75.1 | 75 to 76 | no | 155.0 |
| -34 | -41.9 | 74.8 | 74.3 to 75.0 | 73 to 76 | no | 142.8 |
| -30 | -37.9 | 74.1 | 73.8 to 74.4 | 73 to 75 | no | 134.1 |

Some levels between -50 and -30 dBm are left out of this table; they all read 74.6 to
75.5. Every level is in the CSV files.

The last column is what `k0` averages. It is constant (201.6 to 202.4) inside the
window, which is what the model `rssi = 2 * level + k0` needs.

## 3. What the results show

- **The gain lock works.** From -52 dBm up the RSSI stays at about 75 whatever the
  level, because the AGC can no longer lower the gain. In Step 2, with the AGC free,
  the RSSI rose to 143 at -30 dBm.
- **`k0` is stable.** 5 runs, each with a board reset, agree within 0.32 LSB.
- **The straight part is short.** It runs from about -86 to -70 dBm at the CMW (RSSI
  30 to 62), which is 16 dB or 9 points at 2 dB steps. Below it the signal is too
  close to the floor. Above it the curve bends: the last column falls from 202.2 at
  -70 dBm to 201.0 at -66 dBm and 198.8 at -60 dBm.
- **Saturation is not flat at first.** The RSSI peaks at 79.0 at -58 dBm, dips to 76.8
  at -56 dBm, goes to 78.0 at -54 dBm, then settles at about 75. This repeats in all
  5 runs. I have no explanation for the dip.

## 4. Things to note

1. **The CSEM limit `RSSI_MAX` = 80 fails here.** The CSEM script stops a sweep at the
   first point above 80 and keeps every point up to there. On this board the RSSI
   never passes 80 with the gain at maximum, so all the saturated points would be
   kept. The script logs that case for comparison: `k0` = 181.85 to 181.95 with a
   slope of 0.71 to 0.72, against 202.2 and 2.0 with the limit at 64. The limit has
   to be below the saturation level. 64 keeps 9 points; it is my choice from this
   data.
2. **The lock needs an RX restart, gain codes after it may not.** Section 2.2 shows
   the restart is needed for the lock. Whether a gain code written later, with the
   lock already on, is applied without a restart is Step 4. An earlier trial
   suggested yes.
3. **Saturation level differs from the trial this morning.** The trial at 13:19
   (`07_cmw_trial.py`, 5 dB steps) read 84 to 85 at the top; now it is 75 to 79. The
   straight part agrees (for example 69.0 at -65 or -66 dBm in both). The board was
   re-cabled in between. I did not look for the cause.
4. **Slope per run is 1.95 to 2.07.** With 9 points and noisy low points, the slope
   of one run moves by about 0.1. `k0` does not depend on the fitted slope: it
   assumes exactly 2, as the CSEM script does.
5. **First run at 14:40 not in the tables.** It had the probe at -70 dBm, where the
   free AGC already uses maximum gain, so the three probe readings were the same
   (63.0, 63.3, 62.2) and showed nothing. I moved the probe to -40 dBm and ran the 5
   runs above. That first run also passed, with `k0` = 202.44 from 10 points. Its
   files are in `results/step3/first_run_probe_at_-70/`.
6. **CMW network.** The first run needed one retry; the 5 runs needed none.
7. **One channel, one board.** Channel 19, brd2.

## 5. Files

| File | Content |
|---|---|
| `step3_gain_lock.py` | The script |
| `results/step3/step3_20261202_14*.csv` | One file per run: every level with mean, lowest and highest read, window flag, `rssi - 2 * level`, all samples; summary lines at the end |
| `results/step3/csem_rssi_cal_step3_20261202_14*.log` | The 5 run logs, with the HCI traffic |
| `results/step3/first_run_probe_at_-70/` | The first run (note 5) |

### Run commands

Before a run: the board is powered with the firmware loaded, the serial adapter
`DT03OGQ4` is connected, and the CMW answers at 10.20.16.7 port 5025. All commands
are run from the repo root, `/home/yc/ws/max_ble_hci_yc`.

One run with the default options:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step3_gain_lock.py
```

The 5 runs of this report, one after the other:

```bash
for i in 1 2 3 4 5; do
    .venv/bin/python examples/csem_rssi_cal/cal/step3_gain_lock.py
done
```

The same run with the default options written out:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step3_gain_lock.py \
    -c 19 -n 10 --interval 0.1 --settle 0.3 --path-loss 7.9 \
    --start=-100 --stop=-30 --step 2 --probe-level=-40 \
    --margin 20 --rssi-max 64 --min-points 5 --slope-min 1.8 --slope-max 2.2 \
    --flat-span 10 --flat-tol 4
```

The first run at 14:40 (note 5, kept in `results/step3/first_run_probe_at_-70/`) had
the probe at -70 dBm, which was the default at that time:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step3_gain_lock.py --probe-level=-70
```

Each run writes its log to `logs/csem_rssi_cal_step3_<date>_<time>.log` (git-ignored).
The logs of the 5 runs were copied to `results/step3/` afterwards:

```bash
cp logs/csem_rssi_cal_step3_20261202_*.log examples/csem_rssi_cal/cal/results/step3/
```

A negative value needs the `=` form, for example `--start=-90`. `--help` lists all
options.

## 6. Next

Step 3 is done. Step 4 (proposed, not started): with the gain locked, set each of the
10 gain settings in turn at one fixed level, and check that each changes the RSSI by
a plausible amount.

## 7. Q&A

### Q1. Why do we need to test at maximum gain?

Because maximum gain is the reference that every one of the 10 LUT values is measured
against, so it has to be measured first and on its own.

**What a LUT value is**

Each LUT entry says "this gain setting attenuates the signal by this much, compared
with maximum gain". The register map defines it that way: "attenuation ... compared to
the maximum gain". The calibration measures it as a difference:

```
LUT value = k0 - k
```

- `k0` is the constant of `rssi = 2 * level + k0` with every stage at maximum gain.
- `k` is the same constant with one stage set to a lower gain code.

So `k0` appears in all 10 values. An error in `k0` goes into every LUT entry.

**Why maximum gain and not another setting**

- **It has no LUT entry.** Gain code 3 (maximum) is the 0 dB point by definition, so
  the RSSI at maximum gain does not depend on the LUT at all. That makes it a clean
  reference.
- **It is the state for weak signals.** The AGC only lowers the gain for strong
  signals. For weak ones the receiver runs at maximum gain, so `k0` is also what sets
  the absolute RSSI offset there.
- **It is what the CSEM script does.** Its first measurement is `k0 = RSSI_SWEEP()` at
  maximum gain, before any of the 10 settings.

**Why the gain has to be locked**

With the AGC free, the radio changes the gain by itself as the level rises, and adds
the LUT values back to the RSSI. We would then be measuring the result of the LUT,
not the gain stages. Locking the gain stops the AGC, so one known setting stays in
place for the whole sweep.

**Why this is a step of its own**

Step 3 proves two things the later steps depend on: that the lock really holds the
gain (it needs the RX restart), and that `k0` repeats (0.32 LSB over 5 runs). If
either failed, the 10 differences in Steps 4 and 5 would mean nothing.
