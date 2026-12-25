/// <reference types="vite/client" />
/** Where a method plugs into the frame. A folder in `methods` whose index.ts exports a Method by default is found by itself.
 *
 * The folder name is the `kind` in the analysis file and the package name in vitrifit3/methods. See docs/v3/METHODS.md. */
import type {ComponentType} from "react";
import type {Doc, ReadFile, Sheet, Style} from "./common.ts";

/** What every step gets. */
export type Step<A = any, F extends Style = any> = {doc: Doc<A, F>; name: string; fonts: string[];
  setAnalysis: (f: (a: A) => A) => void;
  /** Stores the settings that changed; null forgets all of them except `plot`. */
  setFigure: (patch: Partial<F> | null) => void;
  go: (step: string) => void; fail: (e: unknown) => void;
  /** The cells of each source file by its SHA-256, and what was said while reading them. */
  grids: Record<string, Sheet[]>; notes: string[]; add: () => void; paste: () => void};

export type Method<A = any> = {
  /** The first step shows `notes` itself and checks the data. The last one is the figure. */
  steps: {name: string; view: ComponentType<Step<A, any>>}[];
  /** Shown before the first file. */
  hint: string;
  accept?: string;
  /** Own request that reads a source file, such as "ftir/read". It takes a Source and answers a ReadFile, as "read" does. */
  read?: string;
  newAnalysis: () => A;
  /** The analysis with the data of one file. Return the same analysis and a note when nothing in the file fits. */
  add: (file: ReadFile, analysis: A) => {analysis: A; notes: string[]};
  /** SHA-256 of every source that the analysis uses. The others are removed from the file. */
  sources: (analysis: A) => string[];
  /** Main result in a few words, for the list of recent analyses. */
  summary: (analysis: A) => string;
  /** The step to show when a saved analysis is opened. */
  openAt: (analysis: A) => string;
  fileName: (analysis: A) => string;
  /** Suffixes of older files that hold such an analysis, such as [".vdma"]. The frame posts the file to /api/<kind>/legacy, which answers
   * {doc, notes}; doc is null when the file has nothing for this method. The analysis opens as not saved, so the old file stays as it is. */
  legacy?: string[];
  /** Receives `info` of the Python side once. */
  setup?: (info: any) => void};

const found = import.meta.glob<Method>("./methods/*/index.ts", {eager: true, import: "default"});
export const LEGACY = () => [...new Set(Object.values(METHODS).flatMap(m => m.legacy ?? []))];
export const METHODS: Record<string, Method> = Object.fromEntries(Object.entries(found).map(([path, m]) => [path.split("/")[2], m]));
