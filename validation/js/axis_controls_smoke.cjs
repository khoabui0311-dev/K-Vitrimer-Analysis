const assert=require('node:assert/strict');
const {axisDefaults,displayValues,buildPlot,initialPlotSettings,selectedSourceRows,unitFactor}=require(process.argv[2]);
function axisLayout(a){const s=initialPlotSettings('x',['y']);s.x={...s.x,...a};const v=buildPlot(s,[{id:'one',label:'One',sourceRows:[0,1],variables:[{id:'x',name:'X',unit:'1',values:[1,100]},{id:'y',name:'Y',unit:'1',values:[1,2]}]}]);if(v.errors.length)throw Error(v.errors.join(' '));return v.axes.xaxis;}
const log={...axisDefaults(),scale:'log',rangeMode:'manual',min:'100',max:'10000',tickSpacing:'100'};
assert.deepEqual(axisLayout(log).range,[2,4]);
assert.equal(axisLayout(log).dtick,'L100');
assert.deepEqual(axisLayout({...log,reverse:true}).range,[4,2]);
for(const patch of [{min:'0'},{min:'-1'},{min:'10001'},{max:'100'},{max:'Infinity'},{min:''},{tickSpacing:'0'},{tickSpacing:'-1'},{tickSpacing:'1e-300'}])assert.throws(()=>axisLayout({...log,...patch}));
const raw=Object.freeze([-1,0,1,100,Infinity,Number.MIN_VALUE]);
assert.deepEqual(displayValues(raw,{scale:'log'},1000).y,[null,null,.001,.1,null,null]);
assert.deepEqual(displayValues(raw,{scale:'linear'}).y,[-1,0,1,100,null,Number.MIN_VALUE]);
assert.equal(unitFactor('Pa','MPa'),1e-6);assert.equal(unitFactor('mW','W'),.001);
assert.throws(()=>unitFactor('W','W/g'));
const ds={id:'saved',label:'DMA',sourceRows:[8,9,10],physicalRows:[23,24,25],variables:[
  {id:'t',name:'Temperature',unit:'°C',values:[20,40,60]},
  {id:'ep',name:'E′',unit:'Pa',values:[1e9,1e8,0]},
  {id:'epp',name:'E″',unit:'Pa',values:[1e8,1e7,-1]},
  {id:'tan',name:'tan δ',unit:'dimensionless',values:[.1,.2,.3]}]};
const snapshot=JSON.stringify(ds),settings=initialPlotSettings('t',['ep','epp'],['tan'],true);
settings.y1.unit='MPa';settings.y2.scale='log';
const view=buildPlot(settings,[ds]);
assert.deepEqual(view.errors,[]);assert.equal(view.data.length,3);
assert.deepEqual(view.data[0].y,[1000,100,null]);
assert.equal(view.axes.yaxis2.type,'log');assert.equal(view.data[2].yaxis,'y2');
assert.deepEqual(view.data[0].customdata,[[8,23],[9,24],[10,25]]);
assert.deepEqual(selectedSourceRows([view.data[0],{customdata:[9,24]},{customdata:[8,23]},{customdata:[9,24]}]),{row_start:8,row_end:9});
assert.equal(selectedSourceRows([{customdata:[9,24]},{customdata:[9,24]}]),null);
assert.ok(view.warnings.some(w=>w.includes('zero/negative')));
view.data[0].x[0]=999;view.data[0].y[0]=999;view.data[0].customdata[0][0]=999;
assert.equal(JSON.stringify(ds),snapshot);
const incompatible=structuredClone(settings);incompatible.y1.variables.push('tan');
assert.ok(buildPlot(incompatible,[ds]).errors.some(e=>e.includes('Incompatible')));
const ftir=initialPlotSettings('t',['tan'],[],false,true);
assert.equal(buildPlot(ftir,[ds]).axes.xaxis.autorange,'reversed');
assert.equal(JSON.stringify(ds),snapshot);
const ticks=structuredClone(settings);ticks.x.tickSpacing='1';
const wide=structuredClone(ds);wide.id='wide';wide.variables[0].values=[20,40,1e9];
assert.ok(buildPlot(ticks,[ds,wide]).errors.some(e=>e.includes('1000 intervals')));
const disjoint=structuredClone(ds),near=structuredClone(ds);disjoint.id='far';
near.variables[0].values=[0,.5,1];disjoint.variables[0].values=[1e6,1e6+.5,1e6+1];ticks.x.tickSpacing='.001';
assert.ok(buildPlot(ticks,[near,disjoint]).errors.some(e=>e.includes('1000 intervals')));
const shifted=structuredClone(ds);shifted.variables[1].displayOffset=2;shifted.variables[1].unshiftedValues=[1e9-2,1e8-2,-2];
const offsetView=buildPlot(settings,[shifted]);
assert.match(offsetView.axes.yaxis.title.text,/display offset/);
assert.match(offsetView.data[0].meta.offsetDisclosure,/Y offset 0.000002/);
assert.match(offsetView.data[0].hovertemplate,/Unshifted/);
console.log('PASS universal axes: actual-unit log limits/ticks, invalid ranges, independent dual axes, unit compatibility, gaps, immutable arrays and source-row identity');
