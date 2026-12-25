import {useEffect,useRef} from "react";

/** Ask before an action replaces an edited figure. Escape and Cancel keep the draft. */
export function UnsavedFigure({name,saved,canSave,busy,save,discard,cancel,keep}:{name:string;saved:boolean;canSave:boolean;busy:boolean;
  save:(mode:"changes"|"new")=>void;discard:()=>void;cancel:()=>void;/** Offered while the saved record of the figure could not be read, so nothing can be saved. */keep?:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const el=dialog.current!;el.showModal();return ()=>el.close();},[]);
  return <dialog ref={dialog} className="fs-unsaved" aria-labelledby="fs-unsaved-title"
    onCancel={e=>{e.preventDefault();if(!busy)cancel();}}>
    <h3 id="fs-unsaved-title">Save changes to this figure?</h3>
    <p>{name.trim()?"“"+name.trim()+"”":"This figure"} has unsaved changes. {keep?"Its saved figure was not read yet, so it cannot be saved now. Kept for later, it is listed on the start page of Figure Studio.":saved?"Saving changes adds a version. Earlier versions are kept.":"Saving adds a new figure."}</p>
    {!canSave && !keep && <p className="hint">To save, cancel first, then name the figure and choose a source for every panel.</p>}
    <div className="fs-row">
      {keep&&<button className="primary" disabled={busy} onClick={keep}>Keep for later</button>}
      {saved&&<button className="primary" disabled={!canSave||busy} onClick={()=>save("changes")}>Save changes</button>}
      {!keep&&<button className={saved?"subtle":"primary"} disabled={!canSave||busy} onClick={()=>save("new")}>{saved?"Save copy":"Save as new figure"}</button>}
      <button className="subtle" disabled={busy} onClick={discard}>Discard changes</button>
      <button className="subtle" autoFocus disabled={busy} onClick={cancel}>Cancel</button>
    </div>
  </dialog>;
}
