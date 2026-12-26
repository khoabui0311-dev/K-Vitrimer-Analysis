import {useEffect,useState} from "react";
import {convert,create,hasX,hasY,plain,typeNames,type Annotation,type AnnotationType,type PanelGeometry} from "./figureAnnotations";

/** A number that is written to the figure only when it is complete, so that "-" or "1e" does not break the draft. */
export function NumberField({label,text:shown,value,change,suffix="",min,max,optional=false}:{label:string;text?:string;value:number|undefined;suffix?:string;
  change:(v:number|undefined)=>void;min?:number;max?:number;optional?:boolean}) {
  const [text,setText]=useState(value==null?"":String(value));
  useEffect(()=>{setText(old=>old.trim()!==""&&Number(old)===value?old:value==null?"":String(value));},[value]);
  const bad=text.trim()===""?!optional:!Number.isFinite(Number(text))||(min!=null&&Number(text)<min)||(max!=null&&Number(text)>max);
  return <label className="field">{shown??label}{suffix&&" ("+suffix+")"}<input type="text" inputMode="decimal" aria-label={label} aria-invalid={bad} value={text}
    title={min!=null&&max!=null?min+" to "+max:undefined} placeholder={optional?"Auto":undefined}
    onBlur={()=>{if(bad)setText(value==null?"":String(value));}}
    onChange={e=>{
      const next=e.target.value;setText(next);
      if(next.trim()===""){if(optional)change(undefined);return;}
      const n=Number(next);
      if(Number.isFinite(n)&&(min==null||n>=min)&&(max==null||n<=max))change(n);
    }}/></label>;
}

type List={panel:string;geometry?:PanelGeometry;annotations:Annotation[];selected:string|null;select:(id:string|null)=>void;change:(list:Annotation[])=>void};
/** Buttons that place an object on the active panel. */
export function AnnotationTools({geometry,annotations,select,change,tool,setTool}:List&{tool:AnnotationType|null;setTool:(t:AnnotationType|null)=>void}) {
  return <>
    <div className="fs-tools" role="group" aria-label="Annotate">{(Object.keys(typeNames) as AnnotationType[]).map(t=><button key={t} type="button" className="subtle" aria-label={"+ "+typeNames[t]} title={"Add "+typeNames[t].toLowerCase()} aria-pressed={tool===t}
      disabled={!geometry||annotations.length>=40} onClick={e=>{
        // A keyboard click has no pointer to place with, so the object starts in the centre.
        if(e.detail===0&&geometry){const next=create(t,geometry,{x:.5,y:.5},undefined,annotations.map(v=>v.id));change([...annotations,next]);select(next.id);}
        else setTool(tool===t?null:t);
      }}>{({text:"T",arrow:"↗",hline:"―",vline:"│"} as const)[t]}<small>{({text:"Text",arrow:"Arrow",hline:"Horizontal line",vline:"Vertical line"} as const)[t]}</small></button>)}</div>
    {tool&&<span className="fs-tool-hint" role="status">{tool==="arrow"?"Drag from the tail to the point of interest.":"Click in a panel to place it."} Escape cancels.</span>}
  </>;
}
export function AnnotationList({annotations,selected,select,change}:List) {
  return annotations.length?<div className="fs-traces" aria-label="Annotations">{annotations.map(v=><div key={v.id} className={v.id===selected?"picked":""}>
    <button type="button" aria-pressed={v.id===selected} aria-label={"Edit annotation "+v.id} onClick={()=>select(v.id)}>
      <span style={{background:v.color}}/>{plain(v.text)||typeNames[v.type]}</button>
    <button type="button" className="fs-delete" aria-label={"Remove annotation "+v.id} onClick={()=>{change(annotations.filter(o=>o!==v));if(v.id===selected)select(null);}}>✕</button></div>)}</div>:null;
}
/** Settings of the selected annotation. */
export function AnnotationEditor({panel,geometry,annotations,selected,change,statistics}:Omit<List,"select">&{statistics:boolean}) {
  const a=annotations.find(v=>v.id===selected);
  const edit=(patch:Partial<Annotation>)=>change(annotations.map(v=>v.id===selected?{...v,...patch}:v));
  const number=(key:"x"|"y"|"x2"|"y2",label:string)=>{
    const unit=a!.space==="axes"?"fraction":key.startsWith("x")?statistics?"category, 1 = first":a!.xUnit:a!.yUnit;
    return <NumberField key={key} label={label} suffix={unit==="1"?"":unit} value={a![key]} {...(a!.space==="axes"?{min:0,max:1}:{})} change={v=>edit({[key]:v})}/>;
  };
  return <section className="fs-inspector fs-notes" aria-label="Annotation settings">
    <h3>{a?typeNames[a.type]:"Annotation"} {panel}</h3>
    {a&&<>
      <div className="fs-row"><label className="field fs-grow">{a.type==="text"?"Annotation text":"Label (optional)"}<input aria-label="Annotation text" maxLength={400} value={a.text}
        onChange={e=>edit({text:e.target.value})}/></label></div>
      <div className="fs-row"><label className="field fs-grow">Position in<select aria-label="Annotation coordinates" value={a.space} disabled={!geometry}
        onChange={e=>geometry&&change(annotations.map(v=>v===a?convert(a,{space:e.target.value as Annotation["space"]},geometry):v))}>
        <option value="data">Data values (moves with the axes)</option><option value="axes">Plot area, 0 to 1 (stays in place)</option></select></label>
        {hasY(a.type)&&a.space==="data"&&(geometry?.y2||geometry?.y3)&&<label className="field">Y axis<select aria-label="Annotation Y axis" value={a.axis}
          onChange={e=>change(annotations.map(v=>v===a?convert(a,{axis:e.target.value as Annotation["axis"]},geometry):v))}><option value="y1">Left</option>{geometry.y2&&<option value="y2">Right</option>}{geometry.y3&&<option value="y3">Third</option>}</select></label>}</div>
      <div className="fs-row fs-coordinates">{hasX(a.type)&&number("x",a.type==="arrow"?"Tail X":"X")}{hasY(a.type)&&number("y",a.type==="arrow"?"Tail Y":"Y")}
        {a.type==="arrow"&&<>{number("x2","Head X")}{number("y2","Head Y")}</>}</div>
      <div className="fs-row"><label className="field fs-color">Color<input type="color" aria-label="Annotation color" value={a.color} onChange={e=>edit({color:e.target.value})}/></label>
        <NumberField label="Text size" suffix="pt" value={a.size} min={4} max={30} change={v=>edit({size:v})}/>
        <label className="fs-check"><input type="checkbox" checked={a.bold} onChange={e=>edit({bold:e.target.checked})}/> Bold</label>
        {a.type!=="arrow"&&<label className="field">Align<select aria-label="Annotation alignment" value={a.align} onChange={e=>edit({align:e.target.value as Annotation["align"]})}>
          <option value="left">{a.type==="vline"?"Top":"Left"}</option><option value="center">Center</option><option value="right">{a.type==="vline"?"Bottom":"Right"}</option></select></label>}</div>
      {a.type!=="text"&&<div className="fs-row"><label className="field">Line<select aria-label="Annotation line" value={a.dash} onChange={e=>edit({dash:e.target.value})}>
        {["solid","dash","dot","dashdot"].map(v=><option key={v}>{v}</option>)}</select></label>
        <NumberField label="Line width " suffix="pt" value={a.width} min={.1} max={8} change={v=>edit({width:v})}/></div>}
    </>}
    <p className="hint">Drag a handle, or select it and use the arrow keys. Annotations never change plotted values.</p>
  </section>;
}
