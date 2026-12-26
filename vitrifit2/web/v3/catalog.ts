/** The start screen: every method in its order, with its name, what it gives, and a sketch of its curve. Methods that are not built yet are only named. */
export const CATALOG: {kind: string; name: string; gives: string; sketch: string}[] = [
  {kind: "stress_relaxation", name: "Stress relaxation", gives: "Relaxation time, Arrhenius and VFT, activation energy", sketch: "M4 8 C22 9 26 32 60 36"},
  {kind: "dma", name: "DMA", gives: "Storage and loss modulus, tan δ, glass transition", sketch: "M4 8 H22 C34 8 32 34 44 34 H60 M4 37 H24 C31 37 31 14 35 14 S39 37 46 37 H60"},
  {kind: "tensile", name: "Tensile", gives: "Modulus, strength, strain at break, toughness", sketch: "M4 38 L16 16 C24 8 40 12 56 7 V14"},
  {kind: "rheology", name: "Rheology", gives: "Frequency and strain sweeps, crossover, viscosity", sketch: "M4 38 C24 28 38 14 60 12 M4 26 C24 22 42 18 60 24"},
  {kind: "dsc", name: "DSC", gives: "Glass transition, melting and crystallization", sketch: "M4 16 H16 L22 21 H34 C40 21 41 38 44 38 S47 21 52 21 H60"},
  {kind: "tga", name: "TGA", gives: "Mass loss, decomposition onset, DTG, residue", sketch: "M4 8 H28 C38 8 36 35 46 35 H60"},
  {kind: "ftir", name: "IR", gives: "Spectra, bands, band ratios and comparison", sketch: "M4 10 H14 L17 34 L20 10 H32 L34 24 L37 10 L40 38 L44 10 H60"},
  {kind: "actuation", name: "LCE actuation", gives: "Length against temperature, actuation strain per cycle", sketch: "M4 10 H18 C32 10 30 36 44 36 H60 M44 36 C28 36 26 10 12 10"},
];
export const nameOf = (kind: string) => CATALOG.find(m => m.kind === kind)?.name ?? kind;
