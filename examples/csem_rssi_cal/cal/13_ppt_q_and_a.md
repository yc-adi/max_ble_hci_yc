# 13 Questions and answers on the PPT

Questions asked while reviewing `10_csem_rssi_cal.pptx`, with the answers. Numbers come
from `07_step6_report.md` (Step 6, channel 19) and `12_freq_report.md` unless said
otherwise. 1 LSB of the RSSI register = 0.5 dB.

## Page 2: Summary

### Q1. "0.62 LSB RMS of the RSSI error": how is the error calculated?

For every CMW level of the sweep (-90 to -20 dBm in 1 dB steps, AGC free):

```
error = rssi - 2 * level
```

- `rssi` is the RSSI register `0x3BC` in LSB (mean of 10 reads).
- `level` is the CMW output level in dBm.
- An ideal receiver gives 2 LSB per dB, so the error would be **the same number at every
  level** (about 201 LSB on channel 19). That constant is the absolute offset; see Q4.

The RMS is taken **around the mean of the sweep**:

```
RMS = sqrt( mean( (error - mean(error))^2 ) )
```

So the 0.62 LSB (0.31 dB) says how far the RSSI curve is from a straight line with
slope 2. It does **not** say how far the RSSI is from the true power; the constant
part is removed on purpose, because the LUT can only correct the steps between gain
settings, not the constant.

Only levels above the noise floor are used (RSSI above floor + 20 LSB), which is from
about -87 dBm up.

### Q2. What is the "truth" reading?

The level set on the CMW270 generator. The level at the board is that level minus the
7.9 dB path loss.

- There is no second, independent measurement of the power at the board (no power
  meter). The CMW setting is taken as correct.
- For the RMS only the **level steps** of the CMW matter (1 dB per step), not its
  absolute accuracy and not the path loss, because a constant shift drops out.
- For the absolute offset (Q4) the absolute CMW level and the 7.9 dB path loss both
  matter, and neither was checked by me.

### Q3. Where does "default: 0.91" come from?

From the same Step 6 runs. Each run has three sweeps, one after the other:

| Sweep | LUT in the radio | RMS (mean of 5 runs) |
|---|---|---|
| A | default LUT (40, 36/24/12 for LNA, BQF1, BQF2) | 0.91 LSB |
| B | calibrated LUT (35, 38/26/14, 35/23/11, 35/23/12) | 0.62 LSB |
| C | default LUT again | 0.91 LSB (A and C together) |

0.91 LSB is the mean RMS of the two default sweeps (A and C) over the 5 runs; 0.62 LSB
is the mean RMS of sweep B. Same board, same channel 19, same levels, minutes apart;
only the 10 LUT registers differ. Sweep C is there to show that a sweep repeats (A and
C differ by 0.25 LSB on average).

### Q4. What is the "10 dB absolute RSSI offset"?

The RSSI in dBm that the driver reports is about 10 dB **higher** than the power at the
board.

- The driver converts the register with `dBm = rssi / 2 - 98`.
- Measured: `rssi = 2 * CMW level + 200.9` with the calibrated LUT (the constant of
  Q1; 201.7 with the default LUT).
- So the reported value is `CMW level + 2.4 dB`.
- The power at the board is `CMW level - 7.9 dB` (path loss).
- Difference: 2.4 + 7.9 = **about 10.3 dB** (10.7 dB with the default LUT).

Example: CMW at -60 dBm, so -67.9 dBm at the board; the register reads about 81, which
converts to -57.5 dBm, 10.4 dB above -67.9 dBm.

The LUT does not change this: the LUT values are differences between gain settings,
and the offset is the same at every gain setting. It needs its own correction (the
constant 98 in the conversion, or `rssi_readout_offset`). It rests on the 7.9 dB path
loss and the CMW level being right. It also changes with frequency: about 1 dB lower
at 2480 MHz than at 2402 MHz.

### Q4a. In Q4, where do 98, 200.9 and 2.4 dB come from?

**98: from the CEVA driver code.** `rf_rssi_convert()` in
`modules/hal/adi-ceva/modules/rf/src/rf_icytrxdm.c`:

```
RssidBm = ((rssi_reg) >> 1) - 118;
#if RF_EBQ_RSSI_WORKAROUND
RssidBm += 20;
#endif
```

-118 + 20 = -98. The flag is a hard-coded `#define RF_EBQ_RSSI_WORKAROUND 1` in the
same file (line 185), not a build option. Confirmed in the build used on brd2
(`build_controller_rev_c/zephyr/zephyr.elf` of 2026-12-01 11:03, in the workspace
`/home/yc/ws/yc-adi-zephyr-sdk-ws`): the disassembly of `rf_rssi_convert` is

```
lsrs  r0, r0, #1
subs  r0, #98
```

This confirms the ELF file on disk. That this is the file loaded on the board with gdb
is what the step reports record.

**200.9: measured in Step 6.** It is the mean of `rssi - 2 * CMW level` over the sweep
with the calibrated LUT (channel 19, AGC free, 5 runs). The four gain-range means are
201.04, 200.73, 200.89 and 200.89 LSB (table in Q6), about 200.9 on average. With the
default LUT the same mean is about 201.7.

**2.4 dB: arithmetic from the two.** Put the measured line into the driver formula:

```
rssi = 2 * CMW level + 200.9
dBm  = rssi / 2 - 98 = CMW level + 100.45 - 98 = CMW level + 2.45
```

So the driver reports 2.45 dB more than the CMW setting (written as 2.4 in Q4). With
the 7.9 dB path loss: 2.45 + 7.9 = 10.35, the "about 10.3 dB" above the level at the
board.

### Q5. "RF attenuator by -5": what is this, and where is it applied?

- **What it is:** the RF attenuator is the switch at the receiver input, before the
  LNA. It has two states: off, and on (code 1). When it is on, the signal is
  attenuated; the LUT entry `LUT_0.atten_1` tells the radio by how much.
- **The -5:** the default entry is 40 LSB (20 dB). We measured 35.3 LSB (17.6 dB) on
  channel 19, so the calibrated entry is 35. The change is 35 - 40 = -5 LSB = -2.5 dB.
  It is the largest change of the 10 entries.
- **Where it is applied:** in the RSSI readout of the radio hardware, not in firmware.
  When the AGC has the attenuator switched on, the readout adds this entry to the
  RSSI, to make up for the gain that was taken away. Firmware only writes the value
  into the register once.
- **Effect of the wrong default:** whenever the attenuator is on, the RSSI would read
  2.5 dB too high.
- **When it is on:** only for strong signals. In our sweeps up to -20 dBm at the CMW
  (-27.9 dBm at the board) we did not see it in use, so this entry is measured with
  the gain locked (Step 5) but not checked with the AGC free (Step 6).

### Q6. "With the calibrated LUT the steps between the AGC gain ranges drop from 1 dB to 0.15 dB": what does this mean?

With the AGC free, the AGC uses a different gain setting in each level range. Within
one range the error of Q1 is almost constant; from one range to the next it jumps,
when the LUT values of the two settings do not match the real gain difference.

Mean error per level range, channel 19, mean of 5 runs, in LSB:

| CMW level (dBm) | Default LUT | Calibrated LUT |
|---|---|---|
| -86 to -69 | 201.24 | 201.04 |
| -68 to -48 | 201.71 | 200.73 |
| -47 to -33 | 202.86 | 200.89 |
| -32 to -20 | 200.82 | 200.89 |
| **Highest minus lowest** | **2.04 (1.0 dB)** | **0.31 (0.15 dB)** |

- Default LUT: the range -47 to -33 dBm reads 2.04 LSB = 1.0 dB higher than the range
  -32 to -20 dBm. A signal that rises from -34 to -31 dBm would show 1 dB less rise
  than it has.
- Calibrated LUT: the four ranges agree within 0.31 LSB = 0.15 dB.
- The borders at -69/-68, -48/-47 and -33/-32 dBm are where the AGC changes gain. The table starts at -86 dBm because below that the readings are too close to the noise floor.

So "1 dB to 0.15 dB" is the highest minus the lowest of the four range means, before
and after. The ranges were found from where the calibrated and the default readings
start to differ (by 0, -1, -2, 0 LSB); which gain codes the AGC uses in each range
cannot be read back.

### Q6a. Why are the CMW levels grouped into these four ranges?

The ranges were not chosen beforehand. They come out of the data: they are the level
ranges in which the calibrated reading and the default reading differ by the same
amount.

- Sweep A (default LUT) and sweep B (calibrated LUT) are taken at the same levels. At
  each level the AGC picks the same gain setting in both sweeps, so the only
  difference between the two readings is the LUT correction for that setting:
  `B - A = (sum of calibrated entries in use) - (sum of default entries in use)`.
- As long as the AGC stays on one gain setting, `B - A` is constant. When the AGC
  changes the setting, `B - A` jumps to another whole number.

On channel 19, mean of 5 runs:

| CMW level (dBm) | B - A (LSB) | My reading (not confirmed) |
|---|---|---|
| -86 to -69 | about 0 (noisy) | probably maximum gain, where no LUT entry is in use |
| -68 to -48 | -1 | a first reduced gain setting |
| -47 to -33 | -2 | a second reduced gain setting |
| -32 to -20 | 0 | another setting, where the changes of the entries in use add up to 0 |

So the borders at -69/-68, -48/-47 and -33/-32 dBm are where the AGC changes gain.
The table starts at -86 dBm because below that the readings are too close to the
noise floor.

Limits of this grouping:

- Which gain codes the AGC uses in each range is not known; no register was found
  that shows them. The ranges are told apart only by the size of `B - A`.
- Two different gain settings with the same `B - A` cannot be told apart this way.
  The frequency test showed that the top range (-32 to -20 dBm) in fact holds two
  settings, with the change near -22 dBm at 2480 MHz and near -27 dBm at 2402 MHz.
- The borders were found on channel 19 and are used unchanged for the other two
  channels.

### Q7. "Open: RF attenuator entry not exercised with the AGC free, one board only, absolute offset (and 1 dB of it across the band)": what does this mean?

Three things the work does not cover yet:

1. **RF attenuator entry not exercised with the AGC free.** The value 35 was measured
   with the gain locked. The end-to-end check (Step 6, AGC free) only shows an entry
   working when the AGC uses it, and up to -20 dBm at the CMW the AGC did not switch
   the attenuator on. To check it, a stronger signal is needed; the level was not
   raised because the safe input level of the board is not known.
2. **One board only.** Everything is from brd2. Whether another board gives the same
   10 values (so that one LUT can be used for all boards) or needs its own
   calibration is not known.
3. **Absolute offset.** The 10 dB of Q4 is still there after the LUT calibration.
   "1 dB of it across the band" means the offset is not the same on all channels:
   with the same LUT, channel 39 (2480 MHz) reads about 1 dB lower than channel 0
   (2402 MHz). One constant correction for all channels would leave this 1 dB.

## Terms

### Q8. What is "AGC free"? How is it applied in firmware?

**What it is.** "AGC free" means the automatic gain control of the radio is running on
its own, which is the normal state of the receiver: the radio hardware picks the gain
codes of the RF attenuator (switch), LNA, BQF1 and BQF2 from the signal level. It is
my wording for "gain not locked". The opposite is "gain locked", which exists only for
the calibration.

| | AGC free | Gain locked |
|---|---|---|
| Who sets the gain codes | the radio hardware (AGC) | the test script |
| Register `AGC_GAIN_LOCK` (0x1CC) | 0 | 1 |
| Used in | Steps 1, 2 and 6, and normal operation | Steps 3, 4 and 5 |
| What it shows | the RSSI as the product will report it | the real gain of one setting |

**In firmware: nothing is applied.** AGC free is the state the radio is in after
`rf_init()`. The firmware used for these tests is the unmodified office build; it has
no calibration code.

- For an AGC-free test the script only does an HCI reset, checks that the 16 radio
  registers have their init values (`AGC_GAIN_LOCK` = 0 among them), and starts the
  infinite LE RX test.
- For a gain-locked test the script writes the radio registers from the laptop, over
  HCI vendor commands: `AGC_GAIN_LOCK` = 1, then the gain codes (`AGC_RF_ATT` 0x1D0,
  `AGC_LNA_GAIN` 0x1D1, `AGC_BQF1_GAIN` 0x1D2, `AGC_BQF2_GAIN` 0x1D3), then an RX
  restart (`COMMANDS` 0x360 = 0x13, then 0x12) so that the lock takes effect. At the
  end it writes the original values back.

**One point specific to the AGC-free sweeps.** In the infinite RX test the receiver
stays on, and the AGC then only lowers the gain; it does not raise it again when the
level drops. So in Step 6 the script restarts RX (the same 0x13, 0x12) at every level.
The AGC then picks the gain for that level from the start, as it does at the start of
a packet in normal operation.

### Q11. In a real application RSSI is the signal power. In the PPT, "rssi" seems to be the register reading, which becomes the real RSSI after dividing by 2. Is this correct?

Almost. In the PPT, "rssi" (and "RSSI (LSB)" on the chart axes) is the **raw value of
the radio register `0x3BC`**, a number from 0 to 255 in steps of 0.5 dB. Dividing by 2
turns it into dB, but not yet into dBm: a constant has to be subtracted as well.

| Name | What it is | Unit | Example |
|---|---|---|---|
| `rssi` in the PPT | raw register `0x3BC` | LSB (0.5 dB per LSB) | 81 |
| `rssi / 2` | the same in dB, still relative | dB | 40.5 |
| RSSI of the application | `rssi / 2 - 98`, done by `rf_rssi_convert()` in the driver | dBm | -57.5 |

- The application (the host, through HCI) only sees the last line.
- The calibration works on the first line, because the LUT entries are in the same
  0.5 dB units and are added to the register value inside the radio.
- This is also why the slope in the charts is 2 LSB per dB and the formula is
  `rssi = 2 * level + k`.
- The value in dBm is not yet the true power: in the example the level at the board
  is -67.9 dBm, so it reads about 10 dB high (Q4).

## Method

### Q9. The factors belong to different places in the signal path. Could two different sets of factors (one with factor 1 changed a lot and factor 2 a little, another the other way round) give the same result? How are the factors determined?

They are not fitted together, so there is no such freedom. **Each factor is measured
on its own, with one measurement that has one unknown.**

How one factor is determined (Steps 3 to 5):

1. The gain is locked and all 10 LUT entries are cleared. The RSSI register then shows
   the real gain of the receiver, with no correction added.
2. All stages at maximum gain: a level sweep gives `rssi = 2 * level + k0`.
3. **One** stage is set to **one** lower gain code, all other stages stay at maximum:
   a level sweep gives `rssi = 2 * level + k`.
4. The factor of that code is `k0 - k`: how many LSB the RSSI dropped because of this
   one change. Rounded, it is the LUT entry.
5. Repeated for each of the 10 codes (1 RF attenuator (switch), 3 LNA, 3 BQF1,
   3 BQF2).

Because only one thing is changed between steps 2 and 3, the drop can only come from
that stage. A larger value for one factor cannot be traded against a smaller value for
another; each one is the measured attenuation of its own stage.

Two clarifications:

- The factors are **measured** at different stages but **applied** in one place: the
  RSSI readout adds the entries of the gain codes in use. They are not corrections
  placed at different points of the signal path.
- The ambiguity in the question would exist if the factors were determined from
  AGC-free data only. There the RSSI shows only the **sum** of the entries in use, and
  many sets give the same sum. Step 6 shows an example: in the range -32 to -20 dBm
  the calibrated and the default LUT read the same, although the single entries
  differ, because the changes add up to 0. This is the reason the method locks the
  gain and measures one stage at a time.

What the method assumes, and what was checked:

- **Assumption:** the attenuation of one stage does not depend on the gain codes of
  the other stages, so the entries can simply be added. Each code was measured only
  with the other stages at maximum gain; combinations were not measured with the gain
  locked.
- **Check:** Step 6 (AGC free) tests the combinations the AGC really uses. With the
  calibrated LUT the four level ranges agree within 0.31 LSB (0.15 dB), which fits
  the assumption for those combinations. Combinations with the RF attenuator (switch)
  on were not reached.

## Page 3: A wrong LUT value gives a step in the RSSI

### Q10. 第 3 页描述的是什么问题？（中文说明）

**一句话：** 接收机在信号变强时会自动降低增益，RSSI 读数要靠 LUT 把降掉的增益"加回来"；
如果 LUT 里的值和真实的衰减量不一致，RSSI 就会在 AGC 切换增益的地方出现一个台阶。

**接收链路（页面上方的框图）：**

```
RF attenuator (switch) -> LNA -> LNA2 -> Mixer -> BQF1 -> BQF2 -> ADC -> RSSI readout
```

蓝色的四级（RF attenuator (switch)、LNA、BQF1、BQF2）的增益由 AGC 控制；绿色的 RSSI readout
是算出 RSSI 的地方。

**三个步骤（页面下方的三张卡片）：**

1. **AGC 降低增益。** 信号太强会使接收机过载，所以 AGC 把这些级切到较低的增益码。
2. **芯片把降掉的增益加回来。** 增益降低后，ADC 看到的信号变小了。如果不补偿，RSSI 会
   跟着变小，好像输入信号变弱了一样。所以 RSSI readout 会按当前使用的增益码，从 LUT 里
   取出对应的值加到 RSSI 上。LUT 的值就是"这个增益码比最大增益少了多少"，单位是
   0.5 dB（1 LSB）。
3. **LUT 值不对就会出现台阶。** 如果 LUT 值不等于真实的衰减量，加回来的就多了或少了。
   这个误差只在该增益码被使用时才存在，所以 RSSI 会在 AGC 切换增益的那个电平处突然跳一下。

**用我们测到的数字举例（channel 19）：**

- LNA code 0 的真实衰减是 38.4 LSB（19.2 dB），默认 LUT 值是 36（18 dB）。
- AGC 一旦切到这个增益码，信号实际被衰减了 19.2 dB，但只加回 18 dB，RSSI 就比应有的
  值低 1.2 dB。
- 在切换点的两侧，输入电平只差 1 dB，RSSI 的变化却不是 1 dB。

**实际影响（Step 6 的结果）：** 用默认 LUT 时，不同增益区间之间的 RSSI 相差最多 1 dB；
用校准后的 LUT，相差降到 0.15 dB。

**校准要做的事：** 把这 10 个 LUT 值逐个测出来，使它们等于各增益码的真实衰减量，这样
无论 AGC 用哪个增益，RSSI 和输入电平都保持同一条直线关系。

注意：这一页说的是台阶（线性度）问题。RSSI 整体偏高约 10 dB 的绝对偏移是另一个问题，
LUT 校准不能解决（见 Q4）。

