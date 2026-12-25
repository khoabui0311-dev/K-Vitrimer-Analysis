import {useEffect, useRef, useState} from "react";
import {traceOf, traceRequest, type Analysis, type FigureSettings, type Trace} from "./model.ts";
import {postJson} from "../../files.ts";
import type {Step} from "../../method.ts";

/** Reads every confirmed spectrum that the analysis does not hold in its present form. The answer is the reason per spectrum that could not be read. */
export function useTraces({doc, setAnalysis}: Step<Analysis, FigureSettings>) {
  const [errors, setErrors] = useState<Record<string, string>>({}), asked = useRef(new Set<string>()), a = doc.analysis;
  useEffect(() => {
    for (const s of a.spectra) if (s.confirmed && !traceOf(a, s)) {
      const request = traceRequest(s.pick, a.settings), key = s.id + JSON.stringify(request);
      if (asked.current.has(key)) continue;
      asked.current.add(key);
      setErrors(({[s.id]: _, ...rest}) => rest);
      // The trace carries its own request, so a setting changed meanwhile leaves it unused.
      postJson<Trace>("ftir/spectrum", {source: doc.sources[s.pick.source], ...request}).then(
        t => setAnalysis(x => x.spectra.some(o => o.id === s.id) ? {...x, traces: {...x.traces, [s.id]: t}} : x), e => setErrors(o => ({...o, [s.id]: e.message}))).finally(() => asked.current.delete(key));
    }
  }, [a.spectra, a.settings.convert]);
  return errors;
}
