// CL-69: export file naming and the two existing browser save routes.
// The figure bytes always come unchanged from GET /api/figures/{id}/export; this module only names the file and
// hands it to the browser, either through the browser's own Save As dialog (Edge/Chrome on Windows) or to the
// browser's downloads. Only what the browser confirms is reported: browsers never reveal the full folder path.

export type ExportFormat = "tiff" | "jpeg" | "pdf" | "svg" | "png";
const ALIASES: Record<ExportFormat, string[]> = { tiff: ["tiff", "tif"], jpeg: ["jpg", "jpeg"], pdf: ["pdf"], svg: ["svg"], png: ["png"] };
const KNOWN = new Set(Object.values(ALIASES).flat());
const RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;
export const MIME: Record<ExportFormat, string> = { tiff: "image/tiff", jpeg: "image/jpeg", pdf: "application/pdf", svg: "image/svg+xml", png: "image/png" };
export const extensionFor = (fmt: ExportFormat) => fmt === "jpeg" ? "jpg" : fmt;

function finish(base: string, ext: string) {
  let b = base.replace(/[. ]+$/, "").slice(0, 120).replace(/[. ]+$/, "");
  if (!b) b = "VitriFit figure";
  if (RESERVED.test(b)) b = "_" + b;
  return `${b}.${ext}`;
}

/** A Windows-safe file name with the extension of the chosen format (a matching alias such as .tif is kept). */
export function exportFileName(name: string, fmt: ExportFormat): string {
  let base = (name || "").replace(/[\u0000-\u001f<>:"/\\|?*]+/g, " ").replace(/\s+/g, " ").trim();
  const m = base.match(/\.([A-Za-z0-9]{2,4})$/);
  if (m && ALIASES[fmt].includes(m[1].toLowerCase())) return finish(base.slice(0, -m[0].length), m[1]);
  if (m && KNOWN.has(m[1].toLowerCase())) base = base.slice(0, -m[0].length);
  return finish(base, extensionFor(fmt));
}

export function formatBytes(n: number) {
  return n < 1024 ? `${n} B` : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`;
}

/** True when the browser offers its native Save As dialog for web pages (File System Access API). */
export const canChooseFolder = () => typeof window !== "undefined" && "showSaveFilePicker" in window;

/** Opens the browser's Save As dialog. Must run directly from the click. Resolves null when cancelled. */
export async function chooseDestination(fileName: string, fmt: ExportFormat): Promise<any | null> {
  try {
    return await (window as any).showSaveFilePicker({ suggestedName: fileName,
      types: [{ description: fmt.toUpperCase() + " figure", accept: { [MIME[fmt]]: ALIASES[fmt].map(e => "." + e) } }] });
  } catch (e: any) {
    if (e?.name === "AbortError") return null;
    throw e;
  }
}

/** Writes the bytes to the chosen file and returns the name the browser reports for it. */
export async function writeToDestination(handle: any, blob: Blob): Promise<string> {
  const writable = await handle.createWritable();
  await writable.write(blob);
  await writable.close();
  return handle.name;
}

/** Hands the bytes to the browser's downloads (folder and any renaming are decided by the browser). */
export function sendToDownloads(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = fileName;
  document.body.appendChild(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
