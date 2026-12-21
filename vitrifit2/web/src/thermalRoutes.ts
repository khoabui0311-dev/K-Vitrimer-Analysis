import routes from "./thermalRoutes.json";
import {api} from "./api";

export type ThermalRoute=keyof typeof routes;

/** The manifest describes routes relative to the common /api prefix in api(). */
export function thermalRequest<T>(route:ThermalRoute,id:string,body?:unknown):Promise<T>{
  const endpoint=routes[route];
  const path=endpoint.path.replace(route==="verify"?"{analysis_id}":"{measurement_id}",encodeURIComponent(id));
  return api<T>(path,endpoint.method,body);
}
