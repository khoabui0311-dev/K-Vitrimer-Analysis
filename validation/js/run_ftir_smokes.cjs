// Cross-platform runner: use only the locked local TypeScript compiler.
const {mkdtempSync,readdirSync,rmSync}=require("node:fs");
const {tmpdir}=require("node:os");
const {resolve,join}=require("node:path");
const {execFileSync}=require("node:child_process");
const root=resolve(__dirname,"../..");
const web=join(root,"vitrifit2","web");
const tmp=mkdtempSync(join(tmpdir(),"vitrifit-ftir-"));
function node(args){execFileSync(process.execPath,args,{cwd:root,stdio:"inherit"});}
try{
  node([join(web,"node_modules","typescript","bin","tsc"),
    join(web,"src","ftirWavenumberSelection.ts"),join(web,"src","ftirComparison.ts"),join(web,"src","ftirSession.ts"),join(web,"src","thermalRoutes.ts"),join(web,"src","dmaFigure.ts"),join(web,"src","thermalExport.ts"),join(web,"src","axisControls.ts"),
    "--rewriteRelativeImportExtensions","--target","es2022","--module","commonjs","--resolveJsonModule","--esModuleInterop","--skipLibCheck","--outDir",tmp]);
  node(["--experimental-strip-types","--test",join(web,"src","thermalBinding.test.mjs")]);
  node([join(__dirname,"axis_controls_smoke.cjs"),join(tmp,"axisControls.js")]);
  node(["--experimental-strip-types","--test",join(root,"tests","js","cl49_axis_contract.test.mjs")]);
  const units=join(web,"tests");
  node(["--experimental-strip-types","--test",...readdirSync(units).filter(f=>f.endsWith(".test.mjs")).map(f=>join(units,f))]);
  for(const [test,compiled] of [["ftir_wavenumber_selection_smoke.cjs","ftirWavenumberSelection.js"],["ftir_comparison_smoke.cjs","ftirComparison.js"],["ftir_session_smoke.cjs","ftirSession.js"],["thermal_routes_smoke.cjs","thermalRoutes.js"],["dma_figure_smoke.cjs","dmaFigure.js"],["thermal_export_smoke.cjs","thermalExport.js"]]){
    node([join(__dirname,test),join(tmp,compiled)]);
  }
}finally{rmSync(tmp,{recursive:true,force:true});}
