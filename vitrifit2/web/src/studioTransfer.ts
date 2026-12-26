// Receive frozen curves from the embedded DMA & Tensile Studio iframe and hand them to the existing Figure Studio
// transfer (SendPlot). No rendering here; Figure Studio validates as usual. One listener serves both senders:
// the Figure tab sends panels (figureTransfer.studioTransfer), Tensile methods and DMA protocols send one workbook plot.
import {useEffect, useRef, type RefObject} from "react";
import {studioTransfer, type Transfer} from "./figureTransfer";

export const STUDIO_TRANSFER = "vitrifit-figure-transfer";

export function acceptStudioTransfer(data:unknown):Transfer|null{
  const d=data as {type?:unknown;transfer?:Transfer}|null;
  if(!d||d.type!==STUDIO_TRANSFER||!d.transfer)return null;
  const t=d.transfer;
  if(typeof t.name!=="string"||!t.plot||t.plot.kind!=="workbook"||!Array.isArray(t.plot.traces)||!t.plot.traces.length)return null;
  if(t.plot.traces.some(tr=>tr.role!=="raw"||!["tensile_studio","dma_protocols"].includes(String((tr.pin as {source?:unknown})?.source))||
    !Array.isArray(tr.x)||!Array.isArray(tr.y)||tr.x.length!==tr.y.length||tr.rows.length!==tr.x.length))return null;
  return t;
}

export function useStudioTransfer(frame:RefObject<HTMLIFrameElement|null>, send:((t:Transfer)=>void)|null){
  const latest=useRef(send);
  latest.current=send;
  useEffect(()=>{
    function onMessage(e:MessageEvent){
      // Only the same-origin studio frame may send; any other window is ignored.
      if(e.origin!==window.location.origin||!frame.current||e.source!==frame.current.contentWindow||!latest.current)return;
      const t=acceptStudioTransfer(e.data)??studioTransfer(e.data);
      if(t)latest.current(JSON.parse(JSON.stringify(t)));
    }
    window.addEventListener("message",onMessage);
    return ()=>window.removeEventListener("message",onMessage);
  },[frame]);
}
