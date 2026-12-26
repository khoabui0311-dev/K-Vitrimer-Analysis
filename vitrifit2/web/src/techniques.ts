import type {WorkbookTechnique} from "./ThermalPlot";

/** What a person can choose in Quick Analysis. Every entry opens a tool that already exists; none sets a unit, a method or a
 * parameter. "needs" repeats the column quantities that the tool asks for. */
export type WorkbookTool = "relaxation" | "rheology" | "plot" | WorkbookTechnique;
export type Technique = {id:string; label:string; description:string; opens:string; open:{workbook:WorkbookTool}|{mechanical:"dma"|"tensile"};
  other?:{label:string; tab:"FTIR"|"TGA"}|{label:string; workbook:WorkbookTool}};

export const TECHNIQUES:Technique[] = [
  {id:"relaxation",label:"Stress relaxation",description:"Relaxation times, model fits and Arrhenius or VFT kinetics",opens:"Workbook",open:{workbook:"relaxation"}},
  {id:"dma",label:"DMA",description:"E′, E″ and tan δ ramps, isothermal holds, cycles, frequencies and replicates",opens:"DMA & Tensile Studio",open:{mechanical:"dma"},
    other:{label:"One scan, saved with a specimen",workbook:"DMA"}},
  {id:"tensile",label:"Tensile",description:"Modulus, strength, break, cyclic tests and replicates",opens:"DMA & Tensile Studio",open:{mechanical:"tensile"}},
  {id:"dsc",label:"DSC",description:"Glass transition, melting, crystallization and heating cycles",opens:"Workbook",open:{workbook:"DSC"}},
  {id:"tga",label:"TGA",description:"Mass loss, onset and DTG peaks",opens:"Workbook",open:{workbook:"TGA"},other:{label:"File preview, not saved to the library",tab:"TGA"}},
  {id:"ftir",label:"FTIR",description:"Spectra, bands, areas and overlays",opens:"Workbook",open:{workbook:"FTIR"},other:{label:"File preview, not saved to the library",tab:"FTIR"}},
  {id:"rheology",label:"Rheology",description:"Amplitude and frequency sweeps",opens:"Workbook",open:{workbook:"rheology"}},
  {id:"plot",label:"Plot data",description:"Curves, bars, histograms and up to three Y axes from any columns",opens:"Workbook",open:{workbook:"plot"}},
];

export const TOOL_GUIDE:Record<WorkbookTool,{label:string;needs:string}> = {
  relaxation:{label:"Stress relaxation",needs:"One dataset per temperature, with a time and a relaxation modulus column. You enter or confirm the temperature of each dataset."},
  rheology:{label:"Rheology",needs:"G′ and G″ with a strain or stress amplitude (amplitude sweep), or with a frequency (frequency sweep)."},
  DMA:{label:"DMA",needs:"A temperature column with tan δ, E′ or E″."},
  DSC:{label:"DSC",needs:"A temperature and a heat flow column."},
  TGA:{label:"TGA",needs:"A temperature and a mass column."},
  FTIR:{label:"FTIR",needs:"A wavenumber and a signal column (absorbance or transmittance)."},
  plot:{label:"Plot columns",needs:"Any numeric columns. No analysis is run."},
};
