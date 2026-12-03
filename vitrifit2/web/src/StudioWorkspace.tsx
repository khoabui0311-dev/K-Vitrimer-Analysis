import {ReactNode,useLayoutEffect,useRef,useState} from "react";

/** Shared desktop workspace: panes scroll independently; the action stays visible. */
export default function StudioWorkspace({explorer,children,properties,actions}: {
  explorer:ReactNode;children:ReactNode;properties:ReactNode;actions:ReactNode;
}) {
  const root=useRef<HTMLDivElement>(null);
  const [height,setHeight]=useState<number>();
  useLayoutEffect(()=>{
    const fit=()=>{
      if(!root.current)return;
      const top=root.current.getBoundingClientRect().top+window.scrollY;
      setHeight(window.innerWidth>=1000?Math.max(320,window.innerHeight-top-12):undefined);
    };
    fit();window.addEventListener("resize",fit);
    const observer=new ResizeObserver(fit);
    const main=root.current?.closest("main");if(main)observer.observe(main);
    return()=>{window.removeEventListener("resize",fit);observer.disconnect();};
  },[]);
  return <div ref={root} className="studio-workspace" style={{height}}>
    <aside className="workspace-explorer" aria-label="Source explorer">{explorer}</aside>
    <div className="workspace-center" aria-label="Data preview and results">{children}</div>
    <aside className="workspace-properties" aria-label="Import and analysis properties">
      <div className="workspace-property-scroll">{properties}</div>
      <div className="workspace-action">{actions}</div>
    </aside>
  </div>;
}
