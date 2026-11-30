// CL-35: FTIR layout opt-in helpers and session compatibility.
// Run after compiling vitrifit2/web/src/{ftirLayout,ftirSession,ftirComparison}.ts to CommonJS:
//   node validation/js/ftir_layout_smoke.cjs <dir-with-compiled-js>
const assert=require("node:assert/strict");
const path=require("node:path");
const {createHash}=require("node:crypto");
const dir=process.argv[2];
const L=require(path.join(dir,"ftirLayout.js"));
const {saveSession,openSession}=require(path.join(dir,"ftirSession.js"));
const hash=x=>createHash("sha256").update(x).digest("hex");
const six={encoding:"utf-8",delimiter:",",decimal_mark:".",header_rows:"0",axis_unit:"cm-1",signal_type:"absorbance"};

// declaredLayout: defaults -> nothing; canonical strings; strict refusals
assert.deepEqual(L.declaredLayout(L.DEFAULT_LAYOUT,","),{});
assert.deepEqual(L.declaredLayout({...L.DEFAULT_LAYOUT,footer_rows:""},","),{});
assert.deepEqual(L.declaredLayout({...L.DEFAULT_LAYOUT,footer_rows:"02",quote:"double"},";"),{footer_rows:"2",quote:"double"});
assert.deepEqual(L.declaredLayout({...L.DEFAULT_LAYOUT,map_columns:true,column_count:"4",axis_column:"2",signal_column:"3"},","),
  {column_count:"4",axis_column:"2",signal_column:"3"});
for(const bad of [{footer_rows:"-1"},{footer_rows:"1.5"},{footer_rows:"1001"},{quote:"single"},{trailing_delimiter:"yes"},
  {map_columns:true,column_count:"4",axis_column:"2",signal_column:"2"},{map_columns:true,column_count:"4",axis_column:"5",signal_column:"1"},
  {map_columns:true,column_count:"1",axis_column:"1",signal_column:"2"},{map_columns:true,column_count:"",axis_column:"1",signal_column:"2"}])
  assert.throws(()=>L.declaredLayout({...L.DEFAULT_LAYOUT,...bad},","),undefined,JSON.stringify(bad));
assert.throws(()=>L.declaredLayout({...L.DEFAULT_LAYOUT,trailing_delimiter:"ignore_one_empty"},"whitespace"),/whitespace/);

// apiSettings: legacy body is exactly the six keys; opt-ins become typed values
assert.deepEqual(L.apiSettings(six),{...six,header_rows:0});
assert.deepEqual(L.apiSettings({...six,footer_rows:"2",quote:"double",trailing_delimiter:"ignore_one_empty",column_count:"4",axis_column:"2",signal_column:"3"}),
  {...six,header_rows:0,footer_rows:2,quote:"double",trailing_delimiter:"ignore_one_empty",columns:{column_count:4,axis:2,signal:3}});

// checkStoredLayout: canonical only
L.checkStoredLayout({...six},",");
L.checkStoredLayout({...six,footer_rows:"1"},",");
for(const bad of [{footer_rows:"01"},{footer_rows:"0"},{footer_rows:1},{column_count:"4",axis_column:"2"},{quote:"none"},{trailing_delimiter:"refuse"}])
  assert.throws(()=>L.checkStoredLayout({...six,...bad},","),undefined,JSON.stringify(bad));

// round trip of layoutFrom/declaredLayout
const stored={...six,footer_rows:"3",column_count:"5",axis_column:"1",signal_column:"4"};
const back=L.declaredLayout(L.layoutFrom(stored),",");
assert.deepEqual({...six,...back},stored);

// sessions: mock backend preview computing the token from the API body (declared keys only)
async function preview(file,settings){
  const raw=Buffer.from(await file.arrayBuffer()),sha=hash(raw);
  const body=L.apiSettings(settings);
  const canon=JSON.stringify(Object.fromEntries(Object.entries(body).sort(([a],[b])=>a<b?-1:1)));
  const token=hash(Buffer.concat([Buffer.from("ftir-workspace-v1\0"),Buffer.from(sha,"hex"),Buffer.from(canon)]));
  return {raw_sha256:sha,source_token:token,point_count:3,axis_orientation:"descending",axis:[3,2,1],signal:[0,1,0],physical_lines:[1,2,3],import_warnings:[]};
}
(async()=>{
  const fileA=new File(["3,0,\n2,1,\n1,0,\nEND\n"],"A.csv"),fileB=new File(["3,0\n2,2\n1,0\n"],"B.csv");
  const sA={...six,trailing_delimiter:"ignore_one_empty",footer_rows:"1"};
  const pins=[{id:"trace_1",label:"A.csv",settings:sA,preview:await preview(fileA,sA),file:fileA},
              {id:"trace_2",label:"B.csv",settings:{...six},preview:await preview(fileB,six),file:fileB}];
  const json=await saveSession(pins),saved=JSON.parse(json);
  assert.deepEqual(Object.keys(saved.traces[1].settings).sort(),Object.keys(six).sort());     // legacy trace stays six keys
  const restored=await openSession(new File([json],"s.json"),preview);
  assert.deepEqual(restored.map(p=>p.settings),[sA,six]);
  // a hand-written pre-CL-35 session (six keys only) still opens
  const old={schema:"vitrifit-ftir-session-v1",traces:[{label:"B.csv",settings:six,raw_sha256:pins[1].preview.raw_sha256,
    source_token:pins[1].preview.source_token,raw_base64:Buffer.from("3,0\n2,2\n1,0\n").toString("base64")}]};
  assert.equal((await openSession(new File([JSON.stringify(old)],"old.json"),preview)).length,1);
  // tampering with an opt-in changes the token -> refused; unknown or non-canonical keys -> refused
  async function reject(mut,re){const s=structuredClone(saved);mut(s);await assert.rejects(openSession(new File([JSON.stringify(s)],"t.json"),preview),re);}
  await reject(s=>s.traces[0].settings.footer_rows="2",/digests/);
  await reject(s=>delete s.traces[0].settings.trailing_delimiter,/digests/);
  await reject(s=>s.traces[0].settings.footer_rows="01",/canonical/);
  await reject(s=>s.traces[0].settings.layout="x",/structure/);
  await reject(s=>s.traces[0].settings.column_count="3",/column mapping/);
  console.log("PASS: FTIR layout opt-ins canonical form, API body, strict session validation, legacy session compatibility");
})().catch(e=>{console.error(e);process.exitCode=1;});
