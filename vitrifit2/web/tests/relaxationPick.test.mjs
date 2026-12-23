import test from "node:test";
import assert from "node:assert/strict";
import {pickRow} from "../src/relaxationPick.ts";

const x={range:[2,0],type:"log",_offset:10,_length:200};
const y={range:[0,4],type:"linear",_offset:30,_length:100};

test("measured IDs survive clipping, identical times, reversed log zoom and missing rows",()=>{
  const trace={x:[0,10,10,10,110],y:[3,1,null,3,3],customdata:[1,6,7,9,10]};
  assert.equal(pickRow({x:110,y:55},trace,x,y),9);
  assert.equal(pickRow({x:110,y:105},trace,x,y),6);
  assert.equal(pickRow({x:10,y:55},trace,x,y),null);
  assert.equal(pickRow({x:110,y:80},trace,x,y),null);
});
