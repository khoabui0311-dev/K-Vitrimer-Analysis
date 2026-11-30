// Exercise the actual TS route helper and actual api() fetch prefix/method.
const assert=require("node:assert/strict");
const {thermalRequest}=require(process.argv[2]);
(async()=>{
  const calls=[];
  global.fetch=async (url,options)=>{
    calls.push({url,...options});
    return new Response(JSON.stringify({ok:true}),{status:200});
  };
  const raw=new FormData();raw.append("file",new Blob(["a,b\n1,2"]),"synthetic.csv");
  await thermalRequest("files","m-1",raw);
  await thermalRequest("inspect","m-1",{file_id:"f-1"});
  await thermalRequest("trace","m-1",{file_id:"f-1"});
  await thermalRequest("history","m-1");
  await thermalRequest("create","m-1",{file_id:"f-1"});
  await thermalRequest("verify","a-1");
  assert.deepEqual(calls.map(({url,method})=>[method,url]),[
    ["POST","/api/v2/measurements/m-1/thermal/workspace/files"],
    ["POST","/api/v2/measurements/m-1/thermal/workspace/inspect"],
    ["POST","/api/v2/measurements/m-1/thermal/workspace/trace"],
    ["GET","/api/v2/measurements/m-1/thermal/workspace/analyses"],
    ["POST","/api/v2/measurements/m-1/thermal/workspace/analyses"],
    ["GET","/api/v2/thermal/workspace/analyses/a-1/verify"],
  ]);
  assert.equal(calls[0].body,raw);
  assert.equal(calls[1].body,JSON.stringify({file_id:"f-1"}));
  assert.equal(calls[3].body,undefined);
  assert.equal((await thermalRequest("history","m/test")).ok,true);
  assert.match(calls.at(-1).url,/m%2Ftest/);
  console.log("PASS actual thermal UI request helper: /api/v2, method, body and encoded ID");
})().catch(e=>{console.error(e);process.exitCode=1;});
