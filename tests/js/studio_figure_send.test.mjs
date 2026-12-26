// Send to Figure Studio: only the drawn figure of the latest selection, once, and only if the reply holds its curves.
import assert from "node:assert/strict";
import {pathToFileURL} from "node:url";
const {blocked, difference, figureRevisions, specimens, unsaved} = await import(process.argv[2] ? pathToFileURL(process.argv[2]) : new URL("../../vitrifit_dma/static/figure_send.js", import.meta.url));

const IDS = ["A-1", "A-2", "B-1"];
const drawing = (samples, more = {}) => ({kind: "tensile", template: "T1", format: {template: "T1"}, samples, included: IDS, ...more});
const curve = id => ({role: "signal", label: "Label " + id, pin: {specimen: id}});
const reply = (...ids) => ({panels: [{traces: ids.flatMap(id => [curve(id), {...curve(id), role: "marker"}])}]});
const later = () => { let done, fail; const promise = new Promise((a, b) => { done = a; fail = b; }); return {promise, done, fail}; };
const none = () => { throw Error("must not be reached"); };

// A change closes Send until its own preview is drawn. Late previews in any order do not open it.
{
  const rev = figureRevisions();
  assert.equal(rev.canSend, false);
  const one = rev.ask(), two = rev.ask(), three = rev.ask();
  assert.equal(rev.draw(two, drawing(["A-1", "A-2"])), false);
  assert.equal(rev.draw(one, drawing(["A-1"])), false);
  assert.equal(rev.canSend, false);
  assert.equal(await rev.send(none, none), false);
  assert.equal(rev.draw(three, drawing(["B-1"])), true);
  assert.equal(rev.canSend, true);
  const sent = [];
  assert.equal(await rev.send(async f => (sent.push(f.samples), reply("B-1")), t => sent.push(specimens(t.panels[0]))), true);
  assert.deepEqual(sent, [["B-1"], ["B-1"]]);
  rev.ask();
  assert.equal(rev.canSend, false);
}
// New data without a new preview closes Send too. Settings of the last request may still be kept, those of an older one not.
{
  const rev = figureRevisions(), old = rev.ask(), run = rev.ask();
  rev.change();
  assert.ok(rev.isLastAsked(run) && !rev.isLastAsked(old) && !rev.isLatest(run) && !rev.asked);
  assert.equal(rev.draw(run, drawing(IDS)), false);
  rev.forget();
  assert.equal(rev.isLastAsked(run), false);
}
// A change during the transfer refuses the reply, also when the new preview is already drawn.
for (const redrawn of [false, true]) {
  const rev = figureRevisions(), wait = later();
  rev.draw(rev.ask(), drawing(IDS));
  const sending = rev.send(() => wait.promise, none);
  const next = rev.ask();
  if (redrawn) rev.draw(next, drawing(["A-1"]));
  wait.done(reply(...IDS));
  await assert.rejects(sending, /changed while it was being sent/);
  assert.equal(rev.canSend, redrawn);
}
// Several presses send one figure. After it, or after a failure, Send works again.
{
  const rev = figureRevisions(), wait = later();
  let requests = 0, delivered = 0;
  rev.draw(rev.ask(), drawing(IDS));
  const send = () => rev.send(() => (requests++, wait.promise), () => delivered++);
  const first = send();
  assert.equal(rev.canSend, false);
  assert.deepEqual(await Promise.all([send(), send()]), [false, false]);
  wait.done(reply(...IDS));
  assert.equal(await first, true);
  assert.deepEqual([requests, delivered], [1, 1]);
  await assert.rejects(rev.send(async () => { throw Error("offline"); }, none), /offline/);
  assert.equal(rev.canSend, true);
  assert.equal(await send(), true);
  assert.equal(delivered, 2);
}
// The reply must hold exactly the ticked and included specimens, in every panel.
{
  const ok = (f, t) => assert.equal(difference(f, t), null), no = (f, t) => assert.match(difference(f, t), /do not match/);
  ok(drawing(["A-1", "B-1"]), reply("A-1", "B-1"));
  no(drawing(["A-1", "B-1"]), reply("A-1", "A-2", "B-1"));
  no(drawing(["A-1", "B-1"]), reply("A-1"));
  no(drawing(["A-1", "B-1"]), reply("B-1", "A-1"));
  const marks = id => ({panels: [{traces: [...reply("A-1").panels[0].traces, {...curve(id), role: "marker"}]}]});
  no(drawing(["A-1", "B-1"]), marks("B-1"));
  no(drawing(["A-1"]), marks("B-1"));
  ok(drawing(IDS, {included: ["A-1", "B-1"]}), reply("A-1", "B-1"));
  const both = drawing(["A-1", "B-1"], {template: "F2"});
  ok(both, {panels: [...reply("A-1", "B-1").panels, ...reply("A-1", "B-1").panels]});
  no(both, {panels: [...reply("A-1", "B-1").panels, ...reply("A-1").panels]});
  no(both, {panels: []});
  ok(drawing(["A-2", "B-1"], {template: "F1"}), reply("A-2"));
  no(drawing(["A-2", "B-1"], {template: "F3"}), reply("B-1"));
  // Summary figures omit a specimen without a valid value, but never add one.
  const group = (...ids) => ({panels: [{traces: [{role: "group", pin: {members: ids.slice(1).map(specimen => ({specimen})), skipped: [{specimen: ids[0]}]}}]}]});
  for (const template of ["T2", "F4"]) {
    ok(drawing(["A-1", "A-2"], {template}), group("A-1", "A-2"));
    ok(drawing(["A-1", "A-2"], {template}), reply("A-2"));
    no(drawing(["A-1", "A-2"], {template}), group("A-1", "B-1"));
  }
  // Materials choose the specimens of T3 and T4.
  for (const template of ["T3", "T4"]) { ok(drawing([], {template}), reply("B-1")); assert.equal(blocked(drawing([], {template})), null); }
  assert.match(blocked(drawing([])), /Tick at least one/);
  const rev = figureRevisions();
  rev.draw(rev.ask(), drawing([]));
  assert.equal(rev.canSend, false);
  rev.draw(rev.ask(), drawing(["A-1"]));
  await assert.rejects(rev.send(async () => reply("A-1", "A-2"), none), /do not match/);
}
// Export follows the same rule, but several files may be made at once. Without a drawn selection it refuses aloud.
{
  const rev = figureRevisions(), wait = later(), saved = [], save = file => { saved.push(file); return file; };
  await assert.rejects(rev.export(none, none), /not ready/);
  rev.draw(rev.ask(), drawing(["A-1"]));
  const both = [rev.export(async f => f.samples[0] + ".svg", save), rev.export(async f => f.samples[0] + ".pdf", save)];
  assert.deepEqual(await Promise.all(both), ["A-1.svg", "A-1.pdf"]);
  const late = rev.export(() => wait.promise, save);
  rev.ask();
  assert.equal(rev.canExport, false);
  wait.done("old.png");
  await assert.rejects(late, /changed while it was being exported. No file was saved/);
  rev.draw(rev.ask(), drawing([]));
  await assert.rejects(rev.export(none, none), /not ready/);
  assert.deepEqual(saved, ["A-1.svg", "A-1.pdf"]);
}
// While the project itself is being changed, nothing leaves. A reply that was asked for before the change is refused too.
{
  const rev = figureRevisions(), wait = later();
  rev.draw(rev.ask(), drawing(IDS));
  const sending = rev.send(() => wait.promise, none), first = rev.hold(), second = rev.hold();
  assert.ok(rev.held && !rev.canExport && !rev.canSend);
  first(); first();
  assert.equal(rev.canExport, false);
  second();
  assert.ok(!rev.held && rev.canExport);
  wait.done(reply(...IDS));
  await assert.rejects(sending, /changed while it was being sent/);
  assert.equal(await rev.send(async () => reply(...IDS), () => {}), true);
}
// After a failed preview the saved file decides whether the last change is in it.
{
  const old = {template: "T1", height_mm: 70, colors: {}}, all = IDS.map(sample_id => ({sample_id, included: sample_id !== "B-1"}));
  const lacks = (change, samples, format = old) => unsaved({format: old, samples: ["A-1"], shown: old, specimens: all, ...change}, {format, ...(samples === undefined ? {} : {samples})});
  assert.deepEqual(lacks({}, ["A-1"]), []);
  assert.deepEqual(lacks({}, IDS), ["ticks"]);
  assert.deepEqual(lacks({format: {...old, height_mm: 80}}, IDS), ["ticks", "settings"]);
  assert.deepEqual(lacks({format: {...old, height_mm: 80}}, ["A-1"], {...old, height_mm: 80}), []);   // stored, although it could not be drawn
  assert.deepEqual(lacks({format: {...old, height_mm: 80}}, undefined), ["settings"]);                // a format file has no ticks
  assert.deepEqual(lacks({format: {template: "T1"}}, ["A-1"]), ["settings"]);                         // a reset that was not stored
  assert.deepEqual(lacks({format: {template: "T1"}}, ["A-1"], {...old, height_mm: 60}), []);
  assert.deepEqual(lacks({samples: ["A-1", "A-2"]}, null), []);                                       // null: all included specimens
  assert.deepEqual(lacks({}, null), ["ticks"]);
  assert.deepEqual(lacks({samples: ["A-1", "removed"]}, ["A-1"]), []);
}
console.log("Send to Figure Studio: revisions, late replies, repeated presses and curve ids");
