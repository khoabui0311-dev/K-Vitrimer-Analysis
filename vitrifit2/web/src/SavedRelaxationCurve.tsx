import {useTimeAxis} from "./useTimeAxis";
import {useEffect, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {api, errorMessage} from "./api";

type Results = {fit_time_s:number[]; fit_normalized_observed:number[]; fit_normalized_prediction:number[]};
type Series = {run_id:string; time_s:number[]; modulus_mpa:number[]; fit_time_s:number[];
  fit_absolute_prediction_mpa:number[]; fit_absolute_status:string};

// Always read dimensional observations from this run's pinned revision, even
// when the active edit has changed. Older normalized records remain viewable.
export default function SavedRelaxationCurve({runId, results, graph}:{
  runId:string; results:Results; graph:(data:Data[], x:string, y:string, scale:string)=>ReactNode;
}) {
  const clock=useTimeAxis();
  const [ratio,setRatio] = useState(false);
  const [series,setSeries] = useState<Series|null>(null);
  const [error,setError] = useState("");
  useEffect(()=>{
    const controller = new AbortController();
    api<Series>("/analyses/"+runId+"/curve","GET",undefined,controller.signal)
      .then(row=>{if(!controller.signal.aborted && row.run_id===runId) setSeries(row);})
      .catch(e=>{if(!controller.signal.aborted) setError(errorMessage(e));});
    return ()=>controller.abort();
  },[runId]);

  const traces:Data[] = [];
  if(ratio) {
    traces.push({x:clock.values(results.fit_time_s),y:results.fit_normalized_observed,mode:"markers",name:"Measured"},
      {x:clock.values(results.fit_time_s),y:results.fit_normalized_prediction,mode:"lines",name:"Fit"});
  } else if(series) {
    traces.push({x:clock.values(series.time_s),y:series.modulus_mpa,mode:"markers",name:"Measured"});
    if(series.fit_absolute_status==="available")
      traces.push({x:clock.values(series.fit_time_s),y:series.fit_absolute_prediction_mpa,mode:"lines",name:"Fit"});
  }
  return <>
    <label><input type="checkbox" checked={ratio} onChange={e=>setRatio(e.target.checked)}/> Normalize saved fit to G(ref)</label>
    {!ratio && error && <p className="warning" role="alert">{error}</p>}
    {!ratio && series && series.fit_absolute_status!=="available" &&
      <p className="warning">Absolute prediction unavailable ({series.fit_absolute_status}). Showing measured points.</p>}
    {clock.selector}
    {traces.length>0 && graph(traces,clock.label("Instrument time"),ratio?"G/G(ref)":"Modulus (MPa)","log")}
  </>;
}
