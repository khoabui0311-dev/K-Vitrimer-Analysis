#!/usr/bin/env node
// One command to check this repository and get a short, evidence-based answer. Node 22, no packages, no network
// (only "resume <PR number>" and gates marked "ci" ask GitHub through the gh command).
//
//   node tools/verify.mjs list                       checks, tiers and what each needs
//   node tools/verify.mjs <tier|check> [...]         run them (quick, numeric, browser, full, or one check)
//   node tools/verify.mjs focus [--base REF] [--files a,b] [--dry]   tests near the changed files
//   node tools/verify.mjs repeat N <check|test file> the same thing N times: is it flaky?
//   node tools/verify.mjs handoff --done ".." --next ".." [--open ".."]   checkpoint for a PR description
//   node tools/verify.mjs resume <PR number|file|->  read a checkpoint and compare it with this checkout
//   node tools/verify.mjs stale                      dead links, branches and commits in Markdown files
//
// Exit: 0 PASS, 1 FAIL, 2 INCOMPLETE (something could not run: never reported as a pass).
// A PASS is a self-check by whoever ran it. It is not an independent review and accepts no scientific change.
// Settings: tools/verify.json. Full output and a JSON record go to <git dir>/kpa-verify/, which is never committed.
// The same file is used in every KPA repository; change it in the Library (tests/verify-runner.test.mjs), then copy it.
import { spawn, spawnSync, execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, readlinkSync, writeFileSync } from 'node:fs';
import { availableParallelism } from 'node:os';
import path from 'node:path';

const argv = process.argv.slice(2), CODE = { PASS: 0, FAIL: 1, INCOMPLETE: 2 }, WIN = process.platform === 'win32';
const die = m => { console.error(m); process.exit(2); };
process.on('uncaughtException', e => die(`verify.mjs stopped, nothing is verified: ${e.message}`));   // Node would exit 1, which means FAIL here
const sh = (cmd, ...a) => { try { return execFileSync(cmd, a, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], maxBuffer: 1 << 28 }).trimEnd(); } catch { return null; } };
const git = (...a) => sh('git', ...a);
const names = (cmd, ...a) => (git(cmd, '-z', ...a) || '').split('\0').filter(Boolean);   // -z: names with accents or quotes come unchanged
const root = git('rev-parse', '--show-toplevel'); if (!root) die('not inside a git repository');
process.chdir(root);
// a branch made before this tool existed is checked with the settings beside the runner that was started
const cfg = JSON.parse(readFileSync(existsSync('tools/verify.json') ? 'tools/verify.json' : new URL('verify.json', import.meta.url), 'utf8')), checks = cfg.checks;
const store = path.resolve(git('rev-parse', '--git-path', 'kpa-verify')); mkdirSync(store, { recursive: true });
const opt = name => { const i = argv.indexOf(`--${name}`); return i < 0 ? undefined : argv.splice(i, 2)[1]; };
const OPTIONS = { focus: ['--base', '--files', '--dry'], handoff: ['--done', '--next', '--open'], '--help': ['--help'] };
argv.forEach((a, i) => { if (!a.startsWith('--') || (argv[0] === 'handoff' && OPTIONS.handoff.includes(argv[i - 1]))) return;
  if (!(OPTIONS[argv[0]] || []).includes(a)) die(`unknown option ${a}`);
  if (!['--dry', '--help'].includes(a) && (!argv[i + 1] || argv[i + 1].startsWith('--'))) die(`${a} needs a value`); });

/* ---------- exact state of the checkout ---------- */
function state() {
  const sha = git('rev-parse', 'HEAD'), status = git('status', '--porcelain', '--untracked-files=all');
  if (!sha || status === null) die('git cannot read the state of this checkout: nothing is verified');
  // files that git was told to ignore changes in (assume-unchanged, skip-worktree) never show in "git status"
  const hidden = names('ls-files', '-v').filter(l => /^[a-zS]/.test(l)).map(l => l.slice(2)).filter(f => existsSync(f) && git('hash-object', '--', f) !== git('rev-parse', `:${f}`));
  if (!status && !hidden.length) return { sha, dirty: false, id: sha.slice(0, 12) };
  const diff = git('diff', 'HEAD', '--binary', '--no-ext-diff', '--no-textconv'); if (diff === null) die('git cannot read the uncommitted changes: nothing is verified');
  const h = createHash('sha256').update(diff);
  for (const f of [...names('ls-files', '-o', '--exclude-standard'), ...hidden]) {
    const kind = lstatSync(f);                 // a link counts by its target name, a repository inside this one by its commit and status
    h.update(f).update(kind.isSymbolicLink() ? readlinkSync(f) : kind.isDirectory() ? `${git('-C', f, 'rev-parse', 'HEAD')} ${git('-C', f, 'status', '--porcelain')}` : readFileSync(f));
  }
  return { sha, dirty: true, id: `${sha.slice(0, 12)}+${h.digest('hex').slice(0, 8)}` };
}
const label = s => `${s.sha.slice(0, 12)} (${s.dirty ? `with uncommitted changes, ${s.id.split('+')[1]}` : 'clean'})`;

/* ---------- environment ---------- */
const venv = ['.venv/bin/python', '.venv/Scripts/python.exe'].find(p => existsSync(p));
const python = process.env.PYTHON || (venv ? path.resolve(venv) : sh('python', '--version') !== null ? 'python' : 'python3');
const env = { ...process.env, PYTHONDONTWRITEBYTECODE: '1', NO_COLOR: '1', FORCE_COLOR: '0' };
const chromium = [process.env.CHROMIUM_PATH, process.env.CHROMIUM_EXECUTABLE, '/opt/pw-browsers/chromium', '/usr/bin/chromium'].find(p => p && existsSync(p));
for (const k of ['PYTEST_ADDOPTS', 'PYTHONOPTIMIZE', 'NODE_TEST_CONTEXT']) delete env[k];   // they can deselect tests, or switch "assert" off
if (chromium) env.CHROMIUM_PATH = env.CHROMIUM_EXECUTABLE = chromium;
if (cfg.pythonpath) {                         // these folders and all below them, as tools/run_tests.sh of the Library does
  const below = d => [d, ...readdirSync(d, { withFileTypes: true }).filter(e => e.isDirectory() && e.name !== '__pycache__').flatMap(e => below(path.join(d, e.name)))];
  env.PYTHONPATH = cfg.pythonpath.filter(p => existsSync(p)).flatMap(below).join(path.delimiter);
}
const seen = {};
// "path/in/repo", "py:module" (importable) or "cmd:name" (on PATH)
const has = n => seen[n] ??= n.startsWith('py:') ? sh(python, '-c', `import ${n.slice(3)}`) !== null
  : n.startsWith('cmd:') ? sh(WIN ? 'where' : 'which', n.slice(4)) !== null : existsSync(n);

/* ---------- run one check ---------- */
const clean = t => t.replace(/\x1b\[[0-9;?]*[A-Za-z]/g, '').replace(/\r/g, '\n');
function count(text) {                       // test counts of pytest, node --test, vitest; else what the script printed
  const last = re => [...text.matchAll(re)].at(-1);
  let m = last(/^=*\s*((?:\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?|subtests passed),? ?)+)in [\d.]+s.*$/gm);
  if (m) return { tests: +(m[1].match(/(\d+) passed/)?.[1] || 0), failed: /\d (failed|error)/.test(m[1]), text: m[1].replace(/,? *\d+ warnings?/, '').trim() };
  if (last(/^no tests ran/gm)) return { tests: 0, text: 'no tests ran' };
  if ((m = last(/^(?:#|ℹ) pass (\d+)$/gm))) {
    const n = k => +(last(new RegExp(`^(?:#|ℹ) ${k} (\\d+)$`, 'gm'))?.[1] || 0);
    return { tests: +m[1], failed: n('fail') + n('cancelled') > 0, text: `${m[1]} passed` + ['fail', 'skipped', 'cancelled', 'todo'].filter(n).map(k => `, ${n(k)} ${k}`).join('') };
  }
  if ((m = last(/^\s*Tests\s+(.*\d+ (?:passed|failed|skipped).*)$/gm))) return { tests: +(m[1].match(/(\d+) passed/)?.[1] || 0), failed: /\d failed/.test(m[1]), text: m[1].replace(/\s*\(\d+\)/, '').replace(/ \| /g, ', ') };
  return null;
}
function excerpt(text) {                     // at most 16 short lines: where it failed, and the end
  const lines = clean(text).split('\n').map(l => l.trimEnd()).filter(l => l && !/^[=-]{5,}|"(GET|POST|PUT|DELETE) \/.* HTTP\//.test(l));
  const hit = lines.filter(l => /^(FAILED|ERROR)\b|^E\s{2,}\S|not ok \d|node FAIL|✖ |✗ |× |[\w.]*Error(:| \[)|error TS\d+|AssertionError/.test(l.trim()));
  return [...new Set([...hit.slice(0, 11), ...lines.slice(-5)])].map(l => l.length > 200 ? `${l.slice(0, 200)}…` : l);
}
function kill(child) { if (WIN) spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F']); else try { process.kill(-child.pid, 'SIGKILL'); } catch { /* already gone */ } }
async function run(id, c, log, files, s) {
  const base = { id, command: null, seconds: 0 };
  if (c.external) return external(id, c, s);
  const gone = [].concat(c.exists || []).filter(p => !existsSync(p));
  if (gone.length) return { ...base, status: 'NOT_RUN', detail: `not on this commit: ${gone.join(', ')}` };
  const need = [...(c.run.includes('{python}') && sh(python, '--version') === null ? ['Python'] : []), ...[].concat(c.needs || []).filter(n => !has(n))];
  if (need.length) return { ...base, status: 'NOT_RUN', detail: `missing ${need.join(', ')}; set-up: ${WIN ? (c.setup || cfg.setup).replaceAll('.venv/bin/', '.venv/Scripts/') : c.setup || cfg.setup}` };
  let command = c.run.replaceAll('{python}', /\s/.test(python) ? `"${python}"` : python)
    .replaceAll('{out}', `"${path.join(store, 'out')}"`);        // a place for build products, outside the checkout; .git is a file in a worktree
  if (files) command = command.replaceAll('{files}', files.map(f => `"${f}"`).join(' '));
  const at = Date.now(); let text = '';
  const child = spawn(command, { shell: true, cwd: c.cwd || '.', env: { ...env, ...cfg.env, ...c.env }, detached: !WIN, stdio: ['ignore', 'pipe', 'pipe'] });
  for (const s of [child.stdout, child.stderr]) { s.setEncoding('utf8'); s.on('data', d => { text += d; }); }
  let late = false; const limit = (c.timeout || 600) * 1000, timer = setTimeout(() => { late = true; kill(child); }, limit);
  const stop = () => { kill(child); setTimeout(() => process.exit(130), 50); }; process.on('SIGINT', stop); process.on('SIGTERM', stop);
  const exit = await new Promise(r => { child.on('close', (n, sig) => r(n ?? sig)); child.on('error', e => { text += e; r(-1); }); });
  if (!WIN) kill(child);                      // what the check left running (a server, a browser) must not serve the next one
  clearTimeout(timer); process.off('SIGINT', stop); process.off('SIGTERM', stop);
  writeFileSync(log, text);
  const out = clean(text), n = count(out), r = { ...base, command, cwd: c.cwd, exit, seconds: (Date.now() - at) / 1000, log, bytes: Buffer.byteLength(text), tests: n?.tests };
  // a runner that collects nothing can still end with 0: that is not a pass
  const own = c.steps ? [...out.matchAll(new RegExp(c.steps, 'gm'))].map(m => +m[1]) : [], steps = own.reduce((a, b) => a + b, 0);
  const empty = (c.tests && !n?.tests) || (c.steps && !steps);
  r.status = late || exit !== 0 || empty || n?.failed ? 'FAIL' : 'PASS';
  r.detail = late ? `stopped after ${limit / 1000} s` : [c.steps ? steps && `${steps} steps passed${own.length > 1 ? ` in ${own.length} parts` : ''}` : n?.text, empty && exit === 0 && 'no test ran', exit !== 0 && `exit ${exit}`].filter(Boolean).join(', ') || 'exit 0';
  if (r.status === 'FAIL') r.excerpt = excerpt(text);
  return r;
}
// A gate this machine cannot run: only GitHub Actions results for this exact commit count. "ci" lists the jobs, and each
// must be there. A pull request run normally tests a merge with the base branch: that is this commit only when the base
// has nothing new, or when the workflow checks out the head itself ("ciHead" in the settings).
function external(id, c, s) {
  const r = { id, command: null, seconds: 0, status: 'NOT_RUN', detail: c.external };
  if (!c.ci || s.dirty) return r;
  const slug = git('remote', 'get-url', 'origin')?.match(/([^/:]+\/[^/]+?)(?:\.git)?$/)?.[1];
  const get = (what, key) => { const all = []; for (let page = 1; ; page++) { const x = JSON.parse(sh('gh', 'api', `repos/${slug}/${what}per_page=100&page=${page}`)); all.push(...x[key]); if (!x[key].length || all.length >= x.total_count) return all; } };
  let jobs, flows; try { jobs = get(`commits/${s.sha}/check-runs?`, 'check_runs'); flows = new Map(get(`actions/runs?head_sha=${s.sha}&`, 'workflow_runs').map(f => [String(f.id), f])); } catch { return { ...r, detail: `${c.external}; GitHub could not be asked` }; }
  const behind = {}, exact = f => c.ciHead || !/^pull_request/.test(f.event) || (f.pull_requests?.length === 1 && (behind[f.pull_requests[0].base.ref] ??= sh('gh', 'api', `repos/${slug}/compare/${f.pull_requests[0].base.ref}...${s.sha}`, '-q', '.behind_by')) === '0');
  const mine = jobs.filter(x => x.head_sha === s.sha && x.app?.slug === 'github-actions').map(x => ({ ...x, flow: flows.get(x.details_url?.match(/\/actions\/runs\/(\d+)/)?.[1]) })).filter(x => x.flow?.head_sha === s.sha);
  // of several runs of one job the newest counts; a cancelled run says nothing, so it counts only when it is alone
  const found = [].concat(c.ci).flatMap(want => {
    const jobs = [...new Set(mine.map(x => x.name).filter(n => new RegExp(want).test(n)))];
    return jobs.length ? jobs.map(name => {
      const use = mine.filter(x => x.name === name && exact(x.flow)).sort((a, b) => (a.conclusion === 'cancelled' ? 0 : 1) - (b.conclusion === 'cancelled' ? 0 : 1) || a.id - b.id), x = use.at(-1);
      if (!x) return { status: 'NOT_RUN', text: `${name}: ran only on a merge with a newer base` };
      const bad = x.status === 'completed' && !['success', 'cancelled', 'skipped', 'neutral'].includes(x.conclusion), again = use.slice(0, -1).some(y => y.conclusion === 'failure');
      return { status: bad ? 'FAIL' : x.status === 'completed' && x.conclusion === 'success' ? 'PASS' : 'NOT_RUN', text: `${name}: ${x.conclusion || x.status}${again ? ' (an earlier run failed)' : ''}`, url: x.html_url };
    }) : [{ status: 'NOT_RUN', text: `no job ${want}` }];
  });
  return { ...r, status: ['FAIL', 'NOT_RUN'].find(k => found.some(x => x.status === k)) || 'PASS', detail: `CI ${found.map(x => x.text).join('; ')}`, url: found.find(x => x.url)?.url };
}

/* a check with "glob" and "shards" becomes that many parts, each with every Nth file */
function split(j) {
  const c = j.check; if (!c.glob) return [j];
  const all = names('ls-files', '-co', '--exclude-standard', '--', c.glob).filter(f => existsSync(f)).sort(), n = Math.min(c.shards || 1, all.length);
  return n < 2 ? [{ ...j, files: all }] : Array.from({ length: n }, (_, k) => ({ ...j, id: `${j.id}-${k + 1}/${n}`, files: all.filter((_, i) => i % n === k) }));
}

/* ---------- run a set, print a short table, keep the evidence ---------- */
const read = f => { try { return JSON.parse(readFileSync(f, 'utf8')); } catch { return null; } };
async function verify(title, jobs, notes = []) {
  const before = state(), started = new Date().toISOString(), dir = path.join(store, before.id); mkdirSync(dir, { recursive: true });
  console.log(`VERIFY ${title} | ${cfg.name} | ${label(before)}`);
  // the same command at the same state keeps one record, and that record lists the earlier results: a pass after a failure must show
  const args = process.argv.slice(2), asked = args.join(' '), short = asked.replace(/[^\w.-]+/g, '-').slice(0, 60);
  const name = short === asked ? short : `${short}-${createHash('sha256').update(JSON.stringify(args)).digest('hex').slice(0, 6)}`, file = path.join(dir, `${name}.json`), last = read(file);
  const earlier = last ? [...(last.earlier || []), { started: last.started, verdict: last.verdict, failed: last.results.filter(r => r.status === 'FAIL').map(r => r.id) }] : [];
  const results = [], at = Date.now();
  jobs = jobs.flatMap(split); const running = [];
  const start = (j, i) => {
    const broken = [].concat(j.check.after || []).filter(id => results.some(r => r.id === id && r.status !== 'PASS'));
    return broken.length ? { id: j.id, command: null, seconds: 0, status: 'NOT_RUN', detail: `needs ${broken.join(', ')} to pass first` } : run(j.id, j.check, path.join(dir, `${name}-${earlier.length ? `run${earlier.length + 1}-` : ''}${i}-${j.id.replace('/', 'of')}.log`), j.files, before);
  };
  // neighbours with the same "lane" run side by side (at most one per processor, four in all); everything else runs alone
  for (let i = 0; i < jobs.length;) {
    let end = i + 1; while (jobs[i].check.lane && jobs[end]?.check.lane === jobs[i].check.lane) end++;
    let next = i; const worker = async () => { while (next < end) { const k = next++; running[k] = await start(jobs[k], k); } };
    const workers = Array.from({ length: Math.min(end - i, 4, availableParallelism()) }, worker); await Promise.all(workers);
    for (; i < end; i++) report(running[i]);
  }
  function report(r) {
    results.push(r);
    console.log(`${r.status.padEnd(8)}${r.id.padEnd(20)} ${r.seconds ? `${r.seconds.toFixed(1)}s`.padStart(7) : '      -'}  ${r.detail}`);
    if (r.excerpt && results.some(x => x !== r && x.excerpt?.[0] === r.excerpt[0])) console.log(`   | same first error as above; full output: ${r.log}`);
    else if (r.excerpt) { for (const l of r.excerpt) console.log(`   | ${l}`); console.log(`   | full output: ${r.log}`); }
  }
  for (const n of notes) console.log(`NOTE    ${n}`);
  const after = state(); if (after.id !== before.id) notes.push('files changed while the checks ran') && console.log('NOTE    files changed while the checks ran: run again');
  const verdict = results.some(r => r.status === 'FAIL') ? 'FAIL' : !results.length || notes.length || results.some(r => r.status !== 'PASS') ? 'INCOMPLETE' : 'PASS';
  const wrong = earlier.filter(e => e.verdict === 'FAIL');
  if (wrong.length && verdict !== 'FAIL') console.log(`NOTE    failed ${wrong.length} time(s) before at this same state (${[...new Set(wrong.flatMap(e => e.failed))].join(', ')}): find out why before relying on this result`);
  writeFileSync(file, JSON.stringify({ kind: 'self-check', title, args, earlier, name: cfg.name, state: before, started, verdict, notes, system: { platform: process.platform, node: process.version, python: sh(python, '--version') }, results }, null, 1));
  console.log(`VERDICT ${verdict} | ${results.filter(r => r.status === 'PASS').length}/${results.length} passed | ${((Date.now() - at) / 1000).toFixed(0)}s | ${file}`);
  return verdict;
}
const job = id => ({ id, check: checks[id] });
const first = ids => [...new Set(ids.flatMap(id => [...[].concat(checks[id].after || []), id]))];   // with "after": the build it uses, made now
function select(names) {
  const ids = names.flatMap(n => cfg.tiers[n] || (checks[n] ? [n] : die(`unknown tier or check: ${n}. Known: ${[...Object.keys(cfg.tiers), ...Object.keys(checks)].join(', ')}`)));
  return first(ids).map(job);
}

/* ---------- which tests can reach the changed files ---------- */
const CODEFILE = /\.(py|[cm]?[jt]sx?)$/, posix = p => p.split(path.sep).join('/');
function focus() {
  const given = opt('files'), base = opt('base') || cfg.base;
  let changed;
  if (given) changed = given.split(',').map(f => posix(path.normalize(f)));
  else {
    const from = git('merge-base', base, 'HEAD'); if (!from) die(`no common commit with ${base}: git fetch origin ${base.replace(/^origin\//, '')}, or use --base/--files`);
    changed = [...names('diff', '--name-only', '--no-renames', from), ...names('ls-files', '-o', '--exclude-standard')];
  }
  const ignore = new RegExp(cfg.focus.ignore), relevant = changed.filter(f => !ignore.test(f));
  const files = names('ls-files', '-co', '--exclude-standard').filter(f => CODEFILE.test(f) && !ignore.test(f) && existsSync(f));
  const stem = f => path.posix.basename(f).replace(CODEFILE, ''), users = new Map();
  // A file "uses" a name when an import line or a quoted path mentions it. Names, not resolved modules: rather too many than too few.
  for (const f of files) {
    const t = readFileSync(f, 'utf8');
    const words = [...t.matchAll(/^\s*(?:from\s+[\w.]+\s+import\s+(?:\([^)]*\)|.*)|import\s.*)$/gm)].map(m => m[0]).concat([...t.matchAll(/(['"`])([^'"`\n]{1,160})\1/g)].map(m => m[2]).filter(s => /^[\w./@:-]+$/.test(s)).map(s => s.replace(CODEFILE, '').split('/').at(-1)));
    for (const w of new Set(words.join(' ').match(/[\w-]+/g) || [])) (users.get(w) || users.set(w, []).get(w)).push(f);
  }
  const suites = cfg.focus.suites, picked = new Set(), extra = new Set(), alone = [], wide = new Set(), isTest = f => suites.some(s => new RegExp(s.match).test(f));
  // A file that very many others use (an API module) reaches nearly every test. The search stops there; from what lies
  // behind it only tests that share a rare word with the changed file's name are taken. The rest is counted and printed.
  const tests = files.filter(isTest), hub = f => (users.get(stem(f)) || []).length > Math.max(12, tests.length / 10), parts = f => stem(f).toLowerCase().split(/[^a-z0-9]+/);
  const rare = w => w.length > 2 && tests.filter(t => parts(t).includes(w)).length <= Math.max(2, tests.length / 8);
  const walk = (from, through) => {
    const reach = new Set([from]), queue = [from];
    while (queue.length) {
      const g = queue.pop(); if (g !== from && (isTest(g) || ['__init__', 'index', 'main'].includes(stem(g)))) continue;
      if (g !== from && !through && hub(g)) { wide.add(g); continue; }
      for (const u of users.get(stem(g)) || []) if (!reach.has(u)) { reach.add(u); queue.push(u); }
    }
    return [...reach].filter(t => isTest(t) && existsSync(t));
  };
  const all = new Set();
  for (const f of relevant) {
    const near = walk(f, false), far = walk(f, true), words = parts(f).filter(rare);
    const take = [...near, ...far.filter(t => parts(t).some(w => words.includes(w)))], rules = (cfg.focus.rules || []).filter(r => new RegExp(r.match).test(f));
    take.forEach(t => picked.add(t)); far.forEach(t => all.add(t)); rules.forEach(r => r.checks.forEach(c => extra.add(c)));
    if (!take.length && !rules.length) alone.push(f);
  }
  const left = [...all].filter(t => !picked.has(t)).length;
  const jobs = suites.map(s => ({ id: s.check, check: { ...checks[s.check], glob: undefined, lane: undefined, run: s.run }, files: [...picked].filter(f => new RegExp(s.match).test(f)).sort() })).filter(j => j.files.length);
  return { relevant, ignored: changed.filter(f => ignore.test(f)), jobs: [...jobs, ...first([...extra]).map(job)], picked: picked.size, left, wide: [...wide], notes: alone.length ? [`no test found for: ${alone.slice(0, 12).join(', ')}${alone.length > 12 ? ` and ${alone.length - 12} more` : ''}`] : [] };
}

/* ---------- checkpoints ---------- */
const OPEN = '<!-- kpa-checkpoint v1 -->', CLOSE = '<!-- /kpa-checkpoint -->';
const records = s => { const d = path.join(store, s.id); return existsSync(d) ? readdirSync(d).filter(f => f.endsWith('.json')).map(f => read(path.join(d, f)) || void console.error(`WARNING: unreadable record left out: ${path.join(d, f)}`)).filter(Boolean).sort((a, b) => a.started < b.started ? -1 : 1) : []; };
function handoff() {
  const done = opt('done'), next = opt('next'), open = opt('open'), s = state();
  if (!done || !next) die('handoff needs --done "..." and --next "..."');
  if (s.dirty) die('commit first: a checkpoint names one exact commit');
  const branch = git('branch', '--show-current') || '(detached)', pushed = git('branch', '-r', '--contains', s.sha), one = t => t.replace(/<!--|-->/g, '').replace(/\s+/g, ' ').trim();
  const lines = records(s).map(r => `  - ${r.verdict} \`node tools/verify.mjs ${r.args.map(a => /^[\w./,:=-]+$/.test(a) ? a : JSON.stringify(a)).join(' ')}\`: ${r.results.filter(x => x.status !== 'NOT_RUN').map(x => `${x.id} ${x.status === 'FAIL' ? 'FAIL ' : ''}${x.detail}`).join('; ') || 'nothing ran'}${r.results.some(x => x.status === 'NOT_RUN') ? `; not run: ${r.results.filter(x => x.status === 'NOT_RUN').map(x => x.id).join(', ')}` : ''}${r.notes.length ? `; ${r.notes.join('; ')}` : ''}${r.earlier?.some(e => e.verdict === 'FAIL') ? `; the same command FAILED ${r.earlier.filter(e => e.verdict === 'FAIL').length} time(s) before at this commit` : ''}`);
  console.log([OPEN, `**Checkpoint** \`${branch}\` @ \`${s.sha}\``, `- Done: ${one(done)}`, lines.length ? `- Self-check at this commit (${process.platform}; run by the author's session, not an independent review):` : '- Self-check at this commit: nothing was verified', ...lines, ...(open ? [`- Open: ${one(open)}`] : []), `- Next: ${one(next)}`, CLOSE].join('\n'));
  if (!pushed) console.error('WARNING: this commit is on no remote branch yet; push it or the checkpoint cannot be resumed.');
}
function resume(from) {
  let text;
  if (/^\d+$/.test(from || '')) { const slug = git('remote', 'get-url', 'origin')?.match(/([^/:]+\/[^/]+?)(?:\.git)?$/)?.[1]; text = sh('gh', 'api', `repos/${slug}/pulls/${from}`, '-q', '.body'); if (text === null) die(`cannot read PR ${from}`); }
  else if (from) text = readFileSync(from === '-' ? 0 : from, 'utf8'); else die('resume needs a PR number, a file or -');
  const a = text.lastIndexOf(OPEN), z = text.indexOf(CLOSE, a); if (a < 0 || z < 0) die('no checkpoint there');
  const block = text.slice(a + OPEN.length, z).trim(), sha = block.match(/@ `([0-9a-f]{40})`/)?.[1], s = state();
  console.log(block);
  if (!sha) die('CHECKOUT the checkpoint names no full commit');
  if (git('cat-file', '-t', sha) !== 'commit') die(`CHECKOUT commit ${sha.slice(0, 12)} is not here: fetch its branch`);
  if (sha === s.sha && !s.dirty) return console.log('CHECKOUT is exactly this commit: the self-check applies. It is not an independent acceptance.');
  const ahead = git('rev-list', '--count', `${sha}..HEAD`), behind = git('rev-list', '--count', `HEAD..${sha}`);
  console.log(`CHECKOUT ${label(s)} is ${ahead} ahead and ${behind} behind: the self-check does NOT apply here.${+behind ? ` git checkout ${sha.slice(0, 12)}` : ` Check the difference: node tools/verify.mjs focus --base ${sha.slice(0, 12)}`}`);
  process.exitCode = 2;
}

/* ---------- Markdown that points at things that are gone ---------- */
function stale() {
  const skip = new RegExp(cfg.stale?.ignore || '(?!)'), found = [], remote = (git('for-each-ref', '--format=%(refname:short)', 'refs/remotes', 'refs/heads') || '').split('\n');
  const complete = remote.filter(r => r.startsWith('origin/')).length > 3, shallow = git('rev-parse', '--is-shallow-repository') === 'true';
  for (const f of names('ls-files', '*.md').filter(f => !skip.test(f) && existsSync(f))) {
    const t = readFileSync(f, 'utf8'), add = (kind, what) => found.push({ f, kind, what });
    for (const m of t.replace(/```[\s\S]*?```/g, '').matchAll(/\]\(([^)\s#]+)(?:#[^)]*)?\)/g)) if (!/^[a-z][\w+.-]*:|^\//i.test(m[1]) && !existsSync(path.join(path.dirname(f), decodeURI(m[1])))) add('link', m[1]);
    if (complete) for (const b of new Set([...t.matchAll(/`((?:claude|codex|feature|feat|work|integration)\/[\w.-]+)`/g)].map(m => m[1]))) if (!remote.some(r => r === b || r === `origin/${b}`) && !existsSync(b)) add('branch', b);
    if (!shallow) for (const h of new Set([...t.matchAll(/`([0-9a-f]{7,40})`/g)].map(m => m[1]))) if (/\d/.test(h) && /[a-f]/.test(h) && git('cat-file', '-t', h) === null) add('commit', h);
  }
  // two copies of one skill, because Windows checkouts turn a link into a text file
  for (const d of existsSync('.claude/skills') ? readdirSync('.claude/skills') : []) { const [a, b] = ['.claude', '.agents'].map(r => `${r}/skills/${d}/SKILL.md`); if (existsSync(b) && !readFileSync(a).equals(readFileSync(b))) found.push({ f: b, kind: 'copy', what: `differs from ${a}` }); }
  const by = Object.groupBy(found, x => `${x.f}\t${x.kind}`);
  for (const [k, v] of Object.entries(by).sort((a, b) => b[1].length - a[1].length).slice(0, 40)) console.log(`${k.replace('\t', ': ')} ${v.slice(0, 4).map(x => x.what).join(', ')}${v.length > 4 ? ` and ${v.length - 4} more` : ''}`);
  if (!complete) console.log('NOTE branches not checked: git fetch origin "+refs/heads/*:refs/remotes/origin/*"');
  if (shallow) console.log('NOTE commits not checked: this clone is shallow');
  console.log(`STALE ${found.length} (links ${found.filter(x => x.kind === 'link').length}, branches ${found.filter(x => x.kind === 'branch').length}, commits ${found.filter(x => x.kind === 'commit').length}, copies ${found.filter(x => x.kind === 'copy').length}). A commit can also belong to another repository: read before editing.`);
  process.exitCode = found.length ? 1 : 0;
}

/* ---------- commands ---------- */
const cmd = argv.shift() || 'list';
if (cmd === 'list') {
  for (const [t, ids] of Object.entries(cfg.tiers)) console.log(`${t.padEnd(8)} ${ids.join(' ')}`);
  for (const [id, c] of Object.entries(checks)) console.log(`  ${id.padEnd(20)} ${c.external ? `external: ${c.external}` : c.run}${c.about ? `   # ${c.about}` : ''}`);
  console.log(`set-up   ${cfg.setup}`);
} else if (cmd === 'focus') {
  const { relevant, ignored, jobs, notes, picked, left, wide } = focus();
  if (!relevant.length) { console.log(`VERIFY focus: no code change to check${ignored.length ? ` (not looked at: ${ignored.slice(0, 6).join(', ')}${ignored.length > 6 ? ` and ${ignored.length - 6} more` : ''})` : ''}. Nothing ran, so this is no verdict.`); process.exit(0); }
  console.log(`focus: ${relevant.length} changed files, ${picked} test files${jobs.length ? '' : ', nothing to run'}`);
  if (left) console.log(`       ${left} more test files are reached only through ${wide.slice(0, 3).join(', ')}${wide.length > 3 ? ' and others' : ''}: not run here, "full" runs them`);
  if (argv.includes('--dry')) { for (const j of jobs) console.log(`${j.id}: ${(j.files || []).join(' ')}`); for (const n of notes) console.log(`NOTE ${n}`); } else
  process.exitCode = CODE[await verify('focus', jobs, notes)];
} else if (cmd === 'repeat') {
  const n = +argv.shift(), what = argv.shift() || '', suite = cfg.focus.suites.find(s => new RegExp(s.match).test(what) && existsSync(what));
  if (argv.length || !(n >= 2 && n <= 50) || !(suite || (checks[what] && !checks[what].external))) die('repeat N <check or test file>, N from 2 to 50');
  const one = suite ? { id: suite.check, check: { ...checks[suite.check], glob: undefined, lane: undefined, run: suite.run }, files: [what] } : { id: what, check: { ...checks[what], lane: undefined } };
  process.exitCode = CODE[await verify(`repeat ${n} ${what}`, [...(suite ? [] : first([what]).slice(0, -1).map(job)), ...Array(n).fill(one)])];
} else if (cmd === 'handoff') handoff();
else if (cmd === 'resume') resume(argv[0]);
else if (cmd === 'stale') stale();
else if (cmd === '--help' || cmd === '-h' || cmd === 'help') console.log(readFileSync(new URL(import.meta.url), 'utf8').split('\n').slice(1, 16).map(l => l.replace(/^\/\/ ?/, '')).join('\n'));
else process.exitCode = CODE[await verify([cmd, ...argv].join(' '), select([cmd, ...argv]))];
