import {useContext,useMemo,useState} from "react";
import {AxisFields} from "./AxisProperties";
import {errorMessage} from "./api";
import {remembered,styleFor} from "./figureMemory";
import {usePreview} from "./usePreview";
import {autoSize} from "./figureDraft";
import {initial} from "./FigureComposer";
import {SendPlot,type Axis,type AxisSide,type YSide} from "./figureTransfer";
import {BarFields,HistogramFields,PlacementFields} from "./PlotFields";
import {barsOn,buildPlotFromColumns,newDraft,newSeries,nextId,proposeAxes,sideNames,splitBy,typeNames,usedRows,usedSides,withProposal,Y_SIDES,type PlotDraft,type PlotType,type SeriesDraft} from "./genericPlot";
import {columnLabel,type WbDataset} from "./workbookModel";

const TYPES:PlotType[]=["line","scatter","linesymbol","step","bar","histogram"];

/** Plots any columns of the open sheets. The preview is the publication renderer itself, and nothing is stored or
 * sent before "Open in Figure Studio". */
export default function PlotBuilder({datasets,active,draft:kept,setDraft}:{datasets:WbDataset[];active:string;draft?:PlotDraft;setDraft:(d:PlotDraft)=>void}) {
  const send=useContext(SendPlot), sheet=datasets.find(d=>d.key===active)??datasets[0];
  const [first]=useState(()=>newDraft(sheet));
  const draft=kept??first;
  const [note,setNote]=useState("");
  const built=useMemo(()=>buildPlotFromColumns(draft,datasets),[draft,datasets]);
  const {plot}=built, histogram=draft.type==="histogram", categories=!histogram&&draft.positions==="category";
  const design=useMemo(()=>plot&&JSON.parse(JSON.stringify({columns:1,panels:[{kind:"snapshot",snapshot:plot,legend:plot.traces.length>1,legend_position:"best"}],
    style:{...initial.style,...autoSize(1),pub_text_mode:"scientific",pub_dpi:300,pub_transparent:false,...styleFor(1,remembered())}})),[plot]);
  const key=JSON.stringify(design)??"";
  const {seen,error:problem,valid:fresh}=usePreview(design??undefined,key,!!plot), valid=!!plot&&fresh;
  const proposal=useMemo(()=>proposeAxes(draft,datasets),[draft,datasets]);

  const patch=(p:Partial<PlotDraft>)=>{setNote("");setDraft({...draft,...p});};
  const edit=(id:string,p:Partial<SeriesDraft>)=>patch({series:draft.series.map(s=>s.id===id?{...s,...p}:s)});
  const axis=(side:AxisSide,p:Partial<Axis>)=>patch({axes:{...draft.axes,[side]:{...draft.axes[side],...p}}});
  const hasBars=!histogram&&draft.series.some(s=>(s.type||draft.type)==="bar");
  const type=(value:PlotType)=>patch({type:value,series:draft.series.map(s=>({...s,type:""})),
    // Limits, scales and units belong to the axes of the old plot type.
    ...((value==="histogram")!==histogram?{axes:{}}:{})});
  return <section className="pb" aria-label="Plot columns">
    <div className="pb-top fs-row">
      <label className="field">Plot type<select aria-label="Plot type" value={draft.type} onChange={e=>type(e.target.value as PlotType)}>{TYPES.map(t=><option key={t} value={t}>{typeNames[t]}</option>)}</select></label>
      {!histogram&&<label className="field">X values<select aria-label="X values" value={draft.positions} onChange={e=>patch({positions:e.target.value as PlotDraft["positions"],axes:{...draft.axes,x:undefined}})}>
        <option value="number">Numbers, at their value</option><option value="category">Categories, evenly spaced</option></select></label>}
      <button type="button" className="link-button" onClick={()=>patch(newDraft(sheet))}>Start again from “{sheet?.title}”</button>
      {send&&<button type="button" className="primary pb-open" title="Style, save and export it there. This selection stays here." disabled={!valid} onClick={()=>send({plot:design!.panels[0].snapshot,name:datasets.find(d=>d.key===draft.series[0].sheet)?.title||"Plot"})}>Open in Figure Studio</button>}
    </div>
    <div className="pb-table"><table><thead><tr><th>Sheet</th>{!histogram&&<th>{categories?"Category":"X"}</th>}<th>{histogram?"Values":"Y"}</th>{!histogram&&<th>Error</th>}<th>Rows</th>{!histogram&&<><th>Draw as</th><th>Y axis</th></>}<th>Label</th><th/></tr></thead>
      <tbody>{draft.series.map((s,i)=>{
        const own=datasets.find(d=>d.key===s.sheet), n=" "+(i+1);
        const columns=(value:string,label:string,set:(v:string)=>void,empty:string,row=false)=>{
          const known=!value||value==="row"&&row||own?.columns.some(c=>c.key===value);
          return <select aria-label={label+n} aria-invalid={!known} value={value} onChange={e=>set(e.target.value)}><option value="">{empty}</option>{!known&&<option value={value}>Removed column</option>}
            {row&&<option value="row">Row number</option>}{own?.columns.map((c,j)=><option key={c.key} value={c.key}>{columnLabel(c,j)}{c.unit?" ("+c.unit+")":""}</option>)}</select>;
        };
        const curve=(s.type||draft.type)!=="bar";
        return <tr key={s.id}>
          <td><select aria-label={"Sheet"+n} aria-invalid={!own} value={s.sheet} onChange={e=>edit(s.id,{...newSeries(datasets.find(d=>d.key===e.target.value),s.id),type:s.type,axis:s.axis})}>
            {!own&&<option value={s.sheet}>Closed sheet</option>}{datasets.map(d=><option key={d.key} value={d.key}>{d.title||"Untitled"}</option>)}</select></td>
          {!histogram&&<td>{columns(s.x,categories?"Category column":"X column",x=>edit(s.id,{x}),"Choose…",!categories)}</td>}
          <td>{columns(s.y,histogram?"Values column":"Y column",y=>edit(s.id,{y}),"Choose…")}</td>
          {!histogram&&<td>{columns(s.yerr,"Error column",yerr=>edit(s.id,{yerr,...(yerr?{}:{yminus:""})}),"None")}
            {s.yerr&&<label className="pb-more">Lower, if different{columns(s.yminus,"Lower error column",yminus=>edit(s.id,{yminus}),"Same")}</label>}
            {curve&&!categories&&(s.xerr||s.yerr)&&<label className="pb-more">X error{columns(s.xerr,"X error column",xerr=>edit(s.id,{xerr}),"None")}</label>}</td>}
          <td><input aria-label={"Rows"+n} value={s.rows} placeholder={own?"All, 1-"+usedRows(own):"All"} onChange={e=>edit(s.id,{rows:e.target.value})}/></td>
          {!histogram&&<><td><select aria-label={"Draw as"+n} value={s.type} onChange={e=>edit(s.id,{type:e.target.value as SeriesDraft["type"]})}><option value="">{typeNames[draft.type]}</option>
            {TYPES.filter(t=>t!=="histogram"&&t!==draft.type).map(t=><option key={t} value={t}>{typeNames[t]}</option>)}</select></td>
          <td><select aria-label={"Y axis"+n} value={s.axis} onChange={e=>edit(s.id,{axis:e.target.value as YSide})}>{Y_SIDES.map(a=><option key={a} value={a}>{sideNames[a]}</option>)}</select></td></>}
          <td><input aria-label={"Label"+n} value={s.label} maxLength={140} placeholder="Column name" onChange={e=>edit(s.id,{label:e.target.value})}/></td>
          <td className="pb-actions">{own&&s.y&&<select aria-label={"Split"+n} value="" title="One curve for each entry of a column" onChange={e=>{
            try{setDraft(splitBy(draft,s.id,own,e.target.value));setNote("");}catch(x){setNote(errorMessage(x));}}}><option value="">Split by…</option>{own.columns.map((c,j)=><option key={c.key} value={c.key}>{columnLabel(c,j)}</option>)}</select>}
            <button type="button" className="fs-delete" disabled={draft.series.length<2} aria-label={"Remove curve"+n} onClick={()=>patch({series:draft.series.filter(v=>v!==s)})}>✕</button></td></tr>;
      })}</tbody></table></div>
    <button type="button" className="subtle" disabled={draft.series.length>=80} onClick={()=>{const last=draft.series[draft.series.length-1];patch({series:[...draft.series,{...last,id:nextId(draft),y:"",yerr:"",yminus:"",xerr:"",label:""}]});}}>+ Add curve</button>
    {hasBars&&<BarFields options={draft.bars} change={p=>patch({bars:{...draft.bars,...p}})}/>}
    {histogram&&<HistogramFields options={draft.histogram} unit={plot?.histogram?.unit??datasets.find(d=>d.key===draft.series[0]?.sheet)?.columns.find(c=>c.key===draft.series[0].y)?.unit??""}
      change={p=>patch({histogram:{...draft.histogram,...p},...(p.measure?{axes:{...draft.axes,y1:undefined}}:{})})}/>}
    {note&&<p className="warning" role="alert">{note}</p>}
    {proposal&&<div className="pb-proposal" role="group" aria-label="Proposed axes">
      {proposal.axes.length>1?<><span><strong>These curves have different units.</strong> Proposed axes: {proposal.axes.map(a=>sideNames[a.side]+": "+a.names.join(", ")+(a.unit==="1"?" (no unit, 1)":" ("+a.unit+")")).join(" · ")}. You can also choose each Y axis in the table.</span>
        <button type="button" className="primary" onClick={()=>patch(withProposal(draft,proposal))}>Use these axes</button></>:
        proposal.units>3?<span><strong>These curves have {proposal.units} different units.</strong> A plot has three Y axes. Remove a curve or make a second plot.</span>:null}
      {proposal.unset.length>0&&<span>Without a unit: {proposal.unset.join(", ")}. Set the unit in the sheet, or choose an axis of its own in the table. Nothing is assumed.</span>}</div>}
    {built.errors.map(e=><p className="pb-note" role="status" key={e}>{e}</p>)}
    {built.warnings.map(e=><p className="pb-note" role="status" key={e}>⚠ {e}</p>)}
    <div className="pb-body">
      <div>
        <div className={"pb-preview"+(valid?"":" old")}>{seen?<img alt="Plot preview" data-valid={valid} src={seen.preview.url}/>:<span className="muted">{plot?"Drawing…":"The plot appears here when its columns are chosen."}</span>}</div>
        {problem&&<p className="warning" role="alert">{problem}</p>}
        {valid&&seen!.preview.notices.map(n=><p className="pb-note" role="status" key={n}>⚠ {n.replace(/^\(a\) /,"")}</p>)}
        {valid&&seen!.preview.caption.length>0&&<details className="fs-caption" open><summary>What the plot shows</summary>{seen!.preview.caption.map(n=><p key={n}>{n.replace(/^\(a\) /,"")}</p>)}</details>}
      </div>
      <div className="pb-axes" aria-label="Axes">{plot&&usedSides(plot).map(side=>{
        const a=plot.axes[side]!, label=sideNames[side], spaced=side==="x"&&categories;
        return <details key={side}><summary>{label} · {a.title}{["1","","unit not set"].includes(a.unit)?"":" ("+a.unit+")"}</summary>
          <label className="field">{label} title<input aria-label={label+" title"} value={a.title} maxLength={200} onChange={e=>axis(side,{title:e.target.value})}/></label>
          {spaced?<p className="hint">Categories are evenly spaced, in the order of the rows.</p>:<div className="fs-axis-fields"><AxisFields label={label} unit={a.unit} axis={a} change={p=>axis(side,p)}/></div>}
          {side!=="x"&&<PlacementFields label={label} side={side} axis={a} bars={barsOn(plot,side)} change={p=>axis(side,p)}/>}
        </details>;})}</div>
    </div>
  </section>;
}
