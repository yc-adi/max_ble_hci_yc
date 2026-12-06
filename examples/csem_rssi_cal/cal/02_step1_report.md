# 02 Step 1 report: signal check, 5 repeats

Date: 2026-12-02, 14:08 to 14:09. Board: brd2 (rev C, serial adapter `DT03OGQ4`).

## TL;DR

- Step 1 **passes in all 5 runs**: the CMW generates the signal, the board receives
  it, and the RSSI register shows it.
- With the CMW on, the RSSI is **103 in every one of the 50 reads** (5 runs, 10 reads
  each). The reading repeats exactly.
- With the CMW off, the RSSI is noise: run means from 4.8 to 10.1, single reads from
  0 to 22.
- One run needed a retry to reach the CMW over the network. It did not affect the
  result.
- A second series with longer waits (3 s settling, 0.5 s between reads) gives the
  same result: 103 in all 50 reads, all 5 runs pass (section 5).

## 1. What was tested

One thing only: the signal path from the CMW to the RSSI register. No gain lock, no
LUT change, no level sweep.

Script: `step1_signal_check.py`, run 5 times in a row with the default options.

| Item | Value |
|---|---|
| Source | R&S CMW270 (`1201.0002k75/101241`, firmware 3.7.160), GPRF generator, CW, RF1 COM |
| Frequency | 2440 MHz (BLE channel 19) |
| CMW level | -50 dBm |
| Path loss | 7.9 dB, CMW to the brd2 antenna connector (measured earlier by Sen Bin) |
| Level at the board | -57.9 dBm |
| Board state | Reset, then infinite LE RX test on channel 19 (`0xFC77`, then `rx_test`), AGC free |
| RSSI read | Register `0x3BC` through `hds-reg` at `0xC004CEF0`, 10 reads per reading, 0.1 s apart, after 0.3 s settling |
| Firmware | Office build `build_controller_rev_c` of 2026-12-01 11:03, loaded with gdb |
| Radio registers | LUT and gain registers at their init values (restored by hand before the runs, see `01_plan.md` section 9) |

Each run: RSSI with the CMW off, with the CMW on, and with the CMW off again. Then
the CMW settings are restored and the board is reset.

Pass criteria:

- the RSSI with the CMW on is at least 20 LSB above the RSSI with it off,
- with the CMW off again, the RSSI is within 10 LSB of the first off reading.

## 2. Results

Units:

- **LSB**: one step of the RSSI register (`0x3BC`, 0 to 255). 1 LSB = 0.5 dB. The
  register value is not dBm.
- **Mean (min to max)**: every reading is 10 register reads. A single read is an
  integer. The table gives the mean of the 10 reads, which can have a fraction, and
  in brackets the lowest and highest single read. Example, run 1 with the CMW off:
  the reads were 10, 1, 0, 0, 1, 12, 13, 0, 10, 1; the sum is 48, so the mean is 4.8,
  shown as "4.8 (0 to 13)". All in LSB.
- **dB**: a difference, LSB divided by 2.
- **dBm**: only the CMW level (-50 dBm) and the level at the board (-57.9 dBm) are
  absolute levels. The "CMW on" reading of 103 LSB converts to -46.5 dBm with the
  uncalibrated formula `rssi / 2 - 98`.

| Run | Time | CMW off: mean (min to max) | CMW on: mean (min to max) | CMW off again: mean (min to max) | Rise of the mean (LSB) | Rise (dB) | Off again minus off (LSB) | Result |
|---|---|---|---|---|---|---|---|---|
| 1 | 14:08:57 | 4.8 (0 to 13) | 103.0 (103 to 103) | 8.8 (0 to 18) | +98.2 | +49.1 | +4.0 | PASS |
| 2 | 14:09:09 | 7.3 (0 to 16) | 103.0 (103 to 103) | 7.6 (0 to 22) | +95.7 | +47.9 | +0.3 | PASS |
| 3 | 14:09:14 | 10.1 (3 to 15) | 103.0 (103 to 103) | 8.7 (0 to 18) | +92.9 | +46.5 | -1.4 | PASS |
| 4 | 14:09:19 | 6.8 (0 to 15) | 103.0 (103 to 103) | 5.6 (0 to 18) | +96.2 | +48.1 | -1.2 | PASS |
| 5 | 14:09:24 | 8.2 (0 to 21) | 103.0 (103 to 103) | 8.8 (0 to 21) | +94.8 | +47.4 | +0.6 | PASS |

Summary over the 5 runs:

| Reading | Mean (LSB) | Lowest run (LSB) | Highest run (LSB) | Single reads (LSB) |
|---|---|---|---|---|
| CMW on | 103.0 | 103.0 | 103.0 | all 50 reads are 103 (`0x67`) |
| CMW off (10 readings) | 7.7 | 4.8 | 10.1 | 0 to 22 |
| Rise | 95.6 (47.8 dB) | 92.9 (46.5 dB) | 98.2 (49.1 dB) | - |

## 3. What the results show

- **The setup works.** The rise is 93 to 98 LSB, against the 20 LSB needed.
- **The signal reading repeats exactly.** 103 in all 50 reads, across 5 board resets
  and 5 restarts of the RX test.
- **The off reading is noise.** It moves by a few LSB between runs because single
  reads spread from 0 to 22. The rise varies for this reason only; the on reading does
  not move.
- **The off reading returns** to within 4 LSB of the first one in every run (limit 10).

For information, not a pass criterion: 103 is -46.5 dBm with the uncalibrated
conversion of the CEVA driver (`rssi / 2 - 98`). The level at the board is -57.9 dBm,
so the reading is 11.4 dB high. This is the absolute offset, which later steps look
at.

## 4. Things to note

1. **CMW network retry.** In run 1 the first command to the CMW timed out and was
   retried (`CMW: '*IDN?' failed (TimeoutError), retrying`). The CMW has dropped off
   the network for up to a minute several times today. The cause is not known.
2. **One level, one channel, one board.** -50 dBm at the CMW, channel 19, brd2. Other
   levels are Step 2.
3. **The off reading is higher than in the single run at 14:03** (2.8 and 1.7 then,
   4.8 to 10.1 now). Both are noise near the bottom of the range; I did not look for
   a cause.

## 5. Second series: longer wait times (14:18 to 14:21)

Same test, 5 runs, with longer waits to see whether the readings change when the
receiver has more time:

| Option | First series | This series |
|---|---|---|
| `--settle` (wait before a reading) | 0.3 s | 3 s |
| `--interval` (between the 10 reads) | 0.1 s | 0.5 s |

So each reading now covers about 5 s after a 3 s wait, instead of 1 s after 0.3 s.

Command: `step1_signal_check.py --settle 3 --interval 0.5`

| Run | Time | CMW off: mean (min to max) | CMW on: mean (min to max) | CMW off again: mean (min to max) | Rise of the mean (LSB) | Rise (dB) | Off again minus off (LSB) | Result |
|---|---|---|---|---|---|---|---|---|
| 1 | 14:18:48 | 8.4 (0 to 15) | 103.0 (103 to 103) | 4.8 (0 to 15) | +94.6 | +47.3 | -3.6 | PASS |
| 2 | 14:19:44 | 4.3 (0 to 12) | 103.0 (103 to 103) | 11.0 (0 to 19) | +98.7 | +49.4 | +6.7 | PASS |
| 3 | 14:20:09 | 5.3 (0 to 12) | 103.0 (103 to 103) | 3.4 (0 to 12) | +97.7 | +48.9 | -1.9 | PASS |
| 4 | 14:20:34 | 7.9 (0 to 15) | 103.0 (103 to 103) | 9.8 (0 to 18) | +95.1 | +47.5 | +1.9 | PASS |
| 5 | 14:21:00 | 3.2 (0 to 15) | 103.0 (103 to 103) | 11.4 (0 to 18) | +99.8 | +49.9 | +8.2 | PASS |

Comparison of the two series:

| Reading | Short waits | Long waits |
|---|---|---|
| CMW on (LSB) | 103 in all 50 reads | 103 in all 50 reads |
| CMW off, run means (LSB) | 4.8 to 10.1 (mean 7.7) | 3.2 to 11.4 (mean 7.0) |
| CMW off, single reads (LSB) | 0 to 22 | 0 to 19 |
| Rise (LSB) | 92.9 to 98.2 | 94.6 to 99.8 |
| Rise (dB) | 46.5 to 49.1 | 47.3 to 49.9 |

- **The longer wait changes nothing.** The signal reading is 103 in every read of
  both series, so 0.3 s of settling is enough at this level.
- **The off reading is still noise**, with the same spread. A longer wait does not
  make it steadier, which fits random noise and not a settling effect.
- The largest "off again minus off" is +8.2 LSB (run 5), inside the 10 LSB limit but
  closer to it than in the first series (+4.0). It is the difference of two noise
  readings, 3.2 and 11.4.
- Run 1 needed 4 retries to reach the CMW (about 30 s). The CMW network dropouts
  continue.

## 6. Files

| File | Content |
|---|---|
| `results/step1/step1_repeat_20261202.csv` | One row per run: means, minimum, maximum and all RSSI samples |
| `results/step1/csem_rssi_cal_step1_20261202_1408*.log`, `...1409*.log` | The 5 run logs, with the HCI traffic |
| `results/step1/step1_repeat_long_wait_20261202.csv` | The same for the second series (section 5) |
| `results/step1/csem_rssi_cal_step1_20261202_1418*.log` to `...1421*.log` | The 5 run logs of the second series |
| `step1_signal_check.py` | The script |

### Run commands

Before a run: the board is powered with the firmware loaded, the serial adapter
`DT03OGQ4` is connected, and the CMW answers at 10.20.16.7 port 5025. All commands
are run from the repo root, `/home/yc/ws/max_ble_hci_yc`.

One run with the default options:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step1_signal_check.py
```

The 5 runs of this report, one after the other:

```bash
for i in 1 2 3 4 5; do
    .venv/bin/python examples/csem_rssi_cal/cal/step1_signal_check.py
done
```

The same run with the default options written out:

```bash
.venv/bin/python examples/csem_rssi_cal/cal/step1_signal_check.py \
    -c 19 -n 10 --interval 0.1 --settle 0.3 --path-loss 7.9 \
    --level=-50 --min-rise 20
```

The second series (section 5), with longer waits:

```bash
for i in 1 2 3 4 5; do
    .venv/bin/python examples/csem_rssi_cal/cal/step1_signal_check.py --settle 3 --interval 0.5
done
```

Each run writes its log to `logs/csem_rssi_cal_step1_<date>_<time>.log` (git-ignored).
The logs of the 5 runs were copied to `results/step1/` afterwards:

```bash
cp logs/csem_rssi_cal_step1_20261202_*.log examples/csem_rssi_cal/cal/results/step1/
```

A negative value needs the `=` form, for example `--start=-90`. `--help` lists all
options.

## 7. Next

Step 1 is done. Step 2 (proposed, not started): with the AGC free, does the RSSI
follow the CMW level at about 2 LSB per dB?
