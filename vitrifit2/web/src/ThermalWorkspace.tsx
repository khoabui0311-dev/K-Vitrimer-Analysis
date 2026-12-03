import {useEffect,useRef,useState} from "react";
import StudioWorkspace from "./StudioWorkspace";
import Plot from "react-plotly.js";
import {errorMessage} from "./api";
import {thermalRequest} from "./thermalRoutes";
import {thermalSavedCsv} from "./thermalExport";
import {DMA_UNITS,DmaUnit,DmaScale,modulusDisplay} from "./dmaFigure";
import {SourceConfig,Window,Parent,Verdict,isStale,isPendingSource,reusableUpload,verdictFor,configFromRecord,keepParent,saveBody} from "./thermalBinding";

type Block={first_line:number;last_line:number;n_rows:number;column_count:number;header_cells:string[];header_unit_text:(string|null)[];role_suggestions:Record<string,number|null>;compare_only_columns:number[];issues:number[];columns:{first:number;last:number;min:number;max:number;direction:string}[]};
type Suggestions={status:string;reason:string;encoding?:string;delimiter?:string;decimal_mark?:string;blocks:Block[];warnings?:string[];last_row?:number};
type Direction="heating"|"cooling";
type Pick="window"|"glassy"|"transition";
type Rows={row_start:number;row_end:number};
type Segment={segment_index:number;direction:string;row_start:number;row_end:number;n_points:number;
  temperature_start_c:number;temperature_end_c:number};
type Trace={file_id:string;source_sha256:string;n_rows:number;csv_line:number[];trace:Record<string,number[]>;
  tan_delta_comparison?:{max_absolute_difference?:number;physical_row?:number;warning?:string};
  segments:Segment[];segmenter:{version:string;reversal_threshold_c:number;note:string}};
type Peak={temperature_c:number|null;value:number|null;row_index:number|null;csv_line:number|null;
  is_interior:boolean;is_unique:boolean};
type Onset={valid:boolean;onset_temperature_c:number|null;reason:string|null;caveat:string;
  glassy:{r_squared:number|null;n_points:number};transition:{r_squared:number|null;n_points:number}};
type Saved={analysis_id:string;file_id:string;method:string;parent_id:string|null;label:string|null;source_sha256:string;algorithm_version:string;
  created_at:string;config:Record<string,any>;results:Record<string,any>};

const num=(v:number|null|undefined,digits=2)=>v==null?"not captured":v.toFixed(digits);

export default function ThermalWorkspace({measurementId,technique}:{measurementId:string;technique:"DMA"|"DSC"}) {
  const dma=technique==="DMA";
  const [file,setFile]=useState<File|null>(null);
  const [inputKey,setInputKey]=useState(0);
  // Every picker change gets a fresh token; metadata (name/size/mtime) never identifies file bytes.
  const selections=useRef(0);
  const [selToken,setSelToken]=useState<number|null>(null);
  // Token of the selection that produced the confirmed trace (null when restored from a stored record).
  const [loadedToken,setLoadedToken]=useState<number|null>(null);
  // Stored-but-not-yet-plotted upload kept apart from the confirmed trace so a retry does not re-upload.
  const [uploaded,setUploaded]=useState<{token:number;file_id:string}|null>(null);
  const [suggestions,setSuggestions]=useState<(Suggestions&{file_id:string;kind:string;sheet:string})|null>(null);
  const [issuesConfirmed,setIssuesConfirmed]=useState("");
  const [sourceOpen,setSourceOpen]=useState(true);
  const [confirmed,setConfirmed]=useState("");
  const [guided,setGuided]=useState(false);
  const [info,setInfo]=useState<{kind:string;sheets:string[];encoding_ambiguous?:boolean}|null>(null);
  const [sheet,setSheet]=useState(""),[delimiter,setDelimiter]=useState(","),[decimal,setDecimal]=useState(".");
  const [encoding,setEncoding]=useState("");
  const [first,setFirst]=useState(""),[last,setLast]=useState(""),[previewFrom,setPreviewFrom]=useState("1");
  const [table,setTable]=useState<{last_row:number;column_count:number;preview:{row:number;cells:string[]}[];warnings?:string[]}|null>(null);
  const [mappingOpen,setMappingOpen]=useState(true);
  const [browseOpen,setBrowseOpen]=useState(false);
  const [shownFrom,setShownFrom]=useState(1);
  const [cols,setCols]=useState({temperature_c:"",a:"",b:""});
  const [modulusUnit,setModulusUnit]=useState("");
  const [heatUnit,setHeatUnit]=useState("");
  const [scanRate,setScanRate]=useState("");
  const [threshold,setThreshold]=useState(5);
  // The trace and the source it was parsed with are set together, only after a successful load.
  const [trace,setTrace]=useState<Trace|null>(null);
  const [bound,setBound]=useState<SourceConfig|null>(null);
  const [xAxis,setXAxis]=useState<"row"|"temperature">("temperature");
  const [pick,setPick]=useState<Pick>("window");
  const [window_,setWindow]=useState<Window|null>(null);
  const [glassy,setGlassy]=useState<Rows|null>(null);
  const [transition,setTransition]=useState<Rows|null>(null);
  const [selection,setSelection]=useState<Rows|null>(null);
  const [useOnset,setUseOnset]=useState(false);
  const [parent,setParent]=useState<Parent|null>(null);
  const [label,setLabel]=useState("");
  const [history,setHistory]=useState<Saved[]>([]);
  const [active,setActive]=useState<Saved|null>(null);
  const [verdict,setVerdict]=useState<Verdict|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [figureUnit,setFigureUnit]=useState<DmaUnit>("Pa");
  const [figureScale,setFigureScale]=useState<DmaScale>("log");
  const [showLoss,setShowLoss]=useState(true);
  const columns=():Record<string,string>=>dma?{temperature_c:cols.temperature_c,storage_modulus:cols.a,loss_modulus:cols.b}
    :{temperature_c:cols.temperature_c,heat_flow:cols.a};
  const form=(file_id:string):SourceConfig=>({file_id,columns:columns(),reversal_threshold_c:threshold,
    modulus_unit:modulusUnit,heat_flow_unit:heatUnit,scan_rate_c_min:!dma&&scanRate!==""?Number(scanRate):null,
    ...(guided?{layout:{kind:info?.kind??bound?.layout?.kind??".csv",sheet:sheet||null,
      first_row:Number(first),last_row:Number(last),delimiter,decimal_mark:decimal,...(encoding?{encoding}:{})}}:{})});
  const confirmationKey=JSON.stringify([selToken,form(uploaded?.file_id??bound?.file_id??""),guided]);
  useEffect(()=>{setConfirmed("");setIssuesConfirmed("");},[confirmationKey]);
  const matchingSuggestions=!!suggestions&&suggestions.file_id===uploaded?.file_id&&suggestions.kind===info?.kind&&suggestions.sheet===sheet&&
    (info.kind!==".csv"||suggestions.encoding===encoding)&&suggestions.delimiter===delimiter&&suggestions.decimal_mark===decimal;
  const selectedBlock=matchingSuggestions?suggestions?.blocks.find(b=>b.first_line===Number(first)&&b.last_line===Number(last)):undefined;
  const issueKey=JSON.stringify([confirmationKey,selectedBlock?.issues]);
  const unitsConfirmed=confirmed===confirmationKey&&(!selectedBlock?.issues.length||issuesConfirmed===issueKey);
  const temperatureHint=selectedBlock?.header_unit_text[Number(cols.temperature_c)-1];
  const signalHint=selectedBlock?.header_unit_text[Number(cols.a)-1];
  const pending=isPendingSource(loadedToken,selToken);
  const stale=pending||isStale(bound,form(bound?.file_id??""));
  async function run(task:()=>Promise<void>){
    setBusy(true);setError("");
    try{await task();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  const refresh=async()=>setHistory(await thermalRequest<Saved[]>("history",measurementId));
  useEffect(()=>{let live=true;
    thermalRequest<Saved[]>("history",measurementId).then(h=>{if(live)setHistory(h);}).catch(e=>{if(live)setError(errorMessage(e));});
    return()=>{live=false;};},[measurementId]);
  function showRecord(record:Saved|null){
    setActive(record);setVerdict(null);
    // Display default only: the figure starts in the record's declared source unit (saved values stay in Pa).
    const u=record?.config?.modulus_unit;if(u&&u in DMA_UNITS)setFigureUnit(u as DmaUnit);
  }
  function invalidate(){
    setTrace(null);setBound(null);setSelection(null);setWindow(null);setGlassy(null);setTransition(null);
    setUseOnset(false);showRecord(null);
  }
  /** Returns true only if the trace parsed; on failure nothing from an earlier source stays selectable. */
  async function load(cfg:SourceConfig):Promise<boolean>{
    invalidate();
    try{
      const result=await thermalRequest<Trace>("trace",measurementId,{file_id:cfg.file_id,columns:cfg.columns,reversal_threshold_c:cfg.reversal_threshold_c,...(cfg.layout?{layout:cfg.layout}:{}),...(dma&&cfg.file_id===uploaded?.file_id&&selectedBlock?.compare_only_columns.length===1?{compare_only_column:String(selectedBlock.compare_only_columns[0])}:{})});
      setTrace(result);setBound(cfg);setMappingOpen(false);setParent(p=>keepParent(p,cfg));return true;
    }catch(e){setParent(null);throw e;}
  }
  function pickFile(f:File|null){
    setFile(f);setSelToken(f?++selections.current:null);
    setUploaded(null);                                   // a new selection never inherits an earlier upload
    setMappingOpen(true);setConfirmed("");setSuggestions(null);setSourceOpen(true);setInfo(null);setTable(null);setSheet("");setFirst("");setLast("");setPreviewFrom("1");setEncoding("");setDelimiter(",");setDecimal(".");
    if(f){showRecord(null);setGuided(true);setCols({temperature_c:"",a:"",b:""});setModulusUnit("");setHeatUnit("");}
  }
  async function inspectFile(){
    if(!file||selToken===null)return;
    await run(async()=>{
      setTable(null);setInfo(null);setPreviewFrom("1");setShownFrom(1);invalidate();setLoadedToken(null);
      const data=new FormData();data.append("file",file);
      const res=await thermalRequest<{file_id:string;kind:string;sheets:string[];encodings:string[];encoding_ambiguous:boolean;suggestions:Suggestions}>("files",measurementId,data);
      setSuggestions({...res.suggestions,file_id:res.file_id,kind:res.kind,sheet:res.sheets.length===1?res.sheets[0]:""});
      const enc=res.kind===".csv"?(res.suggestions?.encoding??res.encodings?.[0]??"utf-8-sig"):"";setEncoding(enc);
      setUploaded({token:selToken,file_id:res.file_id});setInfo(res);
      setSheet(res.sheets.length===1?res.sheets[0]:"");
      setGuided(true);setCols({temperature_c:"",a:"",b:""});setModulusUnit("");setHeatUnit("");
      setFirst("");setLast("");
      if(res.sheets.length<=1){
        const selected=res.sheets[0]??null;
        const sep=res.kind===".csv"?(res.suggestions?.delimiter??delimiter):",";
        setDelimiter(sep);setDecimal(res.suggestions?.decimal_mark??".");
        setTable(await thermalRequest("inspect",measurementId,{file_id:res.file_id,sheet:selected,delimiter:sep,from_row:1,...(enc?{encoding:enc}:{})}));
      }
    });
  }
  async function suggestSettings(){
    if(!uploaded||!info)return;
    await run(async()=>{
      const proposal=await thermalRequest<Suggestions>("suggest",measurementId,{file_id:uploaded.file_id,sheet:sheet||null});
      setSuggestions({...proposal,file_id:uploaded.file_id,kind:info.kind,sheet});setConfirmed("");setFirst("");setLast("");setModulusUnit("");setHeatUnit("");setCols({temperature_c:"",a:"",b:""});
      if(proposal.status==="suggested"){
        const enc=info.kind===".csv"?proposal.encoding??"utf-8-sig":"";
        setEncoding(enc);setDelimiter(proposal.delimiter??",");setDecimal(proposal.decimal_mark??".");
        setTable(await thermalRequest("inspect",measurementId,{file_id:uploaded.file_id,sheet:sheet||null,delimiter:proposal.delimiter??",",from_row:1,...(enc?{encoding:enc}:{})}));
        setShownFrom(1);setPreviewFrom("1");
      }
    });
  }
  async function inspectRows(start=previewFrom){
    if(!info||!uploaded)return;
    await run(async()=>{
      const row=Number(start);
      if(!Number.isInteger(row)||row<1||row>50000)throw Error("Enter a whole preview row between 1 and 50,000.");
      setPreviewFrom(String(row));setTable(null);
      setTable(await thermalRequest("inspect",measurementId,{file_id:uploaded.file_id,sheet:sheet||null,delimiter,from_row:row,...(encoding?{encoding}:{})}));
      setShownFrom(row);
    });
  }
  const validMapping=unitsConfirmed&&(dma?!!modulusUnit:!!heatUnit)&&!!cols.temperature_c&&!!cols.a&&(!dma||!!cols.b)&&new Set(Object.values(columns())).size===Object.keys(columns()).length&&(threshold>0)&&
    (!guided||(!!(info||bound?.layout)&&!!(table||bound?.layout)&&!!first&&!!last&&Number.isInteger(Number(first))&&Number.isInteger(Number(last))&&Number(first)>=1&&Number(first)<Number(last)&&(!table||Number(last)<=table.last_row)&&
    (dma?!!modulusUnit:!!heatUnit)&&((info?.kind??bound?.layout?.kind)===".csv"||!!sheet)));
  async function open(){
    if(!file||selToken===null)return;
    const token=selToken;
    await run(async()=>{
      invalidate();setLoadedToken(null);                 // nothing from an earlier source stays selectable
      let id=reusableUpload(uploaded,token);
      if(!id){
        const form_=new FormData();form_.append("file",file);
        id=(await thermalRequest<{file_id:string}>("files",measurementId,form_)).file_id;
        setUploaded({token,file_id:id});
      }
      await load(form(id));setLoadedToken(token);await refresh();
    });
  }
  async function replot(){
    if(!bound)return;
    await run(async()=>{await load(form(bound.file_id));});
  }
  function onSelected(event:any){
    const rows:number[]=(event?.points||[]).map((p:any)=>p.pointIndex).filter((v:any)=>Number.isInteger(v));
    if(rows.length<2){setSelection(null);return;}
    setSelection({row_start:Math.min(...rows),row_end:Math.max(...rows)});
  }
  function applySelection(){
    if(!selection||!trace)return;
    if(pick==="glassy")setGlassy(selection);
    else if(pick==="transition")setTransition(selection);
    else{
      const t=trace.trace.temperature_c;
      setWindow({...selection,direction:t[selection.row_end]>=t[selection.row_start]?"heating":"cooling"});
    }
  }
  function useSegment(s:Segment){
    if(s.direction==="heating"||s.direction==="cooling")
      setWindow({row_start:s.row_start,row_end:s.row_end,direction:s.direction});
  }
  async function analyze(){
    if(!window_||!bound||stale||!unitsConfirmed)return;
    await run(async()=>{
      const onset=useOnset&&glassy&&transition?{glassy,transition}:null;
      const saved=await thermalRequest<Saved>("create",measurementId,saveBody(bound,dma,window_,onset,parent,label));
      showRecord(saved);setParent(null);await refresh();
    });
  }
  async function verify(){
    if(!active)return;
    const requested=active.analysis_id;
    await run(async()=>{
      const v=await thermalRequest<{reproduced:boolean}>("verify",requested);
      setVerdict({analysis_id:requested,text:v.reproduced?"Recomputed from the original file: identical.":"Recomputation differs from the stored record."});
    });
  }
  /** Restore the exact stored source first; the revision is enabled only after that trace loads. */
  async function reanalyzeFrom(record:Saved){
    await run(async()=>{
      const cfg=configFromRecord(record),c=record.config;
      setCols(dma?{temperature_c:cfg.columns.temperature_c,a:cfg.columns.storage_modulus,b:cfg.columns.loss_modulus}
        :{temperature_c:cfg.columns.temperature_c,a:cfg.columns.heat_flow,b:""});
      setModulusUnit(cfg.modulus_unit);setHeatUnit(cfg.heat_flow_unit);
      setScanRate(cfg.scan_rate_c_min==null?"":String(cfg.scan_rate_c_min));setThreshold(cfg.reversal_threshold_c);
      pickFile(null);setInputKey(k=>k+1);setLoadedToken(null);
      const l=cfg.layout;setGuided(!!l);
      if(l){setInfo({kind:l.kind,sheets:l.sheet?[l.sheet]:[]});setSheet(l.sheet??"");
        setFirst(String(l.first_row));setLast(String(l.last_row));setDelimiter(l.delimiter);setDecimal(l.decimal_mark);setEncoding(l.encoding??"");}

      if(!await load(cfg))return;
      const w2=dma?c.onset_windows:c.midpoint_windows&&{glassy:c.midpoint_windows.pre,transition:c.midpoint_windows.post};
      setWindow(c.window);setGlassy(w2?.glassy||null);setTransition(w2?.transition||null);
      setConfirmed("");setUseOnset(!!w2);setParent({id:record.analysis_id,file_id:record.file_id});showRecord(record);
    });
  }
  const t=trace?.trace.temperature_c||[];
  const rows=trace?t.map((_,i)=>i):[];
  const xs=xAxis==="row"?rows:t;
  const shapes:any[]=[];
  const band=(r:Rows|null,color:string)=>{if(r&&trace)shapes.push({type:"rect",xref:"x",yref:"paper",y0:0,y1:1,
    x0:xAxis==="row"?r.row_start:Math.min(t[r.row_start],t[r.row_end]),
    x1:xAxis==="row"?r.row_end:Math.max(t[r.row_start],t[r.row_end]),fillcolor:color,opacity:.18,line:{width:0}});};
  band(window_,"#2f7dd1");band(glassy,"#2e9e5b");band(transition,"#d9822b");
  const series:any[]=!trace?[]:dma
    ?[{x:xs,y:trace.trace.storage_modulus,name:"E′ (raw column)",type:"scattergl",mode:"markers",marker:{size:3}},
      {x:xs,y:trace.trace.loss_modulus,name:"E″ (raw column)",type:"scattergl",mode:"markers",marker:{size:3}}]
    :[{x:xs,y:trace.trace.heat_flow,name:"Heat flow (raw column)",type:"scattergl",mode:"markers",marker:{size:3}}];
  function downloadSavedCsv(){
    if(!active)return;
    try{
      const url=URL.createObjectURL(new Blob([thermalSavedCsv(active)],{type:"text/csv;charset=utf-8"}));
      const a=document.createElement("a");a.href=url;a.download="vitrifit-thermal-"+active.analysis_id+".csv";a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setError(errorMessage(e));}
  }
  function columnExample(i:number){
    if(!table)return "";
    const header=first?table.preview.filter(r=>r.row<Number(first)&&r.cells[i]?.trim()).slice(-2).map(r=>"row "+r.row+": "+r.cells[i]).join(" / "):"";
    const data=table.preview.filter(r=>(!first||r.row>=Number(first))&&(!last||r.row<=Number(last))).map(r=>r.cells[i]).filter(Boolean).slice(0,3).join(" / ");
    return [header? "Above start: "+header:"",data?"Visible: "+data:""].filter(Boolean).join(" · ").slice(0,140);
  }
  const columnField=(key:keyof typeof cols,label:string)=><label className="field">{label}{guided?" number":""}
    {guided&&table?<select value={cols[key]} disabled={busy} onChange={e=>setCols({...cols,[key]:e.target.value})}>
      <option value="">Choose column</option>{Array.from({length:table.column_count},(_,i)=><option key={i} value={String(i+1)}>Column {i+1}{selectedBlock?.header_cells[i]?" · "+selectedBlock.header_cells[i]:columnExample(i)?" · "+columnExample(i):""}</option>)}
    </select>:<input value={cols[key]} disabled={busy} onChange={e=>setCols({...cols,[key]:e.target.value})}/>}</label>;
  const r=active?.results;
  const storageFigure=dma&&r?modulusDisplay(r.storage_modulus_pa,figureUnit,figureScale):null;
  const lossFigure=dma&&r?modulusDisplay(r.loss_modulus_pa,figureUnit,figureScale):null;
  const hiddenFigure=(storageFigure?.hidden??0)+(showLoss?(lossFigure?.hidden??0):0);
  async function chooseBlock(block:Block){
    setFirst(String(block.first_line));setLast(String(block.last_line));setConfirmed("");setIssuesConfirmed("");
    const roles=block.role_suggestions;
    setCols({temperature_c:roles.temperature_c?String(roles.temperature_c):"",a:(dma?roles.storage_modulus:roles.heat_flow)?String(dma?roles.storage_modulus:roles.heat_flow):"",b:dma&&roles.loss_modulus?String(roles.loss_modulus):""});
    setModulusUnit("");setHeatUnit("");
    await inspectRows(String(Math.max(1,block.first_line-1)));setSourceOpen(false);
  }
  const blockLabel=(block:Block)=>{
    const col=block.columns[Number(cols.temperature_c||block.role_suggestions.temperature_c)-1];
    return col?`${col.direction} · ${col.first} → ${col.last} (mapped temperature)`:`${block.column_count} numeric columns`;
  };
  return <section className="thermal-studio" aria-label="Thermal analysis workspace">
    <div className="thermal-title"><h2>{technique} · Import &amp; Data Mapping</h2><span className="hint">Original data preserved</span></div>
    <ol className="workspace-steps" aria-label="Analysis progress"><li>1 Import</li><li className={!trace?"current":""}>2 Confirm mapping</li><li className={trace&&!active?"current":""}>3 Analyse</li><li className={active?"current":""}>4 Review &amp; export</li></ol>
    <StudioWorkspace explorer={<details className="source-drawer" open={sourceOpen} onToggle={e=>setSourceOpen(e.currentTarget.open)}>
      <summary>Source file · {file?.name??(bound?"Stored original":"Choose a file")}</summary>
    <div className="controls">
      <label className="field">CSV file / Excel workbook<input key={inputKey} type="file" accept=".csv,.tsv,.txt,.xls,.xlsx" disabled={busy} onChange={e=>pickFile(e.target.files?.[0]||null)}/></label>
      <button className="primary" disabled={!file||busy} onClick={inspectFile}>Inspect &amp; map file (Excel / text)</button>
      {file&&!/\.xlsx?$/i.test(file.name)&&<button className="subtle" disabled={busy} onClick={()=>{
        invalidate();setConfirmed("");setMappingOpen(true);if(guided){setGuided(false);setInfo(null);setTable(null);setEncoding("");setCols({temperature_c:"",a:"",b:""});setModulusUnit("");setHeatUnit("");}
        else {setGuided(true);setCols({temperature_c:"",a:"",b:""});setModulusUnit("");setHeatUnit("");}
      }}>{guided?"Use legacy CSV header mapping":"Use guided import"}</button>}
    </div>

      {info&&<><button className="subtle" disabled={busy||(info.kind!==".csv"&&!sheet)} onClick={suggestSettings}>Suggest file settings</button><p className="hint">Current file settings: {encoding||"Workbook"} · {delimiter==="\t"?"Tab":delimiter===","?"Comma":"Semicolon"} · decimal {decimal}</p>
      <details><summary>Edit file settings</summary><div className="controls">
        {info.kind!==".csv"?<label className="field">Workbook sheet<select value={sheet} disabled={busy} onChange={e=>{setSheet(e.target.value);setSuggestions(null);setTable(null);setFirst("");setLast("");setCols({temperature_c:"",a:"",b:""});setModulusUnit("");setHeatUnit("");setConfirmed("");}}><option value="">Choose sheet</option>{info.sheets.map(s=><option key={s}>{s}</option>)}</select></label>:
        <><label className="field">Text encoding<select value={encoding||"utf-8-sig"} disabled={busy} onChange={e=>{setEncoding(e.target.value);setTable(null);setFirst("");setLast("");}}><option value="utf-8-sig">UTF-8 (with or without BOM)</option><option value="windows-1252">Windows-1252</option><option value="utf-16">UTF-16 (BOM required)</option></select></label>
        <label className="field">Separator<select value={delimiter} disabled={busy} onChange={e=>{setDelimiter(e.target.value);setTable(null);setFirst("");setLast("");}}><option value=",">Comma</option><option value=";">Semicolon</option><option value={"\t"}>Tab</option></select></label>
        <label className="field">Decimal mark<select value={decimal} disabled={busy} onChange={e=>setDecimal(e.target.value)}><option value=".">Dot</option><option value=",">Comma</option></select></label></>}
        <label className="field">Preview from row<input type="number" min="1" max="50000" value={previewFrom} disabled={busy} onChange={e=>setPreviewFrom(e.target.value)}/></label>
        <button className="subtle" disabled={busy||!uploaded||(info.kind!==".csv"&&!sheet)} onClick={()=>inspectRows()}>Preview rows</button>
      </div>
</details></>}
      {info?.encoding_ambiguous&&<p className="warning">Encoding is ambiguous. Verify the preview and choose manually.</p>}
      {suggestions&&<><h3>Data blocks</h3><p className="hint">{suggestions.reason}</p>{suggestions.warnings?.map((w,i)=><p className="warning" key={i}>{w}</p>)}{suggestions.status==="suggested"&&!matchingSuggestions&&<p className="warning">File settings changed. These proposals are inactive; use manual rows or inspect the file again.</p>}
        <div className="block-list">{suggestions.blocks.map((block,i)=><button key={i} className={first===String(block.first_line)&&last===String(block.last_line)?"selected subtle":"subtle"} disabled={busy||!matchingSuggestions} onClick={()=>chooseBlock(block)}>
          <strong>Block {i+1} · rows {block.first_line}–{block.last_line}</strong><small>{block.n_rows} rows · {blockLabel(block)}</small>
        </button>)}</div></>}
      <p className="hint">No block is selected automatically. All source rows are retained; only the interval you confirm is analysed.</p>
    {history.length>0&&<details><summary>{history.length} saved workspace record{history.length===1?"":"s"}</summary>
      {history.map(h=><div key={h.analysis_id} className="controls">
        <button className="subtle" disabled={busy} onClick={()=>showRecord(h)}>{h.label||h.analysis_id.slice(0,8)} · {h.config.window.direction} {h.config.window.row_start}–{h.config.window.row_end}{h.parent_id?" · revision":""}</button></div>)}</details>}

    </details>} properties={active?<>
      <h3>Saved analysis</h3><p className="hint">{technique} · {active.config.window.direction} · physical rows {active.results.window.csv_line_first}–{active.results.window.csv_line_last}</p>
      <p className="ok-text">Immutable result · original source retained</p>
      {dma?<>        <div className="controls">
          <label className="field">Figure modulus unit<select value={figureUnit} onChange={e=>setFigureUnit(e.target.value as DmaUnit)}>
            {Object.keys(DMA_UNITS).map(u=><option key={u}>{u}</option>)}</select></label>
          <label className="field">Modulus axis<select value={figureScale} onChange={e=>setFigureScale(e.target.value as DmaScale)}>
            <option value="log">Logarithmic</option><option value="linear">Linear</option></select></label>
          <label className="figure-check"><input type="checkbox" checked={showLoss} onChange={e=>setShowLoss(e.target.checked)}/>Show E″</label>
        </div>
</>:<p className="hint">Heat flow: {active.config.heat_flow_unit}</p>}
      <p className="hint">Display changes never modify saved values or CSV exports.</p>
      <button className="subtle" disabled={busy} onClick={verify}>Verify against original file</button>
      <button className="subtle" disabled={busy} onClick={()=>reanalyzeFrom(active)}>Start a revision from this record</button>
      {verdictFor(verdict,active.analysis_id)&&<p className="hint">{verdictFor(verdict,active.analysis_id)}</p>}
    </>:<>
      <h3>{trace?"Analysis properties":"Confirm import"}</h3>
      <p className="hint">{technique} · {dma?"Temperature ramp":"Calorimetry"}</p>
      <label className="unit-confirmation"><input type="checkbox" checked={confirmed===confirmationKey} disabled={busy||!(dma?modulusUnit:heatUnit)} onChange={e=>setConfirmed(e.target.checked?confirmationKey:"")}/>I confirm temperature is °C and the selected signal unit is correct.</label>
      <p className="hint">Signal: {(dma?modulusUnit:heatUnit)||"not confirmed"} · temperature: °C only</p>
      <p className={unitsConfirmed?"ok-text":"hint"}>{unitsConfirmed?"Units confirmed":"No assumed units. Settings changes clear confirmation."}</p>
      {temperatureHint&&<p className={/^(K|°F)$/i.test(temperatureHint)?"warning":"hint"}>Temperature header says [{temperatureHint}]. No temperature conversion is applied; confirm °C only if that is the actual source unit.</p>}
      {signalHint&&<p className={(dma?modulusUnit:heatUnit)&&signalHint!==(dma?modulusUnit:heatUnit)?"warning":"hint"}>Signal header says [{signalHint}]. Your explicit selection controls analysis.</p>}
      {dma&&selectedBlock?.header_unit_text[Number(cols.b)-1]&&selectedBlock.header_unit_text[Number(cols.b)-1]!==modulusUnit&&<p className="warning">E″ header says [{selectedBlock.header_unit_text[Number(cols.b)-1]}]. Confirm the same declared unit applies to both modulus columns; no per-column conversion is applied.</p>}
      {!!selectedBlock?.issues.length&&<label className="unit-confirmation warning"><input type="checkbox" checked={issuesConfirmed===issueKey} onChange={e=>setIssuesConfirmed(e.target.checked?issueKey:"")}/>I inspected physical rows {selectedBlock.issues.join(", ")} outside this block and confirm their exclusion from this analysis.</label>}
      {dma&&<p className="hint">The chosen modulus unit applies to both E′ and E″. tan δ is calculated as E″/E′; source tan δ is compare-only.</p>}
      <details><summary>Advanced segmentation settings</summary><label className="field">Reversal threshold (°C)<input type="number" min=".01" step=".5" value={threshold} onChange={e=>setThreshold(Number(e.target.value))}/></label></details>

      {trace&&<>      <div className="controls">{trace.segments.map(s=><button key={s.segment_index} className="subtle"
        disabled={s.direction!=="heating"&&s.direction!=="cooling"}
        onClick={()=>useSegment(s)}>Segment {s.segment_index+1}: {s.direction}, rows {s.row_start}–{s.row_end} ({s.temperature_start_c.toFixed(1)}→{s.temperature_end_c.toFixed(1)} °C)</button>)}</div>
      <div className="controls">
        <label className="field">Plot x-axis<select value={xAxis} onChange={e=>setXAxis(e.target.value as "row"|"temperature")}>
          <option value="row">Row index</option><option value="temperature">Temperature</option></select></label>
        <label className="field">Box-select sets<select value={pick} onChange={e=>setPick(e.target.value as Pick)}>
          <option value="window">Analysis window</option>
          <option value="glassy">{dma?"Glassy baseline (onset)":"Pre-transition baseline (Tg midpoint)"}</option><option value="transition">{dma?"Transition tangent (onset)":"Post-transition baseline (Tg midpoint)"}</option></select></label>
        <button className="subtle" disabled={!selection} onClick={applySelection}>
          Apply selection{selection?` (rows ${selection.row_start}–${selection.row_end})`:""}</button>
        <label className="field">Direction<select value={window_?.direction??"heating"} disabled={!window_}
          onChange={e=>window_&&setWindow({...window_,direction:e.target.value as Direction})}>
          <option value="heating">heating</option><option value="cooling">cooling</option></select></label>
        <label className="field">Window rows<input readOnly value={window_?`${window_.row_start}–${window_.row_end}`:"not chosen"}/></label>
      </div>
<details><summary>{dma?"Optional onset windows":"Optional Tg midpoint baselines"}</summary>      <label className="figure-check"><input type="checkbox" checked={useOnset} onChange={e=>setUseOnset(e.target.checked)}/>
        {dma?"Also compute the E′ onset from my two windows (glassy rows":"Also compute the Tg midpoint from my two baselines (pre rows"} {glassy?`${glassy.row_start}–${glassy.row_end}`:"–"}, {dma?"transition rows":"post rows"} {transition?`${transition.row_start}–${transition.row_end}`:"–"})</label>
      {!dma&&<p className="warning">DSC: Tg is the half-step-height midpoint between two baselines you select (no onset, no enthalpy). Without both baselines only the maximum heat-flow slope is reported.</p>}
      <div className="controls">
        <label className="field">Label (optional)<input maxLength={120} value={label} onChange={e=>setLabel(e.target.value)}/></label>

      </div>
</details></>}
      {trace&&stale&&<p className="warning" role="status">Source settings or selected file differ from the plot. Replot and re-confirm the analysis window before saving.</p>}
    </>} actions={<>
      {busy&&<p className="loading" role="status">Working…</p>}
      {error&&<p className="warning workspace-error" role="alert">{error}</p>}
      {active&&<button className="primary" disabled={busy} onClick={downloadSavedCsv}>Export saved observations CSV</button>}
      {(!trace||pending)&&<button className="primary" disabled={busy||!file||!validMapping||(guided&&!uploaded)} onClick={open}>Store file and plot</button>}
      {bound&&!pending&&stale&&<button className={stale?"primary":"subtle"} disabled={busy||!validMapping} onClick={replot}>
        {stale?"Replot with these settings (required before saving)":"Re-propose segments"}</button>}

      {trace&&!active&&        <button className="primary" disabled={busy||stale||!unitsConfirmed||!window_||(useOnset&&(!glassy||!transition))} onClick={analyze}>
          {parent?"Save as new revision of the selected record":"Save analysis (new immutable record)"}</button>}
    </>}>
      {!active&&<><details className="mapping-drawer" open={mappingOpen} onToggle={e=>setMappingOpen(e.currentTarget.open)}><summary>{trace?"Review column mapping and original rows":"Data preview and mapping"}</summary>
      {!info&&!bound&&!file&&<p className="workspace-empty">Choose a DMA or DSC measurement file in Source file to inspect its original rows.</p>}
    {(!guided||info||bound?.layout)&&<><h3>Column mapping</h3>
    <div className="controls">
      {guided&&<p className="hint">Review the source columns and choose the signal unit. Temperature must be °C.</p>}
      {columnField("temperature_c","Temperature column")}
      {columnField("a",dma?"E′ column":"Heat-flow column")}
      {dma&&columnField("b","E″ column")}
      {dma?<label className="field">Modulus unit<select value={modulusUnit} onChange={e=>setModulusUnit(e.target.value)}>
          <option value="">Choose unit</option>{["Pa","kPa","MPa","GPa"].map(u=><option key={u}>{u}</option>)}</select></label>
        :<><label className="field">Heat-flow unit<select value={heatUnit} onChange={e=>setHeatUnit(e.target.value)}>
          <option value="">Choose unit</option>{["mW","W","W/g","mW/mg"].map(u=><option key={u}>{u}</option>)}</select></label>
          <label className="field">Scan rate (°C/min, optional)<input type="number" min=".001" step=".5" value={scanRate} onChange={e=>setScanRate(e.target.value)}/></label></>}
    </div></>}
      {guided&&info&&<>      {table&&<><p className="hint">Last physical row: {table.last_row} · {table.column_count} columns. {table.preview.length?<>Showing rows {table.preview[0].row}–{table.preview[table.preview.length-1].row}.</>:"No rows at this position."} Select only numeric data rows using Start/End, then confirm columns and units.</p>
        <details open={browseOpen} onToggle={e=>setBrowseOpen(e.currentTarget.open)}><summary>Browse original rows</summary><div className="controls">
          <button className="subtle" disabled={busy||!uploaded} onClick={()=>inspectRows("1")}>Preview first rows</button>
          <button className="subtle" disabled={busy||!uploaded} onClick={()=>inspectRows(String(Math.max(1,table.last_row-11)))}>Preview last rows</button>
          <button className="subtle" disabled={busy||!uploaded||!first||!Number.isInteger(Number(first))||Number(first)<1||Number(first)>table.last_row} onClick={()=>inspectRows(String(Math.max(1,Number(first)-6)))}>Preview around selected start</button>
          <button className="subtle" disabled={busy||!uploaded||shownFrom<=1} onClick={()=>inspectRows(String(Math.max(1,shownFrom-12)))}>Previous 12 rows</button>
          <button className="subtle" disabled={busy||!uploaded||shownFrom+12>table.last_row} onClick={()=>inspectRows(String(shownFrom+12))}>Next 12 rows</button>
        </div></details><p className="hint">Selected data interval: {first||"start not chosen"} – {last||"end not chosen"}. Preview navigation does not change the selected rows, columns or units.</p>
        <div className="preview-table"><table className="results"><thead><tr><th>Row</th>{Array.from({length:table.column_count},(_,i)=><th key={i}>{selectedBlock?.header_cells[i]||("Column "+(i+1))}</th>)}</tr></thead><tbody>{table.preview.map(r=><tr key={r.row} className={((first&&r.row===Number(first))||(last&&r.row===Number(last))||(first&&last&&r.row>=Number(first)&&r.row<=Number(last)))?"selected-row":undefined}><th>{r.row} <button className="subtle" disabled={busy} aria-label={"First data row "+r.row} onClick={()=>setFirst(String(r.row))}>Start</button> <button className="subtle" disabled={busy} aria-label={"Last data row "+r.row} onClick={()=>setLast(String(r.row))}>End</button></th>{Array.from({length:table.column_count},(_,i)=><td key={i}>{r.cells[i]??""}</td>)}</tr>)}</tbody></table></div></>}
      <div className="controls"><label className="field">First data row<input type="number" min="1" max="50000" value={first} disabled={busy} onChange={e=>setFirst(e.target.value)}/></label>
      <label className="field">Last data row<input type="number" min="2" max="50000" value={last} disabled={busy} onChange={e=>setLast(e.target.value)}/></label></div></>}
      {table?.warnings?.map((warning,i)=><p key={i} className="warning">{warning}</p>)}
      </details>
      {trace?.tan_delta_comparison&&<p className="hint">Source tan δ comparison only: {trace.tan_delta_comparison.warning??`maximum |source − E″/E′| = ${trace.tan_delta_comparison.max_absolute_difference?.toPrecision(6)} at physical row ${trace.tan_delta_comparison.physical_row}`}. Analysis always derives E″/E′.</p>}
      {trace&&<><h3>Raw preview · not yet analysed</h3>      <Plot data={series} layout={{autosize:true,dragmode:"select",selectdirection:"h",shapes,
        margin:{l:65,r:20,t:40,b:45},legend:{orientation:"h",y:1.2,x:0},
        xaxis:{title:{text:xAxis==="row"?"Row index (0-based data rows)":"Temperature (°C)"}},
        yaxis:{title:{text:dma?"Raw modulus ("+(bound?.modulus_unit??modulusUnit)+")":"Heat flow ("+(bound?.heat_flow_unit??heatUnit)+")"},type:dma?"log":"linear"}} as any}
        onSelected={onSelected} onDeselect={()=>setSelection(null)}
        useResizeHandler style={{width:"100%",height:"clamp(210px, 32vh, 300px)"}} config={{responsive:true,displaylogo:false}}/>
      <p className="hint">Blue = analysis window{dma?", green = glassy baseline, orange = transition tangent":", green = pre-transition baseline, orange = post-transition baseline"}. Raw columns are plotted exactly as stored; unit conversion happens only in the saved analysis.</p>
</>}
      </>}
    {active&&r&&<div className="profile-analysis">
{dma?(        <Plot data={[{x:r.temperature_c,y:storageFigure?.y,name:"E′",type:"scatter",mode:"lines",connectgaps:false,line:{color:"#1766a7",width:2.5}},
          ...(showLoss?[{x:r.temperature_c,y:lossFigure?.y,name:"E″",type:"scatter",mode:"lines",connectgaps:false,line:{color:"#387c74",dash:"dot",width:2}}]:[]),
          {x:r.temperature_c,y:r.tan_delta,name:"tan δ",type:"scatter",mode:"lines",yaxis:"y2",line:{color:"#a44824",dash:"dash",width:2.5}}] as any}
          layout={{autosize:true,margin:{l:65,r:65,t:40,b:45},legend:{orientation:"h",y:1.2,x:0},
            paper_bgcolor:"#fff",plot_bgcolor:"#fff",font:{family:"Arial",size:12,color:"#111"},
            xaxis:{title:{text:"Temperature (°C)"},showline:true,linecolor:"#111",ticks:"outside"},
            yaxis:{title:{text:"Modulus ("+figureUnit+")"},type:figureScale,showline:true,linecolor:"#1766a7",ticks:"outside"},
            yaxis2:{title:{text:"tan δ"},overlaying:"y",side:"right",type:"linear",showgrid:false,showline:true,linecolor:"#a44824",ticks:"outside"}} as any}
          useResizeHandler style={{width:"100%",height:"clamp(210px, 32vh, 300px)"}} config={{responsive:true,displaylogo:false,toImageButtonOptions:{format:"svg",filename:"vitrifit-dma-"+active.analysis_id,width:1200,height:800,scale:1}}}/>):(        <Plot data={[{x:r.temperature_c,y:r.heat_flow,name:"Heat flow",type:"scatter",mode:"lines"}] as any}
          layout={{autosize:true,margin:{l:75,r:20,t:20,b:65},xaxis:{title:{text:"Temperature (°C)"}},
            yaxis:{title:{text:"Heat flow ("+r.heat_flow_unit+")"}}} as any}
          useResizeHandler style={{width:"100%",height:"clamp(210px, 32vh, 300px)"}} config={{responsive:true,displaylogo:false,toImageButtonOptions:{format:"svg",filename:"vitrifit-dsc-"+active.analysis_id,width:1200,height:800,scale:1}}}/>)}

      <h3>{active.label||"Analysis"} · {r.window.direction} rows {r.window.row_start}–{r.window.row_end} ({r.window.n_points} points, CSV lines {r.window.csv_line_first}–{r.window.csv_line_last})</h3>
      <details><summary>Record and source provenance</summary><p className="hint">Record <code>{active.analysis_id}</code>{active.parent_id&&<> · revises <code>{active.parent_id}</code></>} · file SHA-256 <code>{active.source_sha256}</code></p></details>
      {dma?<>
        <p className="muted">T<sub>α</sub> (observed tan δ peak; not Tg): {r.tan_delta_peak.temperature_c==null?"not captured (no unique interior maximum)":
          `${num(r.tan_delta_peak.temperature_c)} °C, tan δ ${num(r.tan_delta_peak.value,3)} at row ${r.tan_delta_peak.row_index} (CSV line ${r.tan_delta_peak.csv_line})`}</p>
        <p className="muted">Observed E″ peak: {r.loss_modulus_peak.temperature_c==null?"not captured":`${num(r.loss_modulus_peak.temperature_c)} °C at row ${r.loss_modulus_peak.row_index}`}</p>
        {r.storage_modulus_onset&&(r.storage_modulus_onset as Onset).valid&&<p className="muted">E′ onset (tangent intersection of your two windows): {num((r.storage_modulus_onset as Onset).onset_temperature_c)} °C ·
          R² {num((r.storage_modulus_onset as Onset).glassy.r_squared,4)} / {num((r.storage_modulus_onset as Onset).transition.r_squared,4)}</p>}
        {r.storage_modulus_onset&&!(r.storage_modulus_onset as Onset).valid&&<p className="warning">No onset reported: {(r.storage_modulus_onset as Onset).reason}</p>}
        {r.storage_modulus_onset&&<p className="hint">{(r.storage_modulus_onset as Onset).caveat}</p>}
        <p className="hint">Display settings only. E′ and E″ use the left axis; tan δ is dimensionless on the right. Use the figure toolbar to download SVG. The saved analysis and peak results are unchanged.</p>
        {hiddenFigure>0&&<p className="warning">{hiddenFigure} modulus value(s) cannot be displayed in this unit/scale and appear as gaps; saved points are unchanged. Use linear to show zero; use Pa if display conversion underflows.</p>}

      </>:<>
        <p className="muted">Largest |dQ/dT| in this window at {num(r.max_abs_heat_flow_slope.temperature_c)} °C (row {r.max_abs_heat_flow_slope.row_index}) — not a Tg.
          Heat-flow sign convention: {r.heat_flow_sign_convention}.</p>
        {r.dsc_midpoint&&(r.dsc_midpoint.valid
          ?<p className="muted">Tg (midpoint, half step height): {num(r.dsc_midpoint.midpoint_temperature_c)} °C · step {num(r.dsc_midpoint.step_height,4)} {r.dsc_midpoint.step_height_unit} ·
            baseline R² {num(r.dsc_midpoint.pre.r_squared,4)} / {num(r.dsc_midpoint.post.r_squared,4)}</p>
          :<p className="warning">No Tg midpoint reported: {r.dsc_midpoint.reason}</p>)}
        {r.dsc_midpoint&&<p className="hint">{r.dsc_midpoint.caveat}</p>}

      </>}
      <p className="warning">{String(r.warning)}</p>
      <p className="hint">CSV exports the saved window in file order with source row and SHA-256. DMA is in Pa (tan δ dimensionless); DSC retains its declared heat-flow unit. Figure display settings never affect CSV.</p>
    </div>}

      {active&&<button className="subtle" onClick={()=>{showRecord(null);setMappingOpen(true);}}>Return to mapping and raw plot</button>}
      {trace&&<details><summary>Original file and parsing details</summary><p className="hint">Original file SHA-256 <code>{trace.source_sha256}</code> · {trace.n_rows} rows · {trace.segmenter.version} · reversal threshold {trace.segmenter.reversal_threshold_c} °C.</p><pre>{JSON.stringify(bound,null,2)}</pre></details>}
    </StudioWorkspace>
  </section>;
}
