// Which figure is wanted, which one is drawn, and what may be exported or sent to Figure Studio.
// Every change of ticks, settings, data or kind makes a new revision. Only the drawn figure of the latest revision
// can be used, and a reply counts only while that revision is still the latest. No page access here.
export function figureRevisions() {
  let wanted = 0, asked = -1, drawn = null, sending = false, held = 0, holds = 0;
  const figure = () => drawn && drawn.run === wanted ? drawn : null;
  return {
    change() { wanted += 1; },
    /** A preview is asked for. Returns its revision. */
    ask() { wanted += 1; asked = wanted; return asked; },
    get asked() { return asked === wanted; },
    isLatest(run) { return run === wanted; },
    /** No newer preview was asked for, so its settings are the ones to keep, also when it is no longer shown. */
    isLastAsked(run) { return run === asked; },
    /** Another project: replies for the last one mean nothing. */
    forget() { wanted += 1; asked = -1; },
    /** The preview of a revision arrived. An older one is refused. */
    draw(run, content) {
      if (run !== wanted) return false;
      drawn = {...content, run};
      return true;
    },
    get figure() { return figure(); },
    get sending() { return sending; },
    get canSend() { return !sending && this.canExport; },
    get canExport() { return !!figure() && !held && !blocked(figure()); },
    get held() { return held > 0; },
    /** A request that changes the project has started. Until its reply is here, the page may show other data than the server holds.
     * Returns the function that ends this. */
    hold() {
      let open = true;
      held += 1; holds += 1;
      return () => { if (open) held -= 1; open = false; };
    },
    /** Asks for something made from the drawn figure. use gets the reply only if nothing changed meanwhile. */
    async take(request, use, words) {
      if (!this.canExport) throw Error('The preview of this selection is not ready yet.');
      const wantedFigure = figure(), at = holds, reply = await request(wantedFigure);
      if (figure() !== wantedFigure || holds !== at) throw Error(`The figure changed while it was being ${words[0]}. ${words[1]} again when the preview is ready.`);
      return use(reply, wantedFigure);
    },
    /** A file of the drawn figure. */
    export(request, save) { return this.take(request, save, ['exported', 'No file was saved. Export it']); },
    /** Sends the drawn figure once. deliver gets a reply only if it holds exactly this figure. */
    async send(request, deliver) {
      if (!this.canSend) return false;
      sending = true;
      try {
        return await this.take(request, (transfer, sent) => {
          const problem = difference(sent, transfer);
          if (problem) throw Error(problem);
          deliver(transfer);
          return true;
        }, ['sent', 'Nothing was sent. Send it']);
      } finally { sending = false; }
    },
  };
}

// T3 and T4 take their specimens from the materials, not from the ticks.
const ONE = ['F1', 'F3'], ALL = ['F2', 'T1'], SOME = ['F4', 'T2'];
const ticksUsed = template => [...ONE, ...ALL, ...SOME].includes(template);

/** The reason why a drawn figure cannot be sent or exported. Without ticks the server draws all specimens, which nobody selected. */
export function blocked({template, samples}) {
  return ticksUsed(template) && !samples.length ? 'Tick at least one to send or export.' : null;
}

/** Specimen ids of a panel in drawing order, of all traces or of its curves only. Group statistics name their members. */
export function specimens(panel, curves = false) {
  return [...new Set(panel.traces.filter(t => !curves || t.role === 'signal').flatMap(t => t.pin.members ? [...t.pin.members, ...(t.pin.skipped || [])].map(m => m.specimen) : [t.pin.specimen]))];
}

/** Compares a reply with the ticks. included: ids that the project includes, as only those are drawn. */
export function difference({template, samples, included}, transfer) {
  if (!ticksUsed(template)) return null;
  const drawn = samples.filter(id => included.includes(id)), expected = ONE.includes(template) ? drawn.slice(0, 1) : drawn;
  // A mark without its curve is not enough, and no trace may belong to another specimen.
  const matches = p => specimens(p).every(id => expected.includes(id)) &&
    (SOME.includes(template) || JSON.stringify(specimens(p, true)) === JSON.stringify(expected));
  return transfer.panels.length && transfer.panels.every(matches) ? null :
    'The curves in the reply do not match the selection. Nothing was sent. Check the ticks and send again.';
}

/** What a saved figure lacks of a change whose preview failed: 'ticks', 'settings', both or nothing. shown: the settings that the last good
 * preview stored. A format file has no ticks, and null means all included specimens. */
export function unsaved({format, samples, shown, specimens: all}, file) {
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b), ids = all.map(s => s.sample_id);
  const kept = file.samples === null ? all.filter(s => s.included).map(s => s.sample_id) : file.samples;
  const ticks = kept !== undefined && !same(samples.filter(id => ids.includes(id)), kept);
  // A reset names only the template. The other settings are then the defaults, which only the server knows.
  const reset = Object.keys(file.format).some(k => !(k in format)) && Object.keys(shown).every(k => same(shown[k], file.format[k]));
  return [...(ticks ? ['ticks'] : []), ...(reset || Object.keys(format).some(k => !same(format[k], file.format[k])) ? ['settings'] : [])];
}
