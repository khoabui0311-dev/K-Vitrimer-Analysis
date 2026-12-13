# TH-01 synthetic thermal sweeps

Open the CSV files in **Quick Analysis → Workbook**. Use row 1 for names and row 2 for units. Declare the quantities below in the sheet, or choose each blank mapping explicitly in DMA or DSC. The instrument, specimen and event type cannot be inferred from these files. All examples are constructed, with no research data.

## DMA

For both DMA files declare **Temperature**, **Storage modulus**, **Loss modulus** and **Loss factor** in order. A uses °C, MPa, MPa and 1. B uses K, Pa, Pa and %. Its transition is 10 °C warmer. Loss modulus is the product of storage and tan δ.

1. Choose **DMA → Tan δ peak · measured**, enable **Show E′ on a separate axis** and drag across 35–150 °C. Click a dashed limit to activate it, then drag to fine-tune. Click a measured point to check a candidate peak. **Analyze** requires a unique interior maximum.
2. **Pin for comparison**, switch the dataset and analyze the same method. The measured tan δ peaks are 0.635 at 85 and 95 °C. Derived E″/E′ should give the same peak. E″ has its own maximum.
3. On B, **Storage at temperature** at 135 °C gives 12.014990 MPa. **Rubbery interval · storage** over 125–155 °C gives median 12.004295 MPa and mean 12.026618 MPa. Both are sample statistics. The interval needs a physical justification.
4. For **Storage modulus onset**, select the low-temperature glassy line and the decreasing transition line separately. Inspect both fitted lines. Their intersection uses log10(E′ in Pa) versus temperature. This definition differs from either loss peak.

## DSC

Declare column A as **Temperature**. Choose **Endotherm up** and a constant scan speed of 10 °C/min for these examples. Drag to select a pass in acquisition order. For cooling, keep a positive speed and set the direction to cooling.

| File | Column B | Operation and expected result |
| --- | --- | --- |
| DSC-Step.csv | Heat flow, mW | Select 30–130 °C. Choose pre and post baseline windows of 35–55 and 105–125 °C. Check apparent ΔCp and supply 10 mg. The step spans 70–90 °C. Its half-height midpoint is 80 °C, with a 1 mW step and 0.600 J/(g·K) apparent ΔCp. |
| DSC-Melt.csv | Mass-normalized heat flow, W/g | Select **Melting peak**, then 65–135 °C. Confirm the straight endpoint baseline and enable window ΔH. The maximum is 100 °C and ΔH is +180 J/g. |
| DSC-Cooling.csv | Mass-normalized heat flow, W/g | Choose **Crystallization peak** over 135–65 °C, with the same baseline. The minimum relative to the baseline is at 100 °C. ΔH is −180 J/g. |

The step uses VitriFit's extrapolated pre/post lines and half-step crossing. Apparent ΔCp is the post-minus-pre change in endotherm-positive specific power at this crossing divided by absolute scan rate. On cooling, both the ramp sign and the order of the hot and cold states reverse. For total heat flow, mW divided by mg gives W/g. Never mass-normalize a second time.

Peak calculations reuse the CL-17 straight-line residual and signed trapezoid operation. The operator assigns the event and endpoints. The marker is the unique interior maximum in the event direction relative to the chord. Integrate endotherm-positive residuals over absolute temperature increments in acquisition order, retaining the sign of opposite excursions. Divide by the constant scan speed in K/s. Each triangle has height 1.5 W/g and width 40 K, giving 30 W·K/g before division by 1/6 K/s.

These are operational estimates for calibrated traces. Overlapping events, instrument lag, drift and varying scan rates need separate assessment. No automatic glass or peak onset/endset is inferred for DSC. E′ midpoint and endset are also deferred. The synthetic checks do not qualify a real experiment.

## Keep and publish a result

Choose **Library**, a project and sample, then a specimen and **Save result**. Each save keeps a workbook revision and its analysis settings, conditions, warnings and coordinates. **Saved revisions** reopens the snapshot. **Adjust region** allows a new analysis. **Send to Figure Studio** transfers curves, constructions and markers. Use **Save new figure** to keep a composition, then export the figure or its numerical JSON. Quick Analysis can also send a temporary result directly to Figure Studio.
