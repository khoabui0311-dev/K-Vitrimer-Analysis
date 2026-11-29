/** Display-only provenance for consecutive cycle entries. The backend remains
 * authoritative. Neither source order nor a common workbook proves protocol
 * dwell or chronology between independent acquisitions. */
export type RawRange={sheet:string|null;first_row:number;last_row:number};
export type OrderEntry={
  position:number;
  source:{sha256?:string};
  source_mapping?:{sheet_ranges?:{sheet:string}[]};
  raw_ranges?:RawRange[];
};
export type OrderTransition={
  from:number;to:number;
  status:"supported"|"operator"|"conflict";
  reason:string;
};

const validRange=(r:RawRange)=>r!=null&&(r.sheet===null||typeof r.sheet==="string")
  &&Number.isInteger(r.first_row)&&Number.isInteger(r.last_row)&&r.first_row>=1&&r.last_row>=r.first_row;
const validHash=(hash:unknown):hash is string=>typeof hash==="string"&&/^[a-f0-9]{64}$/i.test(hash);

export function stabilityOrderEvidence(entries:OrderEntry[]):OrderTransition[]{
  // Only explicit, saved contiguous sheet ranges establish graph edges.
  // Collect all evidence first, as backend does, including later/excluded entries.
  const graphs=new Map<string,Map<string,Set<string>>>();
  for(const e of entries){
    const sha=e.source?.sha256, ranges=e.source_mapping?.sheet_ranges;
    if(!validHash(sha)||!Array.isArray(ranges)||ranges.length<2||
        ranges.some(r=>!r||typeof r.sheet!=="string")||
        new Set(ranges.map(r=>r.sheet)).size!==ranges.length)continue;
    const graph=graphs.get(sha)??new Map<string,Set<string>>();
    graphs.set(sha,graph);
    for(let i=1;i<ranges.length;i++){
      const first=ranges[i-1].sheet,next=ranges[i].sheet;
      const edges=graph.get(first)??new Set<string>();
      edges.add(next);graph.set(first,edges);
    }
  }
  const reach=new Map<string,Map<string,Set<string>>>();
  for(const [sha,graph] of graphs){
    const closure=new Map<string,Set<string>>();
    reach.set(sha,closure);
    for(const sheet of graph.keys()){
      const seen=new Set<string>(), remaining=[...(graph.get(sheet)??[])];
      while(remaining.length){
        const next=remaining.pop()!;
        if(seen.has(next))continue;
        seen.add(next);remaining.push(...(graph.get(next)??[]));
      }
      closure.set(sheet,seen);
    }
  }
  return entries.slice(1).map((current,i)=>{
    const previous=entries[i], pair={from:previous.position,to:current.position};
    const sha=previous.source?.sha256, other=current.source?.sha256;
    if(!validHash(sha)||!validHash(other))return {...pair,status:"operator",reason:"Pinned raw digest missing; confirm protocol order manually."};
    if(sha!==other)return {...pair,status:"operator",reason:"Distinct raw sources; their acquisition clocks cannot establish protocol order."};
    const before=previous.raw_ranges,after=current.raw_ranges;
    if(!before?.length||!after?.length||!before.every(validRange)||!after.every(validRange))
      return {...pair,status:"operator",reason:"Raw row-range evidence missing or invalid; confirm protocol order manually."};
    const graph=reach.get(sha);
    let unknown=false, conflict=false;
    for(const a of before)for(const b of after){
      if(a.sheet===b.sheet){
        // A shared cold boundary is allowed for non-singleton forward ranges.
        if(a.last_row<b.first_row||
          (a.last_row===b.first_row&&a.first_row<a.last_row&&b.first_row<b.last_row))continue;
        conflict=true;
      }else if(a.sheet===null||b.sheet===null){
        unknown=true;
      }else{
        const forward=graph?.get(a.sheet)?.has(b.sheet)??false;
        const reverse=graph?.get(b.sheet)?.has(a.sheet)??false;
        if(reverse)conflict=true;
        else if(!forward)unknown=true;
      }
    }
    if(conflict)return {...pair,status:"conflict",reason:"Pinned consecutive row/sheet order appears reversed or overlapping. Review the source reports before reuse."};
    if(unknown)return {...pair,status:"operator",reason:"Same raw source, but no common pinned mapping establishes all cross-sheet ordering."};
    return {...pair,status:"supported",reason:"Pinned raw row ranges and, where applicable, mapped sheet sequence support this forward source order."};
  });
}
