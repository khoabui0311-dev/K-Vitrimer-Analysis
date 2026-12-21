import test from "node:test";
import assert from "node:assert/strict";
import {timeDisplay} from "../src/timeDisplay.ts";
import {trimRegion} from "../src/trimRegion.ts";
import {pickRow} from "../src/relaxationPick.ts";

for(const [unit,divisor] of [["s",1],["min",60],["h",3600]]) {
  test(unit+" changes only displayed times and round trips measured trim bounds",()=>{
    const source=Object.freeze([0,31,60,3600]);
    const axis=timeDisplay(unit);
    const x=axis.values(source);
    assert.deepEqual(x,[0,31/divisor,60/divisor,3600/divisor]);
    assert.deepEqual(x.map(v=>axis.seconds(v,source)),source);
    assert.equal(axis.seconds(1.25),1.25*divisor);
    const {trimShapes}=trimRegion(x[1],x[3]);
    assert.equal(axis.seconds(trimShapes[0].x0,source),31);
    assert.equal(axis.seconds(trimShapes[0].x1,source),3600);
    const trace={x,y:[4,3,2,1],customdata:[1,3,6,9]};
    const plot=(max)=>({range:[0,max],type:"linear",_offset:0,_length:120});
    assert.equal(pickRow({x:60,y:60},trace,plot(120/divisor),plot(4)),6);
    assert.equal(axis.label("Time"),"Time ("+unit+")");
    assert.deepEqual(source,[0,31,60,3600]);
  });
}
