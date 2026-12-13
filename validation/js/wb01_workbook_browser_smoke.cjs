// WB-01 browser smoke (Demonstrations A, B, C + research entrance). Needs a running app on 127.0.0.1:8000 with a
// throw-away VITRIFIT2_DATA_DIR (it creates a synthetic project). Run: node validation/js/wb01_workbook_browser_smoke.cjs
// Optional: SCALE=2 OUT=<dir> for screenshots (default ./shots must exist).
const {chromium}=require('playwright');const fs=require('fs');
const EX='/home/user/K-Vitrimer-Analysis/examples/workbook/';
const SCALE=+(process.env.SCALE||1), OUT=process.env.OUT||'shots';
const log=(...a)=>console.log(...a);
const plotY=p=>p.evaluate(()=>[...document.querySelectorAll('.wb-plot .js-plotly-plot')].map(gd=>gd.data.map(t=>({name:t.name,n:t.y.length,y0:t.y.slice(0,3)}))));
(async()=>{
 const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:1500,height:1000},deviceScaleFactor:SCALE,permissions:['clipboard-read','clipboard-write']});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>m.type()==='error'&&errs.push(m.text()));
 // synthetic research library target (temporary data dir)
 const proj=await (await ctx.request.post('http://127.0.0.1:8000/api/projects',{data:{name:'Demo vitrimer series (synthetic)'}})).json();
 const samp=await (await ctx.request.post(`http://127.0.0.1:8000/api/projects/${proj.id}/samples`,{data:{name:'VIT-A1'}})).json();
 await p.goto('http://127.0.0.1:8000/');
 await p.getByRole('button',{name:'Workbook'}).first().click();
 await p.screenshot({path:OUT+'/00_start.png'});
 // ---------------- A: stress relaxation by paste
 await p.getByRole('button',{name:/Paste from Excel or Origin/}).click();
 await p.evaluate(t=>navigator.clipboard.writeText(t),fs.readFileSync(EX+'stress_relaxation_160C_paste.txt','utf8'));
 await p.getByLabel('Paste area').click(); await p.keyboard.press('Control+V');
 await p.getByLabel('Imported dataset name').fill('Stress relaxation 160 °C');
 await p.screenshot({path:OUT+'/A1_paste_confirm.png'});
 await p.getByRole('button',{name:'Create dataset and plot'}).click();
 await p.getByLabel('Quantity column A').fill('Time');
 await p.getByLabel('Quantity column B').fill('Relaxation modulus');
 await p.getByLabel('Log X').check();
 await p.waitForTimeout(700);
 log('A plot', JSON.stringify(await plotY(p)));
 await p.screenshot({path:OUT+'/A2_relaxation_plot.png'});
 await p.getByLabel('Row 6 column B').fill('1.2');
 await p.waitForTimeout(700);
 log('A after edit row 6 -> 1.2', JSON.stringify(await p.evaluate(()=>document.querySelector('.wb-plot .js-plotly-plot').data[0].y[5])));
 await p.getByLabel('Row 6 column B').focus();
 await p.screenshot({path:OUT+'/A3_value_edited.png'});
 // ---------------- B: DMA from XLSX with sheet choice
 await p.getByLabel('Open data file').setInputFiles(EX+'dma_temperature_sweep.xlsx');
 await p.getByLabel('Sheet').waitFor();
 log('B first sheet shown', await p.getByLabel('Sheet').inputValue());
 await p.getByLabel('Sheet').selectOption('DMA sweep');
 await p.waitForFunction(()=>document.querySelector('[aria-label="Sheet"]').value==='DMA sweep'&&document.querySelectorAll('.wb-preview tbody tr').length>5);
 await p.screenshot({path:OUT+'/B1_xlsx_sheet_choice.png'});
 await p.getByRole('button',{name:'Create dataset and plot'}).click();
 for (const [c,q] of [['A','Temperature'],['B','Storage modulus'],['C','Loss modulus'],['D','Loss factor (tan δ)']]) await p.getByLabel('Quantity column '+c).fill(q);
 await p.getByLabel('Log Y').check();
 await p.waitForTimeout(700);
 log('B plot', JSON.stringify(await plotY(p)));
 await p.screenshot({path:OUT+'/B2_storage_modulus_vs_T.png'});
 await p.getByLabel('Y Loss modulus').check();
 await p.waitForTimeout(700);
 log('B plot + loss modulus', JSON.stringify(await plotY(p)));
 await p.screenshot({path:OUT+'/B3_add_loss_modulus.png'});
 // tan delta on the right axis via the column's plot role
 await p.getByLabel('Plot role column D').selectOption('y2');
 await p.getByLabel('Log Y').check();
 await p.waitForTimeout(700);
 log('B plot + tan d right', JSON.stringify(await plotY(p)));
 await p.screenshot({path:OUT+'/B4_tan_delta_right_axis.png'});
 // ---------------- C: dataset management
 await p.getByRole('tab',{name:/Stress relaxation 160/}).click();
 const relax={b6:await p.getByLabel('Row 6 column B').inputValue(),qB:await p.getByLabel('Quantity column B').inputValue(),uB:await p.getByLabel('Unit column B').inputValue()};
 log('C relaxation tab intact', JSON.stringify(relax));
 await p.getByRole('tab',{name:/DMA sweep/}).click();
 const dma={qD:await p.getByLabel('Quantity column D').inputValue(),uA:await p.getByLabel('Unit column A').inputValue(),a1:await p.getByLabel('Row 1 column A').inputValue(),rows:await p.locator('.wb-meta').innerText()};
 log('C DMA tab intact', JSON.stringify(dma));
 // a second relaxation curve with units in the headers, overlaid on the first
 await p.getByLabel('Open data file').setInputFiles(EX+'stress_relaxation_180C.csv');
 await p.getByText('Take units from names').click();
 await p.getByLabel('Imported dataset name').fill('Stress relaxation 180 °C');
 await p.screenshot({path:OUT+'/C1_units_from_names.png'});
 await p.getByRole('button',{name:'Create dataset and plot'}).click();
 await p.getByLabel('Quantity column A').fill('Time');
 await p.getByLabel('Quantity column B').fill('Relaxation modulus');
 await p.getByRole('tab',{name:/Stress relaxation 160/}).click();
 await p.getByText(/Overlay other datasets/).click();
 await p.getByLabel('Overlay Stress relaxation 180 °C').check();
 await p.getByLabel('Log X').check();
 await p.waitForTimeout(700);
 log('C overlay', JSON.stringify(await plotY(p)), await p.locator('.wb-plot .warning').allInnerTexts());
 await p.screenshot({path:OUT+'/C2_overlay_two_datasets.png'});
 // save to the research library
 await p.getByRole('toolbar',{name:'Workbook actions'}).getByRole('button',{name:'Library'}).click();
 await p.getByLabel('Library project').selectOption(proj.id);
 await p.getByLabel('Library sample').selectOption(samp.id);
 await p.getByRole('button',{name:'Save to library'}).click();
 await p.getByRole('status').waitFor();
 log('C saved:', await p.getByRole('status').innerText());
 await p.screenshot({path:OUT+'/C3_saved.png'});
 // close and reopen from the library
 p.once('dialog',d=>d.accept());
 await p.getByRole('button',{name:'Close Stress relaxation 160 °C'}).click();
 log('tabs after close', await p.getByRole('tab').allInnerTexts());
 await p.locator('.wb-saved').getByRole('button',{name:'Stress relaxation 160 °C'}).click();
 await p.waitForTimeout(500);
 const re={b6:await p.getByLabel('Row 6 column B').inputValue(),qA:await p.getByLabel('Quantity column A').inputValue(),qB:await p.getByLabel('Quantity column B').inputValue(),uB:await p.getByLabel('Unit column B').inputValue(),status:await p.locator('.wb-meta').innerText()};
 log('C reopened', JSON.stringify(re));
 await p.screenshot({path:OUT+'/C4_reopened_from_library.png'});
 // Research entrance: same workspace, sample context
 await p.getByRole('button',{name:'Research Workspace',exact:true}).click();
 await p.waitForTimeout(500);
 await p.getByLabel('Project',{exact:true}).selectOption({label:'Demo vitrimer series (synthetic)'});
 await p.waitForTimeout(500);
 await p.locator('summary',{hasText:'Unassigned'}).first().click();
 await p.locator('button[data-sample-id]',{hasText:'VIT-A1'}).first().click();
 await p.getByRole('button',{name:'Workbook',exact:true}).click();
 await p.getByRole('toolbar',{name:'Workbook actions'}).getByRole('button',{name:'Library'}).click();
 await p.locator('.wb-saved').getByRole('button',{name:'Stress relaxation 160 °C'}).click();
 await p.waitForTimeout(700);
 log('R research reopen', await p.locator('.wb-context').innerText(), await p.locator('.wb-meta').innerText());
 await p.screenshot({path:OUT+'/R1_research_workbook.png'});
 // back to Quick Analysis: temporary work is still there
 await p.getByRole('button',{name:'Quick Analysis',exact:true}).click();
 await p.getByRole('button',{name:'Workbook'}).first().click();
 log('Q tabs after switching tools', await p.getByRole('tab').allInnerTexts());
 log('errors', errs);
 await b.close();})();
