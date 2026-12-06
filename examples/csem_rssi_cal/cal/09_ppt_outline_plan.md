# 09 PPT outline plan: CSEM RSSI calibration on brd2 with the CMW270

Outline only: what each page covers and which image or table it needs. No slide text
yet.

## Assumptions (to confirm)

- **Audience:** the Bluetooth controller team and RF colleagues, who know the radio
  but have not followed the bench work.
- **Length:** 15 main pages plus 6 backup pages, for a talk of about 20 minutes.
  (Updated 2026-12-03: pages 12 and 13 and backup page B6 added for the frequency test.)
- **Language:** not decided. The step reports are in English, `08_summary.md` is in
  Chinese.
- **Source of all numbers:** `02_step1_report.md` to `07_step6_report.md`,
  `12_freq_report.md`, and the CSV files in `results/`. No new measurement is needed
  for the deck.
- **Source of page 4:** `/home/yc/zephyrproject/yc/tasks/csem_cal/08_calibration_factors_detail.md`.

## Storyline in one line

The CSEM method works on our board; the calibrated LUT is close to the default; the
RSSI gets slightly straighter; one LUT measured at mid-band also works at the band
edges; three things are still open.

## Main pages

| Page | Title | Main point of the page | Content | Image or table |
|---|---|---|---|---|
| 1 | Title | - | Topic, board (brd2, rev C), channels 19, 39 and 0, date 2026-12-02, author | None |
| 2 | Summary | Steps 1 to 6 pass; LUT changes are small; RSSI slightly straighter; one LUT works across the band; open points | 5 bullets, one per point. The same points come back on page 15 | 2 large numbers: RMS of the RSSI error 0.62 LSB (default 0.91), 10 dB absolute offset still open |
| 3 | Why calibrate | The radio adds a LUT value back for each gain setting; a wrong value gives a step in the RSSI where the AGC changes gain | The receive chain with its four gain stages, 1 LSB = 0.5 dB. Only the problem; the 10 entries are explained on page 4 | **Image 1 (to draw):** block diagram RF attenuator, LNA, BQF1, BQF2, RSSI, with a step in the RSSI curve where the AGC changes gain |
| 4 | The 10 calibration factors | 10 values, measured at four gain stages, applied in one place: the RSSI readout. The hardware adds the entries of the gain codes in use; firmware only writes the table once after `rf_init()` | (1) 10 = 1 (RF switch) + 3 (LNA) + 3 (BQF1) + 3 (BQF2); code 0b11 is maximum gain and has no entry; LNA2 is fixed. (2) Correction = sum of one entry per stage, with the worked example: LNA 0b10 and BQF2 0b01 give 12 + 24 = 36, so 18 dB is added back. (3) An error in one entry shows only when that code is in use, which is why each stage is measured alone. (4) One line on what BQF is: biquad filter, the two stages of the baseband filter. Source: `yc/tasks/csem_cal/08_calibration_factors_detail.md` | **Image 2 (exists):** the marked CSEM block diagram `yc/tasks/csem_cal/temp/1_marked_v2.png`, blue = stage measured, orange = where the factors are applied. **Table:** stage, gain codes, LUT entries, count (section 2 of that note). The marked RX data path `temp/2_marked_v2.png` goes to backup page B5 |
| 5 | Cal Method Example: one level sweep per gain setting | `rssi = 2 * level + k`; `LUT = round(k0 - k)` | Gain locked, LUT cleared, level sweep per setting, window of usable readings | **Image 3 (to plot):** RSSI against level for maximum gain and one reduced setting, two parallel lines, the distance between them marked as `k0 - k`, the window shaded. Data: one `step5_*_points.csv` |
| 6 | Test setup | One generator, one board, everything scripted | CMW270 CW source, cable with 7.9 dB path loss, brd2 in the infinite RX test, RSSI register read over HCI | **Image 4 (to draw or photo):** laptop, CMW, cable, board. **Table:** frequency, level range, reads per point, firmware |
| 7 | Approach: one thing per step | Six small steps, each repeated 5 times, each with a pass criterion | Why: the first one-script attempt gave wrong values and could not be debugged | **Table:** step, the one thing it proves, result (from `08_summary.md` section 2) |
| 8 | Steps 1 and 2: the signal path works | With the AGC free the RSSI follows the level at 2.01 to 2.03 LSB per dB | Step 1 in one line (103 in all 100 reads). Step 2 slope and largest distance from the line | **Image 5 (to plot):** RSSI against CMW level, 5 runs overlaid, fitted line. Data: `results/step2/` |
| 9 | Step 3: gain lock and `k0` | The lock works after an RX restart; `k0` repeats within 0.32 LSB; the receiver saturates at RSSI about 75 | Why the CSEM limit of 80 cannot be used here, window limit 64 | **Image 6 (to plot):** RSSI against level with the gain locked, flat top visible, window shaded, both limits (64 and 80) drawn. Data: `results/step3/` |
| 10 | Steps 4 and 5: the 10 LUT values | Measured attenuation repeats within 0.5 LSB; BQF on nominal, LNA +2, RF attenuator -5 | Sweep quality in one line (60 sweeps, slope 1.93 to 2.05) | **Table:** the LUT table of `06_step5_report.md` section 2.1, reduced to setting, measured, proposed, default, change. **Image 7 (to plot):** bar chart, measured minus nominal per entry, with the spread of 5 runs as error bars |
| 11 | Step 6: verification with the AGC free | RMS of the error 0.91 to 0.62 LSB; steps between gain ranges 1 dB to 0.15 dB | Improvement is small because the default was already within 1.2 dB | **Image 8 (to plot):** `rssi - 2 * level` against level, default and calibrated, mean of 5 runs, the four gain ranges marked. Data: `results/step6/`. **Table:** the per-range table of `07_step6_report.md` section 2.2 |
| 12 | Three frequencies: the factors are close | Calibrated at 2402, 2440 and 2480 MHz, all 10 values agree within 1 LSB (0.5 dB). BQF values do not move; LNA is 0.8 LSB lower at 2480 MHz; RF attenuator 0.85 LSB higher at 2402 MHz | Why the band edges (largest distance from f1); runs interleaved, 5 per frequency, 15 of 15 pass; rounded LUTs differ in 2 entries by 1 | **Table:** entry, f1, f2, f3, f2 - f1, f3 - f1 (`12_freq_report.md` section 4). **Image 12 (to plot):** bar chart, f2 - f1 and f3 - f1 per entry. Data: `results/freq1_repeat/`, `freq2/`, `freq3/` |
| 13 | The 2440 MHz LUT also works at the band edges | With the f1 LUT the RMS of the error is 0.62 LSB at 2480 MHz and 0.54 LSB at 2402 MHz, against 0.79 and 0.87 with the default LUT and 0.53 and 0.52 with the own-frequency LUT | One leftover: a 1 LSB step between -31 and -23 dBm at 2480 MHz (LNA). Larger than any LUT effect: the absolute offset changes by 1 dB across the band | **Image 13 (to plot):** two charts side by side, error against level at 2480 MHz and at 2402 MHz, each with three curves (default, f1 LUT, own LUT), mean of 5 runs. Data: `results/freq2/step6_*.csv`, `results/freq3/step6_*.csv`. **Table:** RMS and highest minus lowest gain-range mean, both frequencies, three LUTs (`12_freq_report.md` section 1) |
| 14 | Found on the way | Three things that matter for anyone who measures RSSI on this radio | (1) the gain lock needs an RX restart; (2) an HCI reset does not restore the radio registers; (3) with the AGC free the gain goes down but not up again | **Image 9 (to plot):** the diagnostic of `07_step6_report.md` section 5: first sweep, second sweep, sweep after RX restart. Data: the diagnostic log in `results/step6/method_trials/` |
| 15 | Open points and next steps | What is not covered, and what is needed to close it | RF attenuator entry not exercised (needs the safe input level); one board; absolute offset of about 10 dB, and 1 dB across the band; firmware side (where the LUT is stored and loaded); packets instead of CW | **Table:** open point, what is needed, owner (owner left empty) |

## Backup pages

| Page | Title | Content | Image or table |
|---|---|---|---|
| B1 | Pass criteria of each step | The limits used, with the note that they are my choice and not from CSEM or the requirements | Table from the six reports |
| B2 | Step 4: single readings against sweeps | Step 4 and Step 5 agree within 0.7 LSB; gain codes need no RX restart once the lock is on | Table: drop per setting, Step 4 against Step 5 |
| B3 | `k0` over the afternoon | 202.2 at 14:45, 200.8 at 17:00; does not affect the LUT, does affect the absolute offset; cause not known | **Image 10 (to plot):** `k0` against time of day, from Steps 3, 4 and 5 |
| B4 | Scripts and files | Where the scripts, results and reports are; how to repeat one run | File table from `08_summary.md` section 8 |
| B5 | RX data path and the RSSI readout | Where the AGC picks the gain codes and where the readout adds the LUT entries and subtracts `rssi_readout_offset`; the assumptions in the markers (RF switch not drawn, BQF1 and BQF2 split is our reading) | **Image 11 (exists):** `yc/tasks/csem_cal/temp/2_marked_v2.png`, with the marker table of section 1 of the note |
| B6 | Frequency test: details | The rounded LUT per frequency; the error per entry when the f1 LUT is used at f2 and f3 (worst 1.24 LSB on LNA code 2 at f2, 1.12 LSB on the RF attenuator at f3); `k0` per frequency (200.7, 199.0, 201.1 LSB); the unexplained channel 0 reading at -30 dBm with the gain locked | **Table:** LUT per frequency and error per entry (`12_freq_report.md` section 4). **Table:** `k0` per channel |

## Images to make

| Image | Type | Source | Used on |
|---|---|---|---|
| 1 | Block diagram, drawn by hand | Signal-path diagram in `yc/tasks/csem_cal/03_why_rssi_calibration.md` section 1 | Page 3 |
| 2 | Marked CSEM block diagram (exists) | `temp/1_marked_v2.png`, named in `08_calibration_factors_detail.md` | Page 4 |
| 3 | Line plot | `results/step5/*_points.csv` | Page 5 |
| 4 | Setup sketch or bench photo | To take in the lab | Page 6 |
| 5 | Line plot, 5 runs | `results/step2/*.csv` | Page 8 |
| 6 | Line plot | `results/step3/*.csv` | Page 9 |
| 7 | Bar chart with error bars | `results/step5/*_lut.csv` | Page 10 |
| 8 | Line plot, two curves | `results/step6/*.csv` | Page 11 |
| 9 | Line plot, three curves | Diagnostic log in `results/step6/method_trials/` | Page 14 |
| 10 | Scatter plot | `results/step3/`, `step4/`, `step5/` | Page B3 |
| 11 | Marked CSEM RX data path (exists) | `temp/2_marked_v2.png`, named in `08_calibration_factors_detail.md` | Page B5 |
| 12 | Bar chart, two series | `results/freq1_repeat/`, `freq2/`, `freq3/` `*_lut.csv` | Page 12 |
| 13 | Two line plots, three curves each | `results/freq2/step6_*.csv`, `results/freq3/step6_*.csv` | Page 13 |

- Images 3, 5 to 10, 12 and 13 can be generated by one plotting script from the CSV files.
- Images 1 and 4 have to be drawn or photographed.
- Images 2 and 11 are the marked CSEM figures. The note names them under
  `yc/tasks/csem_cal/temp/`, but that folder is **not on the lab laptop**. They have
  to be copied from the machine where they were made.
- Images 2 and 11 are based on CSEM documents. Check whether they may be shown to
  the audience before using them.

## Open questions for the deck

1. Who is the audience, and how long is the slot?
2. Chinese or English slides?
3. Template: the ADI template `~/saved/adi_ppt_template.pptx` is used (decided 2026-12-03). `ppt_build/to_template.py` moves the generated slides into it.
4. Should page 15 name owners and dates, or only list the open points?
