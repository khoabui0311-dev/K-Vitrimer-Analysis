import {useState} from "react";
import {timeDisplay,type TimeUnit} from "./timeDisplay";

export function useTimeAxis() {
  const [unit,setUnit]=useState<TimeUnit>("s");
  const selector=<label className="field">Display time
    <select value={unit} onChange={event=>setUnit(event.target.value as TimeUnit)}>
      <option value="s">Seconds (s)</option>
      <option value="min">Minutes (min)</option>
      <option value="h">Hours (h)</option>
    </select>
  </label>;
  return {...timeDisplay(unit),selector};
}
