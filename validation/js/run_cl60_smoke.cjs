// Standalone CL-60 runner (same pattern as run_cl43_smoke.cjs): compile the formulation-row
// helper with the locked local TypeScript compiler into a temp dir, then run its smoke.
const {mkdtempSync,rmSync}=require("node:fs");
const {tmpdir}=require("node:os");
const {resolve,join}=require("node:path");
const {execFileSync}=require("node:child_process");
const root=resolve(__dirname,"../..");
const web=join(root,"vitrifit2","web");
const tmp=mkdtempSync(join(tmpdir(),"vitrifit-cl60-"));
function node(args){execFileSync(process.execPath,args,{cwd:root,stdio:"inherit"});}
try{
  node([join(web,"node_modules","typescript","bin","tsc"),join(web,"src","formulationRows.ts"),
    "--target","es2022","--module","commonjs","--strict","--skipLibCheck","--outDir",tmp]);
  node([join(__dirname,"formulation_rows_smoke.cjs"),join(tmp,"formulationRows.js")]);
}finally{rmSync(tmp,{recursive:true,force:true});}
