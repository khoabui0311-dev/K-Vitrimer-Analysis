import {useEffect,useState} from "react";
import {api,errorMessage} from "./api";

export type LibraryItem={id:string;name:string;created_at?:string;version?:number};
type Kind="figures"|"templates"|"styles";
const words:Record<Kind,string>={figures:"figure",templates:"layout",styles:"style"};
const when=(t?:string)=>t?new Date(t).toLocaleString():"";

/** Rename, delete and restore saved figures, layouts or styles. Stored records stay as they are. */
export function FigureLibrary({kind,title,items,changed,current}:{kind:Kind;title:string;items:LibraryItem[];changed:(id:string,what:"renamed"|"deleted"|"restored",name?:string)=>Promise<void>|void;current?:string}) {
  const [open,setOpen]=useState(false);
  const [names,setNames]=useState<Record<string,string>>({});
  const [asking,setAsking]=useState<string|null>(null);
  const [removed,setRemoved]=useState<LibraryItem[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const load=()=>api<LibraryItem[]>("/figure-library/"+kind+"/removed").then(setRemoved);
  useEffect(()=>{if(open)load().catch(e=>setError(errorMessage(e)));},[open]);
  async function act(id:string,what:"renamed"|"deleted"|"restored",name?:string) {
    setBusy(true);setError("");
    try{
      const path="/figure-library/"+kind+"/"+id;
      if(what==="renamed")await api(path+"/name","POST",{name});
      else if(what==="deleted")await api(path+"/hide","POST");
      else await api(path+"/restore","POST");
      setNames(({[id]:_,...rest})=>rest);setAsking(null);
      await changed(id,what,name);await load();
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  return <details className="fs-library" onToggle={e=>setOpen((e.target as HTMLDetailsElement).open)}><summary>{title}</summary>
    {open&&<>{error&&<p className="warning" role="alert">{error}</p>}
      {!items.length&&<p className="hint">Nothing saved yet.</p>}
      <ul>{items.map(item=>{
        const typed=names[item.id]??item.name, edited=typed.trim()!==item.name&&typed.trim()!=="";
        return <li key={item.id}>{asking===item.id?<div role="alertdialog" aria-label={"Delete "+item.name} className="fs-row">
            <span>Delete “{item.name}”? {kind==="figures"?"All its versions leave the list. ":""}It can be restored below.</span>
            <button type="button" className="subtle" disabled={busy} onClick={()=>void act(item.id,"deleted")}>Delete {words[kind]}</button>
            <button type="button" className="subtle" autoFocus disabled={busy} onClick={()=>setAsking(null)}>Keep</button></div>:
          <div className="fs-row"><input aria-label={"Name of "+item.name} maxLength={200} value={typed} onChange={e=>setNames(n=>({...n,[item.id]:e.target.value}))}/>
            <small>{item.version&&item.version>1?"version "+item.version+" · ":""}{when(item.created_at)}{item.id===current?" · open":""}</small>
            {edited&&<button type="button" className="subtle" disabled={busy} onClick={()=>void act(item.id,"renamed",typed.trim())}>Rename</button>}
            <button type="button" className="link-button" aria-label={"Delete "+item.name+"…"} disabled={busy} onClick={()=>setAsking(item.id)}>Delete…</button></div>}</li>;})}</ul>
      {removed.length>0&&<><h4>Deleted</h4><ul>{removed.map(item=><li key={item.id}><div className="fs-row"><span>{item.name}</span>
        <button type="button" className="link-button" aria-label={"Restore "+item.name} disabled={busy} onClick={()=>void act(item.id,"restored")}>Restore</button></div></li>)}</ul></>}</>}
  </details>;
}
