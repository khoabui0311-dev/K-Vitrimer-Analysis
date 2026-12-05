// CL-69: export file names are explicit, Windows-safe and match the chosen format.
// Run: node --experimental-strip-types --test tests/js/cl69_figure_export.test.mjs   (Node 22)
import test from "node:test";
import assert from "node:assert/strict";
import {exportFileName,extensionFor,formatBytes} from "../../vitrifit2/web/src/figureExport.ts";

test("the extension follows the chosen format",()=>{
  assert.equal(exportFileName("A-1 Arrhenius","tiff"),"A-1 Arrhenius.tiff");
  assert.equal(exportFileName("A-1 Arrhenius","jpeg"),"A-1 Arrhenius.jpg");
  assert.equal(exportFileName("A-1 Arrhenius","svg"),"A-1 Arrhenius.svg");
  assert.equal(extensionFor("jpeg"),"jpg");
});

test("a typed matching alias is kept; another image extension is replaced",()=>{
  assert.equal(exportFileName("Fig 3.tif","tiff"),"Fig 3.tif");
  assert.equal(exportFileName("Fig 3.JPEG","jpeg"),"Fig 3.JPEG");
  assert.equal(exportFileName("Fig 3.png","pdf"),"Fig 3.pdf");
  assert.equal(exportFileName("τ at 120 °C v1.2","png"),"τ at 120 °C v1.2.png");   // not an image extension: kept as text
});

test("characters Windows refuses are removed and reserved names are avoided",()=>{
  assert.equal(exportFileName('a/b\\c:d*e?f"g<h>i|j',"pdf"),"a b c d e f g h i j.pdf");
  assert.equal(exportFileName("  trailing dots...  ","png"),"trailing dots.png");
  assert.equal(exportFileName("CON","svg"),"_CON.svg");
  assert.equal(exportFileName("","tiff"),"VitriFit figure.tiff");
  assert.equal(exportFileName("x".repeat(300),"pdf").length,124);
});

test("sizes are reported in readable units",()=>{
  assert.equal(formatBytes(512),"512 B");
  assert.equal(formatBytes(2048),"2.0 KB");
  assert.equal(formatBytes(3*1024*1024),"3.0 MB");
});
