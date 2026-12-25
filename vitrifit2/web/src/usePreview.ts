import {useEffect,useRef,useState} from "react";
import {errorMessage,studioPreview,type StudioPreview} from "./api";
import {previewQueue} from "./previewQueue";

/** The drawing of a design by the publication renderer. The last one stays until the next is ready, and an outdated one is never shown. */
export function usePreview<D>(design:D|undefined,key:string,on:boolean) {
  const [seen,setSeen]=useState<{key:string;design:D;preview:StudioPreview}|null>(null);
  const [failed,setFailed]=useState<{key:string;text:string}|null>(null);
  const [asked,ask]=useState(0);
  const queue=useRef<ReturnType<typeof previewQueue<D,{design:D;preview:StudioPreview}>>>();
  queue.current??=previewQueue({
    run:async(design,signal)=>({design,preview:await studioPreview(design,signal)}),
    done:({key,result})=>{setSeen({key,...result});setFailed(null);},
    failed:(key,error)=>setFailed({key,text:errorMessage(error)}),
    drop:result=>URL.revokeObjectURL(result.preview.url),
  });
  useEffect(()=>{
    if(!on||design===undefined||seen?.key===key)queue.current!.clear();
    else queue.current!.want(key,design);
  },[key,on,asked]);
  useEffect(()=>()=>{if(seen)URL.revokeObjectURL(seen.preview.url);},[seen]);
  useEffect(()=>()=>{queue.current?.close();queue.current=undefined;},[]);
  const error=failed?.key===key?failed.text:"";
  return {seen,error,valid:seen?.key===key&&!error,/** Forget the drawing, so that the next one is new. */reset:()=>{setSeen(null);setFailed(null);ask(n=>n+1);}};
}
