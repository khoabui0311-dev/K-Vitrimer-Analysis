import StatusLabel from "./StatusLabel";
// Fitted times from unresolved or unverified two-mode fits. The researcher may choose them;
// every result that uses them is labelled. The server applies the same rule.
type Results={flag_codes?:string[]};
type Report={tau_definition?:string;eligibility?:{included_run_ids:string[];unqualified?:{run_id:string}[]}|null};

export const UNQUALIFIED_NOTE="Exploratory: uses relaxation times from unresolved or unverified two-mode fits, chosen by the researcher. Not a qualified result.";

export function unqualifiedReason(model:string,results:Results) {
  if(results.flag_codes?.includes("modes_unresolved"))return "two modes unresolved";
  return model==="Dual_KWW"?"saved without current mode checks":"";
}
// Results saved before the label existed are read with it and never rewritten.
export function unqualifiedRuns(report:Report|null|undefined):string[] {
  const e=report?.eligibility;
  if(!e)return [];
  return e.unqualified?.map(r=>r.run_id)??(report.tau_definition?.startsWith("fit:Dual_KWW:")?e.included_run_ids:[]);
}
export function UnqualifiedNote({show}:{show:boolean}) {
  return show?<p className="warning" role="note" aria-label="Qualification"><StatusLabel status="exploratory"/> <strong>Unqualified.</strong> {UNQUALIFIED_NOTE}</p>:null;
}
export function ExploratoryChoice({items,chosen,onChange,disabled}:{items:{id:string;label:string;reason:string}[];
  chosen:string[];onChange:(ids:string[])=>void;disabled?:boolean}) {
  const open=items.filter(i=>i.reason);
  if(!open.length)return null;
  return <fieldset className="exploratory-choice" disabled={disabled} aria-label="Unqualified fits"><legend>Unqualified fits</legend>
    <p className="hint">Left out by default. Tick a fit to use its time for exploratory analysis. Results are then labelled unqualified.</p>
    {open.map(i=><label className="figure-check" key={i.id}><input type="checkbox" aria-label={"Use unqualified "+i.label} checked={chosen.includes(i.id)}
      onChange={e=>onChange(e.target.checked?[...chosen,i.id]:chosen.filter(v=>v!==i.id))}/>{i.label} · {i.reason}</label>)}
  </fieldset>;
}
