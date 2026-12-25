import {useRef} from "react";
import {APP_VERSION,sourceCommit,sourceText} from "./buildInfo";
import {statusMeanings} from "./StatusLabel";
import StatusLabel from "./StatusLabel";

/** Where work is kept, what a backup covers, and which application this is. Text only: it reads and changes nothing. */
export default function SaveScopes({alpha}:{alpha:boolean}) {
  const dialog=useRef<HTMLDialogElement>(null);
  return <div className="head-note"><button type="button" className="scope-button" onClick={()=>dialog.current?.showModal()}>
      <span className="dot" aria-hidden="true"/> Local library{alpha?" · Structural Alpha":""} · {APP_VERSION} <span className="scope-more">Where is my work saved?</span></button>
    <dialog ref={dialog} className="scope-dialog" aria-labelledby="scope-title" onClick={e=>{if(e.target===e.currentTarget)e.currentTarget.close();}}>
      <div className="scope-body">
      <div className="card-head"><h2 id="scope-title">Where your work is saved</h2><button type="button" className="subtle" autoFocus onClick={()=>dialog.current?.close()}>Close</button></div>
      <p className="muted">Everything stays on this computer.</p>
      <table className="results scope-table"><thead><tr><th>Work</th><th>Kept in</th><th>In the library backup</th></tr></thead><tbody>
        <tr><th scope="row">Quick Analysis workbook</th><td>This window only. Closing it discards datasets and results that were not saved to the library.</td><td>No, until saved</td></tr>
        <tr><th scope="row">Research project</th><td>The local library: samples, specimens, saved datasets with their original files, saved results{alpha?"":", figures and styles"}.</td><td>Yes</td></tr>
        {!alpha&&<><tr><th scope="row">DMA &amp; Tensile Studio project</th><td>The local library, after <em>Save to library</em> in the studio, or a .vdma file that you save yourself. Until then it is only in memory and is lost when VitriFit closes.</td><td>Yes, once saved to the library. <strong>Not</strong> the .vdma files: keep a copy of those</td></tr>
        <tr><th scope="row">IR / FTIR and TGA file previews</th><td>This window only. Export what you need.</td><td>No</td></tr>
        <tr><th scope="row">Figure drafts</th><td>This window only, until you save the figure.</td><td>No, until saved</td></tr></>}
      </tbody></table>
      <p><a href="/api/backup" download>Download library backup</a> <span className="hint">One ZIP with the database and the original files.</span></p>
      {!alpha&&<><p className="warning" role="note">Versions before this one do not know DMA &amp; Tensile projects in the library. A backup that holds them opens only in this version or later, and a backup made with an older version leaves their files out. Make backups with this version.</p>
      <h3>Opening 2.1 work in VitriFit 2.0</h3>
      <p className="warning" role="note">VitriFit 2.0 refuses a .vdma project that holds protocols, tensile corrections and cyclic tests, because it would drop them when it saves. The studio can save a separate copy without these parts for 2.0. Projects that the 2.1 Owner Previews 1 to 3 saved are not protected until you open and save them here.</p></>}
      <h3>Status labels</h3>
      <dl className="scope-status">{statusMeanings.map(([s,text])=><div key={s}><dt><StatusLabel status={s}/></dt><dd>{text}.</dd></div>)}</dl>
      <h3>This application</h3>
      <p id="app-identity" data-version={APP_VERSION} data-source={sourceCommit}>VitriFit {APP_VERSION} · source {sourceText}</p>
      <p className="hint">Quote both when you report a problem. The Windows installer may show a different number.</p>
      </div>
    </dialog></div>;
}
