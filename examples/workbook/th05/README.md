# TH-05 synthetic DSC example

`DSC-Cycles.csv` is artificial: first heating, first cooling and second heating between 0 and 220 °C at 10 °C/min, for a
5 mg specimen. Total heat flow in mW, endotherm up, one row every 0.5 °C. Set A to **Temperature** and B to **Heat flow**,
then choose **DSC** in the workbook toolbar.

Construction: Cp is 1.2 J/(g·K) and rises linearly by 0.3 J/(g·K) between 55 and 65 °C. Melting is a triangle 20 K wide
and 0.5 W/g high at 180 °C on both heating scans. Cold crystallization is a triangle 20 K wide and 0.25 W/g high at 110 °C
on the second heating only.

| Task | Selection | Expected |
|---|---|---|
| Thermal cycles | All three passes | First heating rows 1–441, first cooling 442–881, second heating 882–1321 |
| Glass transition | First heating, pre baseline 20–50 °C, post 70–100 °C, transition 57–63 °C, 5 mg, 10 °C/min | Midpoint 60, onset 55, endset 65 °C, apparent ΔCp 0.3 J/(g·K) |
| Melting | Either heating, 165–195 °C | Peak 180 °C, ΔH 30 J/g |
| Cold crystallization | Second heating, 95–125 °C | Peak 110 °C, ΔH −15 J/g |

Endothermic values are positive. Onset and endset use the operational definition `dsc_tg_two_tangent_onset_endset_v1`,
which awaits scientific approval. DSC Tg is not the DMA α-relaxation temperature.
