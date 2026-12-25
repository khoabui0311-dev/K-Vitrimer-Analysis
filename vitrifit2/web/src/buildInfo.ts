// The version is stated here once; the Windows installer reads it from this file. The source commit is read from Git when the interface is built (vite.config.ts).
declare const __VITRIFIT_SOURCE__:{commit:string;modified:boolean}|null;
export const APP_VERSION="2.1.0-owner-preview.5";
const source=typeof __VITRIFIT_SOURCE__==="undefined"?null:__VITRIFIT_SOURCE__;
export const sourceText=source?source.commit.slice(0,12)+(source.modified?" with uncommitted changes":""):"unknown (built outside Git)";
export const sourceCommit=source?.commit??"";
