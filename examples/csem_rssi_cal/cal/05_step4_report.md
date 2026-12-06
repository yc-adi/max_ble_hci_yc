# 05 Step 4 report: the 10 gain settings, one reading each, 5 repeats

Date: 2026-12-02, 14:56 to 15:00. Board: brd2 (rev C, serial adapter `DT03OGQ4`).

## TL;DR

- Step 4 **passes in all 5 runs**: each of the 10 gain settings lowers the RSSI by
  about its nominal amount.
- **BQF2** is within 0.5 LSB (0.25 dB) of nominal. **BQF1** is 0.7 to 1.7 LSB low.
  **LNA** is 1.8 to 2.8 LSB high. The **RF attenuator** is 4.8 LSB (2.4 dB) low:
  35.2 against the nominal 40.
- The drops repeat between runs within 1.2 LSB (0.6 dB).
- **A gain code written with the lock on is applied at once.** The reading without
  an RX restart and the reading after one differ by 1.0 LSB at most.
- These are quick single readings. The LUT values themselves come from the full
  sweeps of Step 5.

## 1. What was tested

One thing only: with the gain locked, set one stage at a time to a lower gain code
and see whether the RSSI drops by a plausible amount. The other stages stay at
maximum.

Script: `step4_gain_settings.py`, run 5 times with the default options.

How one run goes:

1. The script sets the CMW to an unmodulated carrier (CW) at 2440 MHz.
2. It resets the board over HCI, checks that the LUT and gain registers are at their
   init values, and starts the infinite LE RX test on channel 19.
3. It writes 0 to the 10 LUT entries. Otherwise the radio would add the LUT value
   back and hide the drop.
4. It locks the gain at maximum and restarts RX, as in Step 3.
5. It reads the floor (CMW off), then the RSSI at maximum gain at -76, -74 and
   -72 dBm. From these it takes `k0` = mean of `rssi - 2 * level`.
6. For each of the 10 settings: it writes the gain code, sets the CMW level, reads
   the RSSI (10 reads), restarts RX, reads again, and sets the stage back to
   maximum.
7. It reads the three reference levels again, to see whether anything drifted.
8. It restores the LUT and gain registers and the CMW, ends the RX test and resets
   the board.

**Why the CMW level is not the same for every setting.** With the gain locked, the
usable RSSI range is only from about floor + 20 to 64 LSB (Step 3), which is about
36 LSB. The largest drop is about 39 LSB. A reading at maximum gain and a reading
with the largest attenuation do not both fit at one level. So the script raises the
CMW level for each setting by the nominal attenuation. Every reading then lands near
the same RSSI (46 LSB), in the middle of the usable range. The drop is:

```
drop = (2 * level + k0) - rssi
```

`2 * level + k0` is what maximum gain would read at that level, from the model
checked in Step 3.

| Item | Value |
|---|---|
| Source | R&S CMW270, GPRF generator, CW, RF1 COM, 2440 MHz (BLE channel 19) |
| CMW levels | About -72 dBm (nominal 12), -66 dBm (24), -60 dBm (36), -58 dBm (40); they move by up to 0.6 dB with the `k0` of the run |
| Path loss | 7.9 dB, CMW to the brd2 antenna connector |
| RSSI read | Register `0x3BC` through `hds-reg`, 10 reads per reading, 0.1 s apart, after 0.3 s settling |
| Firmware | Office build `build_controller_rev_c` of 2026-12-01 11:03 |

Pass criteria (my choice, not from CSEM or the requirements):

- for each setting, the reading after the RX restart is inside the usable range, and
  the drop is within 8 LSB (4 dB) of the nominal value,
- `k0` at the end of the run is within 2 LSB of `k0` at the start.

## 2. Results

Units: **LSB** is one step of the RSSI register (1 LSB = 0.5 dB). Readings are the
mean of 10 integer reads.

### 2.1 Drop per setting

| Setting | LUT entry | CMW level (dBm) | Nominal (LSB) | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean (LSB) | Spread of the 5 runs (LSB) | Mean minus nominal (LSB) | Mean (dB) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BQF2 code 2 | `lut_4_atten_2` | -72 | 12 | 11.4 | 11.0 | 12.2 | 12.0 | 11.9 | 11.7 | 1.2 | -0.3 | 5.8 |
| BQF2 code 1 | `lut_4_atten_1` | -66 | 24 | 23.2 | 23.0 | 24.0 | 23.3 | 23.9 | 23.5 | 1.0 | -0.5 | 11.7 |
| BQF2 code 0 | `lut_4_atten_0` | -60 | 36 | 35.8 | 35.0 | 36.0 | 35.7 | 36.1 | 35.7 | 1.1 | -0.3 | 17.9 |
| BQF1 code 2 | `lut_3_atten_2` | -72 | 12 | 11.2 | 10.8 | 11.4 | 11.1 | 11.9 | 11.3 | 1.1 | -0.7 | 5.6 |
| BQF1 code 1 | `lut_3_atten_1` | -66 | 24 | 22.2 | 22.6 | 22.8 | 22.7 | 23.1 | 22.7 | 0.9 | -1.3 | 11.3 |
| BQF1 code 0 | `lut_3_atten_0` | -60 | 36 | 34.4 | 34.0 | 34.4 | 33.9 | 34.9 | 34.3 | 1.0 | -1.7 | 17.2 |
| LNA code 2 | `lut_1_atten_2` | -72 | 12 | 13.8 | 13.4 | 14.4 | 13.8 | 13.5 | 13.8 | 1.0 | +1.8 | 6.9 |
| LNA code 1 | `lut_1_atten_1` | -66 | 24 | 26.6 | 26.6 | 26.6 | 26.9 | 26.7 | 26.7 | 0.3 | +2.7 | 13.3 |
| LNA code 0 | `lut_1_atten_0` | -60 | 36 | 38.8 | 38.6 | 38.8 | 38.8 | 39.2 | 38.8 | 0.6 | +2.8 | 19.4 |
| RF attenuator code 1 | `lut_0_atten_1` | -58 | 40 | 34.7 | 34.9 | 35.3 | 35.5 | 35.5 | 35.2 | 0.8 | -4.8 | 17.6 |

The run columns are the drop in LSB. All 50 readings were inside the usable range
(42.9 to 51.3 LSB), and all 50 drops are within the 8 LSB tolerance.

### 2.2 Per run

| Run | Time | Floor (LSB) | `k0` at the start (LSB) | `k0` at the end (LSB) | Change (LSB) | Largest difference without / after RX restart (LSB) | Result |
|---|---|---|---|---|---|---|---|
| 1 | 14:56:54 | 6.2 | 202.20 | 202.23 | +0.03 | -0.8 | PASS |
| 2 | 14:57:57 | 5.9 | 202.00 | 202.23 | +0.23 | -0.6 | PASS |
| 3 | 14:58:42 | 7.6 | 202.40 | 202.37 | -0.03 | +0.6 | PASS |
| 4 | 14:59:26 | 1.9 | 200.90 | 201.23 | +0.33 | +0.9 | PASS |
| 5 | 15:00:11 | 4.3 | 201.07 | 201.13 | +0.07 | +1.0 | PASS |

## 3. What the results show

- **All 10 settings act on the receiver**, each by an amount close to its nominal
  value. The steps within a stage are regular: about 11.7 LSB per code for BQF2,
  11.4 for BQF1 and 13 for the LNA.
- **The stages differ from nominal in a consistent way.** BQF2 is on the nominal
  values. BQF1 attenuates a little less than nominal, the LNA a little more. The
  largest difference is the RF attenuator: 17.6 dB against the nominal 20 dB.
- **This is the error a calibration removes.** With the default LUT, the RSSI would
  be 2.4 dB too high whenever the AGC uses the RF attenuator, and up to 1.4 dB too
  low with the LNA at code 0. These numbers are from single readings; Step 5 gives
  the proper values.
- **Gain codes are applied without an RX restart**, once the lock is on. In all 50
  cases the reading before and after the restart agree within 1.0 LSB, which is the
  noise of a reading. So the restart is needed for the lock (Step 3), not for each
  gain code.
- **Nothing drifted during a run.** `k0` changed by 0.33 LSB at most between the
  start and the end.

## 4. Things to note

1. **`k0` here is 200.9 to 202.4, in Step 3 it was 202.08 to 202.40.** Here it comes
   from 3 readings, in Step 3 from 9. Runs 4 and 5 are about 1 LSB lower than runs 1
   to 3. Since the drop is computed from the `k0` of the same run, an error in `k0`
   goes straight into all 10 drops of that run. The spread of 1 LSB between runs in
   table 2.1 is mostly this.
2. **RF attenuator encoding.** Code 1 is used, as in the CSEM script. An earlier
   diagnostic showed that codes 1 and 3 attenuate and codes 0 and 2 do not, so bit 0
   is the switch. This step did not test the other codes again.
3. **The RF attenuator reading sits higher in the range** (50.4 to 51.3 LSB, the
   others 43 to 48), because its drop is 5 LSB smaller than nominal and the level
   was set for the nominal drop. It is still inside the usable range.
4. **One reading per setting.** No sweep, no slope check. A reading could be off
   without this step noticing, as long as it stays within 4 dB of nominal.
5. **CMW network.** Run 1 needed one retry to reach the CMW.
6. **One channel, one board.** Channel 19, brd2.

## 5. Files

| File | Content |
|---|---|
| `step4_gain_settings.py` | The script |
| `results/step4/step4_20261202_*.csv` | One file per run: per setting the CMW level, the reading without and after the restart, the drop, the nominal value and all samples; floor and `k0` at the end |
| `results/step4/csem_rssi_cal_step4_20261202_*.log` | The 5 run logs, with the HCI traffic |

### Run commands

Before a run: the board is powered with the firmware loaded, the serial adapter
`DT03OGQ4` is connected, and the CMW answers at 10.20.16.7 port 5025. All commands
are run from the repo root, `/home/yc/ws/max_ble_hci_yc`.

One run with the default options:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step4_gain_settings.py
```

The 5 runs of this report, one after the other:

```bash
for i in 1 2 3 4 5; do
    .venv/bin/python examples/csem_rssi_cal/cal/step4_gain_settings.py
done
```

The same run with the default options written out:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step4_gain_settings.py \
    -c 19 -n 10 --interval 0.1 --settle 0.3 --path-loss 7.9 \
    --ref-levels=-76,-74,-72 --target-rssi 46 --tolerance 8 \
    --margin 20 --rssi-max 64 --ref-tol 2
```

Each run writes its log to `logs/csem_rssi_cal_step4_<date>_<time>.log` (git-ignored).
The logs of the 5 runs were copied to `results/step4/` afterwards:

```bash
cp logs/csem_rssi_cal_step4_20261202_*.log examples/csem_rssi_cal/cal/results/step4/
```

A negative value needs the `=` form, for example `--start=-90`. `--help` lists all
options.

## 6. Next

Step 4 is done. Step 5 (proposed, not started): the 10 LUT values from full level
sweeps, the CSEM method (`k0 - k` for each setting).
