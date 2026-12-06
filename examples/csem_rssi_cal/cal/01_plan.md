# 01 Plan: RSSI gain-step calibration script (HUDSON-1052)

Date: 2026-12-02. Status: plan written before the code. Section 9 records what was
built and the first run.

## TL;DR

- `rssi_cal.py` runs the CSEM calibration (`gf22_rssi_steps_cw_v2.py`) on one Granite
  board: it measures `k0` and the 10 attenuation LUT values, verifies them with the
  AGC free, and saves everything, raw data included.
- The CMW270 is the CW source. The board is reached over HCI with the `0xFC80` debug
  command (`hds-reg`, APB window). No J-Link and no CSEM packages are needed.
- `analyze.py` reads the result files of several runs and boards and gives the
  statistics for the decision "one default LUT for all devices, or not".
- The purpose is **characterization** (Phases 2 and 3 of the development plan), not a
  production test.

## 1. Background

Earlier notes, all in `/home/yc/zephyrproject/yc/tasks/csem_cal/`:

| Note | Used here for |
|---|---|
| `01_script_analysis.md` | The CSEM algorithm, and its weak points (section 6) |
| `02_jira_HUDSON-1052.md` | Requirements R1 to R8 and the 4 phases |
| `04_from_CSEM_to_CEVA.md` | Register addresses, APB window, script step to CEVA step |
| `05_equipment_control.md` | CMW control |
| `07_measure_path_loss_once.md` | Path loss and the level at the board |
| `08_calibration_factors_detail.md` | What the 10 values are and how the radio uses them |
| `cmw/01_trial.md` | Trial of 2026-12-02: every building block works on the bench |

What the trial showed (`../07_cmw_trial.py`), and what this plan relies on:

- The CMW takes CW mode, frequency, level and output on/off over a raw SCPI socket.
- With brd2 in the infinite LE RX test, the RSSI register follows the CMW level at
  2.02 LSB/dB with the AGC free.
- Gain lock, gain codes and LUT entries written through `hds-reg` are applied at
  once. No RX restart is needed.
- With the gain locked at maximum the RSSI saturates at about 85. The curve is
  straight up to an RSSI of about 61 and already 1.6 LSB low at 69.

## 2. Scope

In scope:

- All 10 LUT entries and `k0`, on one channel per run (R2.2, R2.3).
- The fixes the CSEM script needs (R6.4): no crash on an empty window, range check,
  slope check, raw data saved.
- Verification with the AGC free: CSEM default LUT against the calibrated LUT
  (Phase 2, step 3).
- Statistics over runs and boards (R3.1, R3.3), in a second script.

Not in scope:

- Firmware changes. Applying a LUT in `rf_init()` is Phase 4.
- Storing values on the device. The script restores the LUT registers at the end.
- Production test time. A run takes a few minutes.
- Temperature and supply sweeps. The script takes one channel per run; conditions
  are set outside it and recorded with `--note`.

## 3. Setup

```
CMW270 RF1 COM --> cable (+ attenuator) --> board RF connector, in the isolation box
host PC --> LAN --> CMW (10.20.16.7, SCPI socket port 5025)
host PC --> UART --> board (HCI, 921600 baud, flow control, 2 stop bits)
```

- Firmware: controller build with the ADI debug command `0xFC80` (`adi-ceva` branch
  `csem_rssi_cal`).
- The board stays in the **infinite LE RX test** during the run (`0xFC77`, then
  `rx_test`). The CEVA link layer keeps the receiver on, and the script changes the
  radio registers under it. The trial showed this works.
- Alternative not used: link layer idle and RX started with `COMMANDS = 0x12`
  (`04` section 4.2, `../06_e3_idle_sequence.py`). It has not been run.
- Register access: `hds-reg` only, at `0xC004C000 + 4 * CSEM address`. `hds-em`
  times out while the receiver is on.
- Path loss: measured once per cable set (`07`) and given as `--path-loss`. It does
  not change the LUT values. It changes `k0` and the verification offset.

## 4. Algorithm

### 4.1 One sweep (CSEM `RSSI_SWEEP`)

Model: `rssi = 2 * P + k`, RSSI in 0.5 dB units, `P` in dBm.

1. CMW output off. `floor` = mean of `n-floor` RSSI reads.
2. CMW output on. Step the level up from the start level in `step` dB.
3. At each level: wait `settle`, read the RSSI `n` times, take the mean.
4. Stop when the mean is above `rssi-max`, or at `--max-level`.
5. Keep a point if `floor + margin < mean <= rssi-max`.
6. `k` = mean of `mean - 2 * P` over the kept points.

Changes against the CSEM script:

| Item | CSEM | Here | Why |
|---|---|---|---|
| `rssi-max` | 80 | 64 | The curve bends above about 61 (trial data). The option can set it back to 80 |
| Too few points | `round(nan)` crashes | The entry is marked failed, the run goes on | R6.4 |
| Slope | Assumed 2 | Fitted over the kept points, must be 1.7 to 2.3 | R6.4 |
| Start level | -100 dBm every time | -100 for `k0`; later sweeps start 6 dB below the first kept point of `k0` | Less attenuation never moves the window down, so the low points are wasted time |
| Raw data | Not kept | Every level, every RSSI sample | R6.4 |
| Top level | 0 dBm | `--max-level`, default -20 dBm | Enough for 20 dB of attenuation, and safe for the board |

### 4.2 The calibration

1. Reset the board, start the infinite RX test on the channel.
2. Save the 10 LUT entries and the 6 gain registers. Clear the 10 LUT entries to 0.
3. Lock the gain at maximum: lock = 1, LNA2 = 1, RF att = 0, LNA = BQF1 = BQF2 = 3.
4. `k0` = sweep at maximum gain.
5. For each of the 10 settings: set one gain code, sweep, `value = round(k0 - k)`,
   set the stage back to maximum.

| Order | Stage, code | Gain register | LUT entry | CSEM address | Nominal |
|---|---|---|---|---|---|
| 1 to 3 | BQF2, 2 / 1 / 0 | `0x1D3` | `lut_4_atten_2/1/0` | `0x1CA` / `0x1C9` / `0x1C8` | 12 / 24 / 36 |
| 4 to 6 | BQF1, 2 / 1 / 0 | `0x1D2` | `lut_3_atten_2/1/0` | `0x1C6` / `0x1C5` / `0x1C4` | 12 / 24 / 36 |
| 7 to 9 | LNA, 2 / 1 / 0 | `0x1D1` | `lut_1_atten_2/1/0` | `0x1C2` / `0x1C1` / `0x1C0` | 12 / 24 / 36 |
| 10 | RF att, 1 | `0x1D0` | `lut_0_atten_1` | `0x1BC` | 40 |

The LUT stays cleared during all 11 sweeps. The CSEM script writes each value as soon
as it is measured; that makes no difference, because the other stages are at code 3,
which has no entry.

Checks on each value:

- **Fail**: fewer than 3 kept points, or the value is outside 0 to 127.
- **Warning**: slope outside 1.7 to 2.3, or the value is more than 8 LSB (4 dB) from
  the nominal value.

### 4.3 Verification

Purpose: show what the calibrated LUT changes when the AGC selects the gain itself.

1. Gain lock off, gain registers back to their saved values.
2. Write a LUT, sweep the CMW from -90 dBm to `--max-level` in 2 dB steps, read
   the RSSI at each level.
3. Do this twice: with the saved (CSEM default) LUT, and with the calibrated LUT.
4. For each: `error = (rssi / 2 - 98) - (CMW level - path loss)`, over the points
   above the floor. Report the mean (the absolute offset) and the spread, maximum
   minus minimum (the gain-step error).

The spread is the number the LUT can improve. The mean belongs to the conversion
constant in `rf_rssi_convert()` (`-118 + 20`), which the LUT does not touch (R3.5).

### 4.4 End of a run

- CMW output off, CMW settings as they were.
- LUT and gain registers back to the saved values, unless `--keep-lut` is given.
  The values are volatile either way.
- Board reset.

## 5. Output

One JSON file per run, `cal/results/<board>_ch<channel>_<date>_<time>.json`:

- Run data: board name, channel, CMW identity, path loss, note, all parameters.
- `k0`: floor, kept points, slope, `k`, and `k` referred to the board
  (`k + 2 * path loss`).
- 10 entries: value, nominal, `k`, slope, number of points, floor, status.
- Raw sweeps: every level with all RSSI samples.
- Verification: both sweeps with the error per level, mean and spread.
- Overall status: PASS, WARN or FAIL.

The log goes to `logs/csem_rssi_cal_cal_<date>_<time>.log`, as for the other scripts.

## 6. Files

| File | Content |
|---|---|
| `cal/01_plan.md` | This plan |
| `cal/rssi_cal.py` | The calibration: sections 4 and 5 |
| `cal/analyze.py` | Statistics over result files: per entry mean, standard deviation, minimum, maximum, difference to nominal; repeat spread per board; candidate common LUT |
| `cal/results/` | Result files |
| `../_cmw.py`, `../_common.py` | Reused: CMW control, HCI and radio register access |

Usage:

```bash
# from the repo root
.venv/bin/python examples/csem_rssi_cal/cal/rssi_cal.py --board revC_OGQ4 --path-loss 7.9
.venv/bin/python examples/csem_rssi_cal/cal/rssi_cal.py --board revC_OGQ4 -c 0 --path-loss 1.2
.venv/bin/python examples/csem_rssi_cal/cal/analyze.py examples/csem_rssi_cal/cal/results/*.json
```

## 7. How this maps to the requirements

| Requirement | Covered by |
|---|---|
| R2.2 all 10 entries | Section 4.2 |
| R2.3 `k0` against a known level | `k0` referred to the board, with `--path-loss` |
| R2.4 repeatability | Run the script again; `analyze.py` groups the runs of a board |
| R2.5 conditions | `-c` for the channel, `--note` for the rest |
| R3.1, R3.3 statistics, common LUT | `analyze.py` |
| R3.5 step error against offset error | Verification spread and mean (4.3) |
| R6.1, R6.2 CSEM principle, linear region | Section 4.1 |
| R6.4 script fixes | Table in 4.1, checks in 4.2 |
| R6.3 DC offset and ADPLL calibration first | Done by `rf_init()` in the firmware; the script does not trigger them |

Not covered: R3.2 for combinations of stages (the verification sweep shows it only
for the combinations the AGC happens to use), R6.5, R7, R8.

## 8. Open points

1. **RF attenuator encoding** (`04` section 6.4, item 1). The script uses 0 for off
   and 1 for on, as the CSEM script does. The register holds 3 when the AGC is free.
   If entry 10 comes out far from 40, this is the first thing to check.
2. **CW on the carrier or +100 kHz** (R6.5). `--cw-offset-khz` exists, default 0.
3. **Which AGC states the firmware uses.** The verification sweep shows the result,
   but the script does not read which gain codes the AGC picked.
4. **Path loss**: 7.9 dB from the CMW to the antenna connector of brd2, measured
   earlier by Sen Bin (`07` section 7). Same value for all channels, path
   unchanged. Use `--path-loss 7.9`. No longer open.
5. **Only brd2 (rev C) is on the bench.** Board-to-board data needs more boards.

## 9. Step-by-step bring-up (changed on 2026-12-02)

`rssi_cal.py` was written first as one script for the whole flow. Its first run gave
wrong values, so the approach changed: **one thing per step**, each step with its own
small script, and the next step only after the one before passes. `rssi_cal.py` stays
in the folder but is not validated; do not use its results yet.

| Step | One thing to prove | Script | Status |
|---|---|---|---|
| 1 | The CMW generates the signal, the board receives it, the RSSI register shows it | `step1_signal_check.py` | **PASS**, 10 runs, 2026-12-02, see `02_step1_report.md` |
| 2 | With the AGC free, the RSSI follows the CMW level (slope about 2 LSB per dB) | `step2_level_sweep.py` | **PASS**, 5 runs, 2026-12-02 14:27 to 14:30, see `03_step2_report.md` |
| 3 | The gain lock at maximum gain works (needs an RX restart, see below) and gives a stable `k0` | `step3_gain_lock.py` | **PASS**, 5 runs, 2026-12-02 14:41 to 14:46, see `04_step3_report.md` |
| 4 | Each of the 10 gain settings changes the RSSI by a plausible amount (one reading each) | `step4_gain_settings.py` | **PASS**, 5 runs, 2026-12-02 14:56 to 15:00, see `05_step4_report.md` |
| 5 | The 10 LUT values from level sweeps (the CSEM method) | `step5_lut_sweeps.py` | **PASS**, 5 runs, 2026-12-02 16:50 to 17:15, see `06_step5_report.md`. LUT: BQF2 12/23/35, BQF1 11/23/35, LNA 14/26/38, RF attenuator 35 |
| 6 | Verification with the AGC free: default LUT against calibrated LUT | `step6_verify.py` | **PASS**, 5 runs, 2026-12-02 17:50 to 18:20, see `07_step6_report.md`. RMS of the error 0.91 LSB (default) against 0.62 LSB (calibrated). The RF attenuator entry was not exercised |

Steps 1 to 6 are done.

**Found in Step 6:** with the AGC free, the receiver lowers its gain when the level
rises but does not raise it again. After a strong level, weak levels read low and
noisy until RX is restarted (`COMMANDS` `0x13`, `0x12`) or the RX test is started
again. AGC-free readings need an RX restart at the level to be measured.

### Step 1 result

Log: `logs/csem_rssi_cal_step1_20261202_140322.log` (CMW at -50 dBm, path loss 7.9 dB,
so -57.9 dBm at the board, channel 19).

| Reading | RSSI |
|---|---|
| CMW off | 2.8 |
| CMW on | 103.0 |
| CMW off again | 1.7 |

- Both checks pass: the rise is 100.2 LSB (20 needed), and the RSSI returns to the
  floor.
- For information: 103.0 is -46.5 dBm with the uncalibrated conversion, 11.4 dB above
  the level at the board.

### Found on the way

1. **A killed run leaves the radio registers changed, and an HCI reset does not
   restore them.** The interrupted `rssi_cal.py` run left the 10 LUT entries at 0, the
   gain lock on and BQF1 at code 0. The first Step 1 run then read 67 instead of 103.
   I wrote the 16 registers back to their init values by hand. To do: the scripts
   should check the register state at the start, or the firmware image should be
   reloaded after a killed run.
2. **The gain lock takes effect only after an RX restart** (`COMMANDS` `0x13`, then
   `0x12`). A diagnostic at a fixed level read 47.2 after the lock was written and
   69.0 after the restart. Gain codes written after that are applied at once. The
   first `rssi_cal.py` run had no restart after the lock, which explains its wrong
   values. The restart is now in the script, not yet rerun.
3. **RF attenuator encoding**: in the same diagnostic, codes 1 and 3 attenuate (about
   34 LSB, 17 dB) and codes 0 and 2 do not. So bit 0 switches the attenuator. This
   answers open point 1 of section 8, from one measurement on one board.
4. **The CMW drops off the network** for up to a minute now and then. `_cmw.py`
   reconnects and retries.
