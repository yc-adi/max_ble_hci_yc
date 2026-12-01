# 03 Test plan: do the gain codes and the LUT change the RSSI?

Date: 2026-12-01. Status: E1 was run once without a usable carrier (section 7). E2 and
E3 have not been run. Work paused; it continues in the lab with a CMW and an isolation
box.

## 1. Goal and scope

Goal: verify that the firmware lets a host script (a) put the RX board in receive,
(b) read the radio RSSI register, and (c) change the RSSI attenuation LUT and see the
RSSI follow. This is the firmware check that the real calibration needs later.

Not in scope now:

- No true calibration. There is no CMW, so no known input level and no absolute offset.
- No TX power sweep.
- Accurate dBm values. The `(rssi >> 1) - 118 + 20` conversion is uncalibrated.

Background documents (in `yc/tasks/csem_cal/`): `two_hudson_boards/02_plan.md`
(Steps 1 to 3), `04_from_CSEM_to_CEVA.md` (register addresses and access paths).

## 2. Setup

| | brd1 (TX) | brd2 (RX) |
|---|---|---|
| Board | revA | revC |
| Serial port | `usb-FTDI_FT230X_Basic_UART_DT03NSU1-if00-port0` | `usb-FTDI_FT230X_Basic_UART_DT03OGQ4-if00-port0` |
| Role | Continuous carrier on BLE channel 19 (2440 MHz) | Infinite LE RX test, RSSI read, LUT changed |

- UART: 921600 baud, flow control on, 2 stop bits.
- RF link: antennas, not cable. A direct cable with a 6 dB attenuator saturated brd2
  (RSSI stuck at `0xD6`). The antenna level is not repeatable, so keep the boards and
  antennas still during a run.
- Firmware: the controller built with the ADI debug command (`0xFC80`, with `hds-em`
  and `hds-reg`), from `adi-ceva` branch `csem_rssi_cal` (commits `0765c7d3e` and
  `aca5ba599`).
- Host: `max_ble_hci_yc`, branch `test/csem_rssi_cal`, with `feat/hds_vs` merged in.

Scripts (this folder):

| Script | Purpose |
|---|---|
| `01_2_brd.py` | Link and RSSI check: idle checks, noise floor, carrier, packet count |
| `02_lut_change.py` | Step 3, Test 1: lock the gain, change a LUT entry, read RSSI, control entries, restore |
| `04_e1_gain_step.py` | Experiment E1 (section 4) |
| `05_e2_lut_restart.py` | Experiment E2 |
| `06_e3_idle_sequence.py` | Experiment E3 |
| `_common.py` | Helpers shared by the three experiment scripts. `01` and `02` do not use it |

Logs go to `logs/csem_rssi_cal_<script>_<date>_<time>.log`, for example
`csem_rssi_cal_04_e1_*.log`.

## 3. What we know so far

| Result | Evidence |
|---|---|
| `hds-reg` works on both boards (`0xFC80`, sub-command 3) | `RFTESTCNTL` reads and writes back correctly |
| Packet mode works at channel 19 | 4809 to 4818 packets in about 3.04 s (about 1583 per second), 0 packets in the idle checks before and after |
| RSSI read through the APB window works during RX | `hds-reg 0xC004C000 + 4 * 0x3BC`; the mapping check `lut_4_atten_2 = 0x0C` passed |
| `hds-em` works with the radio idle, but times out during the RX test | Probably the SPI busy-wait; not confirmed |
| The antenna link gives a usable RSSI | TX off: mean about 27 (spread 61 LSB, other 2.4 GHz traffic); TX on: about 113 to 116 (spread 2 to 6 LSB) |
| Writes to the gain-lock registers and LUT entries through the APB window read back correctly, and the restore works | `02_lut_change.py` run at 13:32:58 |
| **The RSSI does not respond to the gain code or to the LUT** | BQF2: 115.6 (code 3), then 115.8, 116.0, 116.0, 115.8 for LUT `0x0C`, `0x00`, `0x18`, `0x30`, slope 0.00. LNA: slope +0.01. Control entries flat (expected, not informative) |

The last row is the open problem. Going from gain code 3 to code 2 should drop the
RSSI by about 12 LSB (6 dB) unless the LUT compensates, and changing the LUT from `0x0C`
to `0x00` or `0x30` should then change the RSSI by about -12 or +36 LSB. Neither
happened, so the gain codes and the LUT are probably not reaching the running receiver.

## 4. Hypotheses and experiments

Hypotheses for "the RSSI does not respond" (none verified):

- **H1.** The gain registers and the LUT are latched only when RX starts. The RX test
  was already running when we wrote them.
- **H2.** The radio AGC picks its own gain, so the lock bit (`0x1CC`) is not enough in
  this test mode.
- **H3.** In this mode the RSSI register does not include the LUT compensation.

### Experiment E1: does a large gain change reach the receiver?

Script: `04_e1_gain_step.py`.

Purpose: separate "the gain registers do nothing" from "only the LUT does nothing".
Use a big step so the effect is far above the noise.

1. Same setup as `02_lut_change.py` (infinite RX on brd2, carrier on brd1, gain locked).
2. Write `AGC_LNA_GAIN` (`0x1D1`) = 0 (18 dB less gain than code 3) and `lut_1_atten_0`
   (`0x1C0`) = 0, so there is no compensation. Read the RSSI.
3. Expected if the gain code reaches the receiver: the RSSI drops by about 36 LSB.
4. Read the RSSI again after an RX restart (`COMMANDS` = `0x13`, then `0x12`). The
   script also measures what the restart alone does to the RSSI, before any change.

| Outcome | Meaning |
|---|---|
| RSSI drops without a restart | The gain code is applied live, so H1 is wrong. Then check the LUT itself (H3) |
| RSSI drops only after the restart | H1: the settings are latched at RX start. Use E2 for the LUT test |
| RSSI never moves | H2 or an access problem. Go to E3 |

### Experiment E2: LUT sweep with an RX restart

Script: `05_e2_lut_restart.py`.

Purpose: the real Test 1 of the plan, with the settings applied.

1. The same test as `02_lut_change.py`, but after every register write the script
   restarts RX through the APB window: write `COMMANDS` (`0x360`, address `0xC004CD80`)
   = `0x13`, then `0x12`, then wait until bit 2 of `rx_status` (`0x36C`, address
   `0xC004CDB0`) is set.
2. Run the BQF2 case: reference with code 3, then code 2 with `lut_4_atten_2` =
   `0x0C`, `0x00`, `0x18`, `0x30`, then the control entries.

Pass criteria (the same as `02_lut_change.py`):

- Slope of RSSI against the LUT value between +0.7 and +1.3 LSB per LSB.
- Control entries (`0x1C0`, `0x1C4`, unused codes) change the RSSI by 4 LSB or less.
- The gain step error (code 2 with LUT `0x0C` against code 3) is close to 0.

Risk: restarting the radio through `COMMANDS` while the CEVA LL has its RX test
running may disturb the test. A board reset recovers it. This has not been tried.

### Experiment E3: CSEM sequence with the link layer idle (approach B)

Script: `06_e3_idle_sequence.py` (`--access reg` or `--access em`).

Run only if E1 and E2 fail. This is the flow the final calibration uses, so it has to
work eventually. From `04_from_CSEM_to_CEVA.md`, section 4.2:

1. Reset brd2, do not start an RX test.
2. Set the 8 sequencer triggers (`0x023 + 2n`) to 0 and bit 0 of `dig_seq_config`
   (`0x01E`) to 0, as the CSEM script does. Write the gain lock and gain codes,
   `CHANNEL` (`0x364`) = 19.
3. `COMMANDS` (`0x360`) = `0x12`, wait for bit 2 of `0x36C`, read the RSSI (`0x3BC`).
4. Check the receiver (RSSI with brd1 silent, then with the carrier), then the E1 gain
   step, then the E2 LUT sweep, each with a restart (`0x13`, `0x12`) after the writes.
5. `COMMANDS` = `0x13`, restore every changed register, reset both boards.

Registers can be accessed with `hds-em` here (the radio is idle) or with `hds-reg`.
Open point: whether the radio takes RX through `COMMANDS` while the CEVA LL is idle.

### Later (not planned yet)

- Test 2 of the plan: gain lock off, change the 10 LUT entries one at a time, note
  which ones move the RSSI.
- The RF switch case (`0x1D0` and `0x1BC`). Its encoding is an open point
  (`04` section 6.4, item 1).
- A timeout in `rf_icydm_spi_tf()`, so an `hds-em` read cannot hang the controller.

## 5. Decision after E1 and E2

| Result | Next step |
|---|---|
| E2 passes | Firmware path is verified. Add the restart to the host script that stays (`examples/rssi_cal/`, plan Step 4) |
| E1 shows the gain applied but the LUT has no effect (H3) | Check the RSSI readout registers (`DIG_RX_TOP_RDP_CONF_RSSI_READOUT`, `0xC004C8F0` to `8F8`) and ask the RF team how the LUT enters the RSSI |
| Nothing responds in E1 or E2 | E3. If that fails too, check with the RF team whether the gain lock needs another register or sequence |

## 6. Conditions for every run

- Close the manual CLI sessions first (the serial ports cannot be shared).
- Keep the RSSI inside the linear window: not near 0 and not clipped at the top. The
  plan asks for about floor + 20 to 80 LSB. The current reading (about 115, floor about
  27) is a little above that, but nowhere near clipping. If a large step pushes it
  past about 240, move the antennas apart.
- Every register that a script changes is read back after the write and restored at the
  end. Check the `restore` lines in the log.
- Keep the log file of every run. Record in the log: which firmware image was flashed.

## 7. Results

### 7.1 E1, 2026-12-01 13:45: not valid, the carrier was missing

Log: `logs/csem_rssi_cal_04_e1_20261201_134503.log`.

The reference RSSI was about 17 (spread 52), which is the noise floor. At 13:33 the
same setup read about 115. A link check right after (`01_2_brd.py`,
`logs/csem_rssi_cal_01_20261201_134530.log`) confirmed it:

| | 13:26 | 13:45 |
|---|---|---|
| RSSI, brd1 off | 26.8 | 11.3 |
| RSSI, brd1 carrier on | 113.3 | 7.5 |
| Packets in 3 s | 4818 (99.0 %) | 4730 (97.2 %) |

Packets still got through and brd1's `RFTESTCNTL` read `0x8800`, so brd1 was
transmitting. The signal at brd2 was much weaker than before. The reason is not known
(antenna or board position is the first guess; a leftover from the 13:33
`02_lut_change.py` run is less likely, because every register was restored with a
correct readback).

What the run shows, on noise only:

| Step | RSSI mean |
|---|---|
| LNA code 3, RX test running | 16.9 |
| LNA code 3, after RX restart | 19.5 |
| LNA code 0, no restart | 1.3 (nine of ten reads `0x00`) |
| LNA code 0, after RX restart | 0.0 |
| LNA code 3 again, after restart | 16.5 |

- The noise reading fell to about 0 as soon as the LNA code was 0, without a restart,
  and came back at code 3. This suggests the gain code is applied live (against H1).
  It is weak evidence: noise with a wide spread, clipped at 0.
- The script printed "applied only after an RX restart". That verdict is a threshold
  artifact (live drop 15.6 LSB against the 18 LSB limit, readings clipped at 0). Ignore
  it.
- The RX restart works: `COMMANDS` = `0x13`, then `0x12`, was accepted, `rx_status`
  reported RX running every time, and the level was about the same after a restart.
- All registers were restored with correct readbacks.

Not explained: if the gain code is applied live, the 13:33 run should have shown the
LUT change on the strong carrier, and it did not.

### 7.2 Why the work stopped here

The desk setup cannot give a stable, known input level: the antenna level changed
between runs, and a cable with a 6 dB attenuator saturated the receiver (RSSI stuck at
`0xD6`). The next runs are in the lab, with a CMW as the source and the board in an
isolation box.

To do first in the lab:

1. Run `01_2_brd.py` (or read the RSSI with the CMW on and off) and confirm that the
   carrier is seen, with the RSSI in the middle of the range. The earlier good reading
   was about 115.
2. Rerun E1 (`04_e1_gain_step.py`). With a carrier at about 115 a 36 LSB drop does not
   reach the floor.
3. Then E2, and E3 if needed.

The scripts use brd1 as the signal source. With the CMW as the source the brd1 part is
not needed; an option to skip it is not written yet.
