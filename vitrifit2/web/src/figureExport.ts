// File naming and browser download helpers from CL69 (6678964d).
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

/** Hands the bytes to the browser's downloads (folder and any renaming are decided by the browser). */
export function sendToDownloads(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = fileName;
  document.body.appendChild(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Digest that ties a provenance record to one exported file. Unavailable outside a secure or local page. */
export async function sha256(blob: Blob): Promise<string | undefined> {
  if (!globalThis.crypto?.subtle) return undefined;
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
}
