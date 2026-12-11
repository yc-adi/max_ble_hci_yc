# RSSI calibration of the CSEM radio (attenuation LUT)

Tools to measure the 10 RSSI calibration factors of a Hudson board, to make a default
LUT from several boards, and to verify a LUT on a board. The signal source is an
R&S CMW270 used as a CW generator.

## 1. What the tools do

| Script | Needs | Does |
|---|---|---|
| `calibrate.py` | board, CMW | Measures the 10 factors of one board on 3 channels. Adds the board to `boards.csv` |
| `make_lut.py` | a list of calibration data folders | Averages the boards and writes the default LUT (JSON, C snippet, CSV) |
| `verify.py` | board, CMW | Checks a LUT on one board with the AGC free. Adds the result to `verify.csv` |
| `cmw.py`, `board.py` | | Modules used by the scripts: CMW control, board and radio access |

Nothing is stored on the board. Every radio register a script changes is written back
at the end of the run. The LUT becomes permanent only when the values of
`default_lut.h` are built into the firmware.

## 2. Requirements

- **Python:** the virtual environment of this repository (`.venv`), which has the
  `max_ble_hci` package of this repository (`BleHci.hds_reg` is needed).
- **Firmware on the board:** a controller build with the debug register command
  `hds-reg` (HCI 0xFC80) and the infinite test command (HCI 0xFC77).
- **CMW270:** reachable on the network, raw SCPI socket on port 5025 (no login, no
  VISA). GPRF generator on RF1 COM, cable to the antenna connector of the board.
- **Path loss:** the loss in dB between the CMW connector and the board, measured
  once for the cable. It is a required option. It does not change the LUT values; it
  changes the reported absolute offset.
- **Serial port:** HCI UART of the board, 921600 baud, flow control, 2 stop bits by
  default.

## 3. Use

Run from this folder with the repository's Python:

```bash
cd examples/csem_rssi_cal/src
PY=../../../.venv/bin/python
```

### 3.1 Calibrate boards

One run per board, about 15 minutes:

```bash
$PY calibrate.py --sn "HUD_R1_REVC_#027" --path-loss 7.9
```

Useful options: `--port` (serial port), `--cmw-host`, `--channels 0,19,39`,
`--out-dir`. `--help` lists all of them, with the pass limits.

### 3.2 Make the default LUT

After two or more boards:

```bash
$PY make_lut.py --src revc_boards.txt
```

`--src` is the calibration data folder list file: a text file with one calibration
output folder per line (the `--out-dir` of `calibrate.py`), for example:

```
# rev C boards
/home/yc/ws/max_ble_hci_yc/examples/csem_rssi_cal/src/data
data_066
```

- Empty lines and lines that start with `#` are skipped.
- A folder that is not an absolute path is taken from the folder of the list file.
- The latest passing run of every board in these folders is used. If a board is in
  more than one folder, the folder later in the list wins. `--sn` selects boards.
- The three output files are written to the folder of the list file.

Take the table in `default_lut.h` into the firmware as the new default. The
driver (`rf_icytrxdm.c`) does not write these 10 registers today; they keep their
reset values. The file shows the loop with `rf_icydm_reg_wr()` to add to the radio
init.

### 3.3 Verify boards with the default LUT

One run per board, about 12 minutes (6 minutes when the firmware already has the LUT):

```bash
$PY verify.py --sn HUD_R1_REVC_031 --path-loss 7.9 --lut 36,38,26,13,35,23,11,35,23,12
```

`--lut` is the LUT under test, 10 values in the order of section 5. `make_lut.py`
prints the line to copy.

- Firmware still has the old default: the script sweeps with the LUT as found, writes
  the LUT under test to the radio registers, and sweeps again.
- Firmware already has the new default: one sweep.

## 4. Output files

The files of `calibrate.py` and `verify.py` are in their `--out-dir`, default `data/`
in this folder. The files of `make_lut.py` are in the folder of its `--src` list file.
In folder and file names, `<sn>` is the serial number with `#` and other special
characters replaced (`HUD_R1_REVC_#066` gives `HUD_R1_REVC_066`).

| File | Written by | Content |
|---|---|---|
| `boards.csv` | `calibrate.py` | The board table. Per run: one row per channel and one row `all` (mean of the channels). Columns: time, serial number, BD address, channel, frequency, path loss, floor, `k0_lsb`, `k0_change_lsb`, `abs_offset_db`, the 10 measured factors (`att_...`), the 10 LUT values, PASS or FAIL, result file |
| `<sn>/cal_<sn>_<time>.json` | `calibrate.py` | Every reading and every number of the run |
| `default_lut.json` | `make_lut.py` | The default LUT, the boards used, the statistics, `k0` per board and channel |
| `default_lut.h` | `make_lut.py` | C table (register address, value) for the firmware, with the loop that writes it |
| `default_lut.csv` | `make_lut.py` | One row per entry: value, mean, lowest, highest |
| `verify.csv` | `verify.py` | Per run and channel: offset, RMS, largest distance, slope, the LUT, PASS or FAIL |
| `<sn>/verify_<sn>_<time>_ch<n>.csv` | `verify.py` | Every reading of the sweeps |
| `<sn>/*.log` | both | Log with the HCI traffic |

`boards.csv` and `verify.csv` are appended to, never rewritten. A board that is
measured again gets new rows; `make_lut.py` uses the latest passing run.

## 5. Terms

- **`rssi_reg`:** raw value of the radio RSSI register (CSEM address 0x3BC), 0.5 dB
  per LSB. The driver converts it with `dBm = rssi_reg / 2 - 98`.
- **Factor / LUT value:** how much a gain code lowers `rssi_reg` against maximum gain,
  in LSB. The radio adds the LUT values of the gain codes in use back to the RSSI.
- **`k0`:** mean of `rssi_reg - 2 * CMW level` with the gain locked at maximum.
- **`abs_offset_db`:** how many dB the driver's dBm value reads above the level at the
  board: `k / 2 - 98 + path loss`. The LUT does not correct it.
- **Order of the 10 entries** in every file and option: `lut_0_atten_1` (RF
  attenuator (switch)), `lut_1_atten_0/1/2` (LNA code 0, 1, 2), `lut_3_atten_0/1/2`
  (BQF1), `lut_4_atten_0/1/2` (BQF2).

## 6. Method in short

**Calibration (gain locked).** Per channel: the 10 LUT entries are cleared, the gain
is locked at maximum and RX is restarted. A level sweep gives `rssi_reg = 2 * level +
k0`. Then one stage at a time is set to one lower gain code and swept again:
`rssi_reg = 2 * level + k`. The factor is `k0 - k`. Only readings in the window
are used: `rssi_reg` above floor + 20 and above 30, and at most 64. Below it the
readings are noisy; the receiver saturates at about 75, and above saturation the
reading can fall back (seen on board #027), so nothing after the first reading above
64 is used. The board value is the mean of the channels, rounded.

**Verification (AGC free).** A level sweep from -90 to -20 dBm in 1 dB steps, RX
restarted at every level. `error = rssi_reg - 2 * level` should be the same at every
level. A wrong LUT value shows as a step where the AGC changes the gain.

## 7. Pass limits

All limits are options; `--help` shows them. The defaults come from the bring-up on
boards #016 and #027. They are the author's choice, not a requirement.

| Script | Check | Option | Default |
|---|---|---|---|
| `calibrate.py` | Points in the window of each sweep | `--min-points` | 5 |
| | Slope of each sweep (LSB per dB) | `--slope-min`, `--slope-max` | 1.8 to 2.2 |
| | Distance of a window point from the line (LSB) | `--resid-max` | 3 |
| | Change of `k0` between start and end of a channel (LSB) | `--ref-tol` | 2 |
| | LUT value against nominal (LSB) | `--tolerance` | 8 |
| | Difference of one factor between the channels (LSB) | `--chan-spread-max` | 2 |
| `make_lut.py` | Number of boards | `--min-boards` | 2 |
| | Default LUT value against the factor of any board (LSB) | `--board-err-max` | 1.5 |
| `verify.py` | RMS of the error (LSB) | `--rms-max` | 1.0 |
| | Distance of one level from the mean error (LSB) | `--err-max` | 3.0 |
| | Slope (LSB per dB) | `--slope-min`, `--slope-max` | 1.9 to 2.1 |
| | RMS above the RMS with the LUT as found (LSB) | `--worse-tol` | 0.1 |

Each script ends with PASS or FAIL per check and overall, and exit code 0 or 1.

## 8. Limits and things to know

1. **Input level.** No script sets the CMW above -20 dBm (`--max-level`). The safe
   input level of the board was not known when this was written.
2. **RF attenuator (switch) entry.** `calibrate.py` measures it with the gain locked.
   `verify.py` does not confirm it: the AGC uses it only above -20 dBm.
3. **Absolute offset.** The driver reads about 10 dB above the level at the board,
   and the offset differs by about 1 dB across the band. The scripts report it
   (`k0_lsb`, `abs_offset_db`) and change nothing.
4. **A killed run** can leave the radio registers changed, because an HCI reset does
   not write them again. The next run then stops with "the radio registers are not in
   their start state". Reload the firmware.
5. **The gain lock needs an RX restart** (COMMANDS 0x13, then 0x12) to take effect.
   Gain codes written after that apply at once.
6. **AGC-free readings need an RX restart at every level.** During the RX test the
   AGC lowers the gain and does not raise it again.
7. **CMW dropouts.** The CMW in the lab drops off the network now and then for up to a
   minute. `cmw.py` retries for 90 seconds.
8. **Carrier, not packets.** All measurements use a CW signal and the infinite LE RX
   test.
