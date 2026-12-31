/** The measured curves as the engine reads them, one request at a time. They need columns and units, and nothing that only an analysis needs. */
import {useEffect, useRef, useState} from "react";
import {postJson} from "../files.ts";
import type {Step} from "../method.ts";
import {conditions, readable, viewOf, type Analysis, type CurveBase, type View} from "./model.ts";

/** Reads every curve that is not read yet, `first` before the others. Gives why a curve could not be read, by its id. */
export function useViews({doc, setAnalysis}: Step<Analysis<any, any>, any>, first = "") {
  const a = doc.analysis, [failed, setFailed] = useState<Record<string, string>>({}), asked = useRef(new Set<string>());
  useEffect(() => { let live = true; (async () => { for (const c of (a.curves as CurveBase[]).filter(readable).sort((p, q) => Number(q.id === first) - Number(p.id === first))) {
    const key = c.id + JSON.stringify(conditions(c));
    if (viewOf(a, c) || asked.current.has(key)) continue;
    asked.current.add(key);
    try { const v = await postJson<View>(`${doc.kind}/view`, {source: doc.sources[c.pick.source], curve: c}); setFailed(({[c.id]: _, ...f}) => f); setAnalysis(x => x.curves.some((o: CurveBase) => o.id === c.id) ? {...x, views: {...x.views, [c.id]: v}} : x); }
    catch (e: any) { asked.current.delete(key); setFailed(f => ({...f, [c.id]: e.message})); }
    if (!live) return;
  } })(); return () => { live = false; }; }, [a.curves]);
  return failed;
}
