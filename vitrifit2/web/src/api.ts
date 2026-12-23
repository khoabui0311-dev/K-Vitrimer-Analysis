async function request(url: string, method = "GET", body?: unknown, signal?:AbortSignal): Promise<Response> {
  const options: RequestInit = { method, signal };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.body = JSON.stringify(body);
    options.headers = { "Content-Type": "application/json" };
  }
  const response = await fetch("/api" + url, options);
  if (!response.ok) {
    const data = await response.json().catch(()=>null);
    const message = typeof data?.detail === "string" ? data.detail : JSON.stringify(data?.detail);
    throw new Error(message || `Request failed (HTTP ${response.status})`);
  }
  return response;
}
export async function api<T>(url: string, method = "GET", body?: unknown, signal?:AbortSignal): Promise<T> {
  return (await request(url,method,body,signal)).json();
}

const noticesOf=(response:Response)=>JSON.parse(response.headers.get("X-VitriFit-Notices")??"[]") as string[];
/** An exported figure with the warnings about its sources. */
export async function figureExport(url:string, method="GET", body?:unknown) {
  const response=await request(url,method,body);
  return {blob:await response.blob(),notices:noticesOf(response)};
}

export async function compositionPreview(design:unknown, signal?:AbortSignal) {
  const response = await request("/figure-compositions/preview","POST",design,signal);
  const header = response.headers.get("X-VitriFit-Preflight");
  return {blob:await response.blob(), advisory:header ? JSON.parse(header) : null,
    notices:noticesOf(response)};
}

export type StudioPreview={url:string;advisory:any;notices:string[];caption:string[]};
/** Rendering of transferred plots with its checks. The caller owns the object URL. */
export async function studioPreview(design:unknown, signal?:AbortSignal):Promise<StudioPreview> {
  const {png_base64,...rest}=await (await request("/figure-compositions/studio-preview","POST",design,signal)).json();
  const bytes=Uint8Array.from(atob(png_base64),c=>c.charCodeAt(0));
  return {...rest,url:URL.createObjectURL(new Blob([bytes],{type:"image/png"}))};
}

export async function apiBlob(url: string, method = "GET", body?: unknown, signal?:AbortSignal) {
  return (await request(url,method,body,signal)).blob();
}

export const errorMessage = (e: unknown) => e instanceof Error ? e.message : String(e);
