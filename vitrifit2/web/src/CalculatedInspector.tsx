import {NumberField} from "./AnnotationEditor";
import {drawnLimits,type DrawnCurve,type PanelGeometry} from "./figureAnnotations";
import {LegendFields,PanelTitle,partClass,useShowPart,type LegendPlace,type SharedLegend} from "./FigureCanvas";
import type {Pick} from "./figurePick";

// Presentation settings of a panel calculated from saved analyses. They sit beside the sources and never change a value.
type CurveLook={index:number;name:string;label?:string;color?:string;width?:number;size?:number;marker?:string;dash?:string};
type AxisLook={unit:string;title?:string;rangeMode?:string;min?:number;max?:number;tickSpacing?:number};
export type Look=LegendPlace&{title?:string;curve_styles?:{sources:string[];items:CurveLook[]};axis_settings?:Partial<Record<"x"|"y1",AxisLook>>};

const same=(a:string[],b:string[])=>a.length===b.length&&a.every((v,i)=>v===b[i]);

/** `view` was drawn from the sources `drawn`. Curve settings belong to exactly these and are never carried to others. */
export function CalculatedInspector({panel,view,drawn,change,shared,picked,curve,pickCurve}:{panel:Look;shared:SharedLegend;view:PanelGeometry;drawn:string[];change:(p:Partial<Look>)=>void;
  picked:Pick|null;curve:number;pickCurve:(i:number)=>void}) {
  const root=useShowPart(picked), curves=view.curves??[];
  const current:DrawnCurve|undefined=curves.find(c=>c.index===curve)??curves[0];
  const look=panel.curve_styles, items=look&&same(look.sources,drawn)?look.items:[];
  const settingsOf=(c?:DrawnCurve)=>items.find(i=>i.index===c?.index&&i.name===c.name), own=settingsOf(current);
  const edit=(patch:Partial<CurveLook>|null)=>{
    const rest=items.filter(i=>i.index!==current!.index);
    const next=patch?[...rest,{...own,...patch,index:current!.index,name:current!.name!}]:rest;
    change({curve_styles:next.length?{sources:drawn,items:next}:undefined});
  };
  const axis=(side:"x"|"y1",patch:Partial<AxisLook>|null)=>{
    const {[side]:old,...rest}=panel.axis_settings??{};
    // Limits entered in another unit are rewritten as drawn, so that number and unit always belong together.
    const [min,max]=drawnLimits(view[side]).map(Number);
    const kept=old&&old.unit!==view[side].unit?{...old,tickSpacing:undefined,...(old.rangeMode==="manual"?{min,max}:{})}:old;
    const next=patch?{...rest,[side]:{...kept,...patch,unit:view[side].unit}}:rest;
    change({axis_settings:Object.keys(next).length?next:undefined});
  };
  return <section className="fs-inspector" aria-label="Panel properties" ref={root}>
    <PanelTitle value={panel.title} change={title=>change({title})}/>
    <h3>Curves</h3>
    <div className="fs-traces">{curves.map(c=><div key={c.index} className={c===current?"picked":""}>
      <button aria-pressed={c===current} aria-label={"Edit curve "+(c.index+1)} onClick={()=>pickCurve(c.index)}><span style={{background:c.color}}/>
        {settingsOf(c)?.label??c.text}<small>{c.line?"line":"points"}</small></button></div>)}</div>
    {look&&!same(look.sources,drawn)&&<p className="hint">Names and styles made for other sources are kept until you edit a curve here. They return when those sources are chosen again.</p>}
    {current&&<div data-part="curve" className={"fs-part"+partClass(picked,"curve")}>
      <div className="fs-row"><label className="field fs-color">Color<input type="color" aria-label="Curve color" value={current.color} onChange={e=>edit({color:e.target.value})}/></label>
        <label className="field fs-grow">Curve label<input maxLength={140} value={own?.label??""} placeholder={current.text} onChange={e=>edit({label:e.target.value||undefined})}/></label></div>
      <div className="fs-row">
        {current.line&&<><label className="field">Line<select aria-label="Line style" value={current.dash} onChange={e=>edit({dash:e.target.value})}>
          {["solid","dash","dot","dashdot"].map(v=><option key={v}>{v}</option>)}</select></label>
          <NumberField label="Line width" text="Width (pt)" value={own?.width??current.width??1} min={.1} max={8} change={v=>edit({width:v})}/></>}
        {!current.line&&<><label className="field">Marker<select aria-label="Marker style" value={own?.marker??current.marker??""} onChange={e=>edit({marker:e.target.value||undefined})}>
          <option value="">automatic</option>{["circle","square","diamond","triangle","cross"].map(v=><option key={v}>{v}</option>)}</select></label>
          <NumberField label="Marker size" text="Size (pt)" value={own?.size??current.size??3} min={1} max={20} change={v=>edit({size:v})}/></>}
        {own&&<button type="button" className="link-button" onClick={()=>edit(null)}>Automatic look</button>}</div>
      {!current.line&&<p className="hint">Measured points stay points, because rows left out of the analysis must not be bridged by a line.</p>}</div>}
    <div className={"fs-part"+partClass(picked,"legend")}><LegendFields panel={panel} view={view} set={change} shared={shared}/></div>
    <h3>Axes</h3>
    {(["x","y1"] as const).map(side=>{
      const a=panel.axis_settings?.[side], label=side==="x"?"X":"Left Y", unit=view[side].unit, manual=a?.rangeMode==="manual";
      return <div key={side} data-part={"axis-"+side} className={"fs-axis fs-part"+partClass(picked,"axis",side)}>
        <div className="fs-row"><label className="field fs-grow">{label} title<input aria-label={label+" title"} value={a?.title??""} placeholder={view.titles?.[side]}
          onChange={e=>axis(side,{title:e.target.value||undefined})}/></label></div>
        <details><summary>{label} · {unit} · range and ticks</summary><div className="fs-axis-fields">
          <label className="field">{label} range<select value={manual?"manual":"auto"} onChange={e=>{
            const [min,max]=drawnLimits(view[side]).map(Number);
            axis(side,e.target.value==="manual"?{rangeMode:"manual",min,max}:{rangeMode:undefined,min:undefined,max:undefined});}}><option value="auto">Auto</option><option value="manual">Manual</option></select></label>
          <NumberField label={label+" tick spacing"} suffix={unit} optional value={a?.tickSpacing} min={1e-300} max={1e300} change={v=>axis(side,{tickSpacing:v})}/>
          {manual&&(["min","max"] as const).map(k=><NumberField key={k} label={label+(k==="min"?" minimum":" maximum")} suffix={unit} value={a?.[k]} change={v=>axis(side,{[k]:v})}/>)}
          {a&&<button type="button" className="link-button" onClick={()=>axis(side,null)}>Automatic axis</button>}</div></details></div>;
    })}
    <p className="hint">Scale, unit and sources are chosen in the panel form above. These settings change the drawing only.</p>
  </section>;
}
