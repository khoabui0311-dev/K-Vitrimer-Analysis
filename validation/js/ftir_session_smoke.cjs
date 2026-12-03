const assert=require("node:assert/strict");
const {createHash}=require("node:crypto");
const {saveSession,openSession}=require(process.argv[2]);
const hash=x=>createHash("sha256").update(x).digest("hex");
const cfg={encoding:"utf-8",delimiter:",",decimal_mark:".",header_rows:"0",axis_unit:"cm-1",signal_type:"absorbance"};
async function preview(file,settings){
  const raw=Buffer.from(await file.arrayBuffer()), sha=hash(raw);
  const canonical={...settings,header_rows:Number(settings.header_rows)};
  const sorted=Object.fromEntries(Object.entries(canonical).sort(([a],[b])=>a.localeCompare(b,"en")));
  const token=hash(Buffer.concat([Buffer.from("ftir-workspace-v1\0"),Buffer.from(sha,"hex"),Buffer.from(JSON.stringify(sorted))]));
  return {raw_sha256:sha,source_token:token,point_count:3,axis_orientation:"descending",axis:[3,2,1],signal:[0,1,0],physical_lines:[1,2,3],import_warnings:[]};
}
const session=s=>new File([JSON.stringify(s)],"session.json");
(async()=>{
  const files=[new File(["3,0\r\n2,1\r\n1,0\r\n"],"A.csv"),new File(["3,0\n2,2\n1,0\n"],"B.csv")];
  const pins=await Promise.all(files.map(async (file,i)=>({id:"trace_"+(i+1),label:file.name,settings:cfg,preview:await preview(file,cfg),file})));
  const encoded=await saveSession(pins),saved=JSON.parse(encoded);
  const restored=await openSession(new File([encoded],"test.json"),preview);
  assert.equal(restored.length,2);
  for(let i=0;i<2;i++){
    assert.deepEqual(restored[i].preview,pins[i].preview);
    assert.deepEqual(Buffer.from(await restored[i].file.arrayBuffer()),Buffer.from(await files[i].arrayBuffer()));
    assert.deepEqual(restored[i].settings,cfg);
    assert.equal(restored[i].label,pins[i].label);
  }
  async function reject(mutate,pattern){const s=structuredClone(saved);mutate(s);await assert.rejects(openSession(session(s),preview),pattern);}
  await reject(s=>s.traces[1].raw_base64=Buffer.from("3,1\n2,2\n1,0\n").toString("base64"),/digests/);
  await reject(s=>s.traces[0].settings.header_rows="1",/digests/);
  await reject(s=>s.traces[0].raw_sha256="x",/digest/);
  await reject(s=>s.traces[0].raw_base64="!!!!");
  await reject(s=>s.traces[0].preview={},/structure/);
  await reject(s=>s.traces.push(s.traces[0]),/already pinned/);
  await reject(s=>s.traces[0].settings.axis_unit="nm",/settings/);
  await reject(s=>s.traces[0].label="<script>",/label/);
  await reject(s=>s.schema="future",/schema/);
  await reject(s=>s.traces=[],/count/);
  await reject(s=>s.traces=Array(9).fill(s.traces[0]),/count/);
  await assert.rejects(saveSession([]),/requires/);
  const mismatched=structuredClone(saved);mismatched.traces[1].settings.signal_type="transmittance_percent";
  const p=await preview(files[1],mismatched.traces[1].settings);mismatched.traces[1].source_token=p.source_token;
  await assert.rejects(openSession(session(mismatched),preview),/identical declared/);
  const mapped={...cfg,layout:{footer_rows:2,column_count:4,axis_column:3,signal_column:2}};
  const mappedPin={...pins[0],settings:mapped,preview:await preview(files[0],mapped)};
  const savedMapped=JSON.parse(await saveSession([mappedPin]));
  const reopened=await openSession(session(savedMapped),preview);
  assert.deepEqual(reopened[0].settings,mapped);
  for(const layout of [{...mapped.layout,axis_column:2},{...mapped.layout,footer_rows:-1},
    {...mapped.layout,column_count:65},{...mapped.layout,footer_rows:"2"},{...mapped.layout,extra:1},null]){
    const bad=structuredClone(savedMapped);bad.traces[0].settings.layout=layout;
    await assert.rejects(openSession(session(bad),preview),/layout|structure/);
  }
  const changed=structuredClone(savedMapped);changed.traces[0].settings.layout.footer_rows=1;
  await assert.rejects(openSession(session(changed),preview),/digests/);
  const legacyEncoding={...cfg,encoding:"windows-1252"};
  const legacyFile=new File([Buffer.from([0xc9,10,51,44,48,10,50,44,49,10,49,44,48,10])],"encoded.csv");
  const encodedPin={...pins[0],file:legacyFile,settings:legacyEncoding,preview:await preview(legacyFile,legacyEncoding)};
  const encodedRestored=await openSession(new File([await saveSession([encodedPin])],"session.json"),preview);
  assert.deepEqual(encodedRestored[0].settings,legacyEncoding);
  assert.deepEqual(Buffer.from(await encodedRestored[0].file.arrayBuffer()),Buffer.from(await legacyFile.arrayBuffer()));
  for(const be of [false,true]){
    const text=Buffer.from("Échantillon\r\n3,0\r\n2,1\r\n1,0\r\n","utf16le");
    const bytes=Buffer.concat([be?Buffer.from([0xfe,0xff]):Buffer.from([0xff,0xfe]),be?Buffer.from(text).swap16():text]);
    const file=new File([bytes],"utf16.dpt"),settings={...cfg,encoding:"utf-16",header_rows:"1"};
    const pin={...pins[0],file,settings,preview:await preview(file,settings)};
    const encoded=await saveSession([pin]);
    assert.equal(JSON.parse(encoded).schema,"vitrifit-ftir-session-v1");
    const restored=await openSession(new File([encoded],"session.json"),preview);
    assert.deepEqual(restored[0].settings,settings);
    assert.deepEqual(Buffer.from(await restored[0].file.arrayBuffer()),bytes);
    const edited=JSON.parse(encoded);edited.traces[0].settings.encoding="utf-8";
    await assert.rejects(openSession(session(edited),preview),/digests/);
    edited.traces[0].settings.encoding="utf-16-le";
    await assert.rejects(openSession(session(edited),preview),/settings/);
  }
  const renamed=[{...pins[1],label:"After treatment"},{...pins[0],label:"Pristine"}];
  const reopenedOrder=await openSession(new File([await saveSession(renamed)],"session.json"),preview);
  assert.deepEqual(reopenedOrder.map(p=>p.label),["After treatment","Pristine"]);
  assert.deepEqual(reopenedOrder.map(p=>p.preview.raw_sha256),renamed.map(p=>p.preview.raw_sha256));
  console.log("FTIR session roundtrip, byte/digest, strict schema, overlay guards: PASS");
})().catch(e=>{console.error(e);process.exitCode=1;});
