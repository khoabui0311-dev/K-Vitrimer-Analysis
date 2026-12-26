import {useState,type ReactNode} from "react";

const read=(key:string)=>{try{return localStorage.getItem(key)==="open";}catch{return false;}};
/** Less used settings. Closed the first time; after that they stay as the person left them on this computer. */
export default function Remembered({id,title,className="remembered",children}:{id:string;title:string;className?:string;children:ReactNode}) {
  const key="vitrifit-section-"+id;
  const [open]=useState(()=>read(key));
  return <details className={className} open={open} onToggle={e=>{
    if(e.target!==e.currentTarget)return; // a section inside this one
    try{localStorage.setItem(key,e.currentTarget.open?"open":"closed");}catch{/* private window: not remembered */}
  }}><summary>{title}</summary>{children}</details>;
}
