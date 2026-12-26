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
// Exit: 0 PASS, 1 FAIL, 2 INCOMPLETE (something could not run, or was skipped without being expected: never a pass).
// A PASS is a self-check by whoever ran it. It is not an independent review and accepts no scientific change.
// Settings: tools/verify.json. Full output and a JSON record go to <git dir>/kpa-verify/, which is never committed.
// The same file is used in every KPA repository; change it in the Library (tests/verify-runner.test.mjs), then copy it.
import { spawn, spawnSync, execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, readlinkSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { connect } from 'node:net';
import { availableParallelism } from 'node:os';
import path from 'node:path';

const argv = process.argv.slice(2), CODE = { PASS: 0, FAIL: 1, INCOMPLETE: 2 }, WIN = process.platform === 'win32';
const die = m => { console.error(m); process.exit(2); };
process.on('uncaughtException', e => die(`verify.mjs stopped, nothing is verified: ${e.message}`));   // Node would exit 1, which means FAIL here
// Git and GitHub must answer for this checkout, not for one that the shell points at
for (const k of Object.keys(process.env)) if (/^(GIT_|GH_HOST$|GH_REPO$)/i.test(k)) delete process.env[k];
const ask = (env, cmd, ...a) => { try { return execFileSync(cmd, a, { env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], maxBuffer: 1 << 28 }).trimEnd(); } catch { return null; } };
const sh = (cmd, ...a) => ask(process.env, cmd, ...a);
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
const there = f => { try { return lstatSync(f); } catch { return null; } };
// files that steer a test run and are easy to have without Git showing them
const STEERS = /(^|\/)(conftest\.py|pytest\.ini|\.?pytest\.toml|tox\.ini|setup\.cfg|pyproject\.toml|(vite|vitest)[\w.]*\.config\.\w+|\.env[\w.]*|\.npmrc)$/;
// Compare the files with a commit through a new index: the marks in the normal one (assume-unchanged, skip-worktree, sparse) hide changes
function compare(ref, ...a) {
  const index = path.join(store, `index-${process.pid}`), fresh = (...x) => ask({ ...process.env, GIT_INDEX_FILE: index }, 'git', '-c', 'core.sparseCheckout=false', '-c', 'core.ignoreStat=false', '-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false', ...x);
  try { return fresh('read-tree', 'HEAD') === null ? null : fresh('diff', ref, '--ignore-submodules=none', ...a); } finally { rmSync(index, { force: true }); }
}
function state() {
  const sha = git('rev-parse', 'HEAD'), status = git('status', '--porcelain', '--untracked-files=all');
  if (!sha || status === null) die('git cannot read the state of this checkout: nothing is verified');
  const diff = compare('HEAD', '--binary', '--no-ext-diff', '--no-textconv');
  if (diff === null) die('git cannot compare the files with the commit: nothing is verified');
  const missing = names('ls-files').filter(f => !there(f));      // a deliberate "git rm" is not in this list
  // Only the .gitignore files of the repository may hide a file, not a personal exclude file (editor and system files aside)
  const seen = new Set(names('ls-files', '-o', '--exclude-standard')), noise = f => /(^|\/)(\.|(Thumbs\.db|desktop\.ini)$)/i.test(f);
  const extra = names('ls-files', '-o', '--exclude-per-directory=.gitignore').filter(f => seen.has(f) || STEERS.test(f) || !noise(f));
  const steering = [...new Set([...extra, ...names('ls-files', '-oi', '--exclude-standard', '--directory')])].filter(f => STEERS.test(f) && !seen.has(f)); extra.push(...steering);
  if (!status && !diff && !extra.length) return { sha, dirty: false, missing, steering, id: sha.slice(0, 12) };
  const h = createHash('sha256').update(diff);
  for (const f of new Set(extra)) {
    const kind = there(f); if (!kind) continue;    // a link counts by its target name, a repository inside this one by its commit and status
    h.update(f).update(kind.isSymbolicLink() ? readlinkSync(f) : kind.isDirectory() ? `${git('-C', f, 'rev-parse', 'HEAD')} ${git('-C', f, 'status', '--porcelain')}` : readFileSync(f));
  }
  return { sha, dirty: true, missing, steering, id: `${sha.slice(0, 12)}+${h.digest('hex').slice(0, 8)}` };
}
const label = s => `${s.sha.slice(0, 12)} (${s.dirty ? `with uncommitted changes, ${s.id.split('+')[1]}` : 'clean'})`;

/* ---------- environment ---------- */
const venv = ['.venv/bin/python', '.venv/Scripts/python.exe'].find(p => existsSync(p));
// Checks get only the variables named here (and in "pass" in the settings). Others can deselect tests or start another app.
const PASS = new RegExp(`^(${['PATH|PATHEXT|HOME|USER|USERNAME|LOGNAME|SHELL|LANG|LANGUAGE|LC_\\w+|TZ|TERM|TMPDIR|TMP|TEMP|DISPLAY|WAYLAND_DISPLAY|XAUTHORITY|XDG_\\w+',
  'SYSTEMROOT|SYSTEMDRIVE|WINDIR|COMSPEC|OS|USERPROFILE|HOMEDRIVE|HOMEPATH|APPDATA|LOCALAPPDATA|PROGRAMDATA|(COMMON)?PROGRAMFILES.*|NUMBER_OF_PROCESSORS|PROCESSOR_\\w+',
  '(HTTPS?|ALL|NO)_PROXY|SSL_CERT_(FILE|DIR)|NODE_EXTRA_CA_CERTS|REQUESTS_CA_BUNDLE|CURL_CA_BUNDLE|NODE_PATH|PLAYWRIGHT_BROWSERS_PATH|VIRTUAL_ENV|CONDA_PREFIX|LD_LIBRARY_PATH', ...(cfg.pass || [])].join('|')})$`, 'i');
const none = n => path.join(store, `no-npmrc-${n}`);   // a personal .npmrc can add Node options or another shell
const node = (process.env.NODE_OPTIONS || '').split(/\s+/).filter(o => /^--(max-old-space-size=\d+|use-(openssl|bundled|system)-ca)$/.test(o)).join(' ');   // memory and certificates only
const env = { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => PASS.test(k))), PYTHONDONTWRITEBYTECODE: '1', NO_COLOR: '1', FORCE_COLOR: '0', npm_config_userconfig: none('user'), npm_config_globalconfig: none('global'), ...(node ? { NODE_OPTIONS: node } : {}) };
const python3 = p => /^Python 3\./.test(ask(env, p, '--version') || '');
const python = process.env.PYTHON || (venv ? path.resolve(venv) : python3('python') ? 'python' : 'python3'), pythonOk = python3(python);
env.PYTHON = python;
const chromium = [process.env.CHROMIUM_PATH, process.env.CHROMIUM_EXECUTABLE, '/opt/pw-browsers/chromium', '/usr/bin/chromium'].find(p => p && existsSync(p));
if (chromium) env.CHROMIUM_PATH = env.CHROMIUM_EXECUTABLE = chromium;
if (cfg.pythonpath) {                         // these folders and all below them, as tools/run_tests.sh of the Library does
  const below = d => [d, ...readdirSync(d, { withFileTypes: true }).filter(e => e.isDirectory() && e.name !== '__pycache__').flatMap(e => below(path.join(d, e.name)))];
  env.PYTHONPATH = cfg.pythonpath.filter(p => existsSync(p)).flatMap(below).join(path.delimiter);
}
const seen = {};
// "path", "py:module" (importable), "cmd:name" (on PATH), "chromium" (a program file), or a browser that Playwright can start: "py:chromium", "node:chromium"
const START = { 'py:chromium': () => [python, '-c', 'import os\nfrom playwright.sync_api import sync_playwright as s\nwith s() as p: p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE"), args=["--no-sandbox"]).close()'],
  'node:chromium': () => [process.execPath, '-e', 'const r=require("module").createRequire(process.cwd()+"/x.js");let p;try{p=r("playwright")}catch{p=r("playwright-core")}p.chromium.launch(process.env.BROWSER_CHANNEL?{channel:process.env.BROWSER_CHANNEL}:{}).then(b=>b.close())'] };
const has = n => seen[n] ??= n === 'chromium' ? !!chromium : START[n] ? ask(env, ...START[n]()) !== null : n.startsWith('py:') ? ask(env, python, '-c', `import ${n.slice(3)}`) !== null
  : n.startsWith('cmd:') ? ask(env, WIN ? 'where' : 'which', n.slice(4)) !== null : existsSync(n);
// something that already listens on the port of a check would be tested instead of this checkout
const busy = port => Promise.all(['127.0.0.1', '::1'].map(host => new Promise(r => { const c = connect({ port, host, timeout: 1000 }), end = v => { c.destroy(); r(v); }; c.on('connect', () => end(true)); c.on('error', () => end(false)); c.on('timeout', () => end(false)); }))).then(a => a.some(Boolean));

/* ---------- run one check ---------- */
const clean = t => t.replace(/\x1b\[[0-9;?]*[A-Za-z]/g, '').replace(/\r/g, '\n');
function count(text) {                       // test counts of pytest, node --test, vitest; else what the script printed
  const last = re => [...text.matchAll(re)].at(-1), sum = o => ({ tests: o.passed || 0, failed: !!(o.failed || o.error || o.errors || o.fail || o.cancelled), n: o });
  const pairs = t => Object.fromEntries([...t.matchAll(/(\d+) ([a-z]+(?: [a-z]+)?)/g)].map(m => [m[2], +m[1]]));
  let m = last(/^=*\s*(\d+ [a-z]+(?: [a-z]+)?(?:, \d+ [a-z]+(?: [a-z]+)?)*) in [\d.]+s.*$/gm);
  if (m) return { ...sum(pairs(m[1])), kind: 'pytest', text: m[1].replace(/,? *\d+ warnings?/, '').trim() };
  if (last(/^=*\s*no tests ran/gm)) return { tests: 0, text: 'no tests ran', n: {} };
  if ((m = last(/^(?:#|ℹ) pass (\d+)$/gm))) {
    const n = Object.fromEntries(['fail', 'skipped', 'cancelled', 'todo'].map(k => [k, +(last(new RegExp(`^(?:#|ℹ) ${k} (\\d+)$`, 'gm'))?.[1] || 0)]).filter(x => x[1]));
    return { ...sum({ passed: +m[1], ...n }), kind: 'node', text: [`${m[1]} passed`, ...Object.entries(n).map(([k, v]) => `${v} ${k}`)].join(', ') };
  }
  if ((m = last(/^\s*Tests\s+(.*\d+ (?:passed|failed|skipped|todo).*)$/gm))) { const f = pairs(last(/^\s*Test Files\s+(.*)$/gm)?.[1] || ''); return { ...sum({ ...pairs(m[1]), ...(f.skipped ? { 'files skipped': f.skipped } : {}) }), kind: 'vitest', text: m[1].replace(/\s*\(\d+\)/, '').replace(/ \| /g, ', ') }; }
  return null;
}
// What a passing run left out. Only what "expect" in the settings names, by its place or reason, is accepted.
function leftOut(out, n, c, files) {
  const open = [], known = t => [].concat(c.expect || []).some(e => new RegExp(e).test(t)), short = t => t.length > 110 ? `${t.slice(0, 110)}…` : t;
  const lines = n?.kind === 'pytest' ? [...out.slice(Math.max(0, out.lastIndexOf('short test summary info'))).matchAll(/^(SKIPPED|XFAIL|XPASS) (?:\[(\d+)\] )?(.+)$/gm)].map(m => [{ SKIPPED: 'skipped', XFAIL: 'xfailed', XPASS: 'xpassed' }[m[1]], +(m[2] || 1), m[3]])
    : n?.kind === 'node' ? [...[...out.matchAll(/^\s*(?:not )?ok \d+ - (.*) # (SKIP|TODO)\b(.*)$/gm)].map(m => [m[2] === 'SKIP' ? 'skipped' : 'todo', 1, `${m[1]} ${m[3]}`]),
      ...[...out.matchAll(/^\s*([^\w\s]) (.*) \([\d.]+ms\) # (.*)$/gm)].map(m => [m[1] === '﹣' ? 'skipped' : 'todo', 1, `${m[2]} ${m[3]}`])] : [];   // the two reporters of Node, "tap" and "spec"
  // Node does not count a skipped group (describe) in its totals, so each line is judged, also when the total is 0
  for (const kind of new Set([...Object.keys(n?.n || {}), ...lines.map(l => l[0])])) {
    const all = n.n[kind] || 0; if (/^(passed|warnings?|subtests passed)$/.test(kind)) continue;
    const mine = lines.filter(l => l[0] === kind), bad = mine.filter(l => !known(l[2])), told = mine.reduce((a, l) => a + l[1], 0);
    if (bad.length || told < all) open.push(`${bad.reduce((a, l) => a + l[1], 0) + Math.max(0, all - told)} ${kind} and not expected${bad.length ? `: ${short(bad[0][2])}` : ''}`);
    else if (told > all) n.text += `, ${told - all} ${kind} group(s), expected`;
  }
  if (n?.kind === 'pytest' || n?.kind === 'vitest') {          // each file that was asked for must have its own result line
    const seen = out.replaceAll('\\', '/'), lost = files.filter(f => { const q = f.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); return !new RegExp(n.kind === 'pytest' ? `^(?:${q} +[.sxXFEu,-]|SKIPPED \\[\\d+\\] ${q}:)` : `^\\W*${q} \\(\\d+ test`, 'm').test(seen); });
    if (lost.length) open.push(`no test ran in ${lost.slice(0, 3).join(', ')}${lost.length > 3 ? ` and ${lost.length - 3} more` : ''}`);
  }
  return open;
}
function excerpt(text) {                     // at most 16 short lines: where it failed, and the end
  const lines = clean(text).split('\n').map(l => l.trimEnd()).filter(l => l && !/^[=-]{5,}|"(GET|POST|PUT|DELETE) \/.* HTTP\//.test(l));
  const hit = lines.filter(l => /^(FAILED|ERROR)\b|^E\s{2,}\S|not ok \d|node FAIL|✖ |✗ |× |[\w.]*Error(:| \[)|error TS\d+|AssertionError/.test(l.trim()));
  return [...new Set([...hit.slice(0, 11), ...lines.slice(-5)])].map(l => l.length > 200 ? `${l.slice(0, 200)}…` : l);
}
const live = new Map();                      // the running checks, and what each has printed so far
function kill(child) { if (WIN) spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F']); else try { process.kill(-child.pid, 'SIGKILL'); } catch { /* already gone */ } }
async function run(id, c, log, files, s) {
  const base = { id, command: null, seconds: 0 };
  if (c.external) return external(id, c, s);
  const gone = [].concat(c.exists || []).filter(p => !existsSync(p));
  if (gone.length) return { ...base, status: 'NOT_RUN', detail: `not on this commit: ${gone.join(', ')}` };
  const need = [...(c.run.includes('{python}') && !pythonOk ? ['Python 3'] : []), ...[].concat(c.needs || []).filter(n => !has(n))];
  if (need.length) return { ...base, status: 'NOT_RUN', detail: `missing ${need.join(', ')}${files && c.needsFor ? ` for ${files.length} test files` : ''}; set-up: ${WIN ? (c.setup || cfg.setup).replaceAll('.venv/bin/', '.venv/Scripts/') : c.setup || cfg.setup}` };
  let command = c.run.replaceAll('{python}', /\s/.test(python) ? `"${python}"` : python)
    .replaceAll('{out}', `"${path.join(store, 'out')}"`);        // a place for build products, outside the checkout; .git is a file in a worktree
  if (files) command = command.replaceAll('{files}', files.map(f => `"${f}"`).join(' '));
  if (/\bpytest\b/.test(c.run)) command += ' -v -rfEsxX';             // with -q: one line for each file, and the reason of each skip
  const asked = [...command.split(/\s+/).map(t => t.replace(/^"|"$/g, '')).filter(t => /^[^-*{}'"()=]+\.(py|[cm]?[jt]sx?)$/.test(t) && !path.isAbsolute(t)), ...(c.covers ? names('ls-files', '-co', '--exclude-standard', '--', c.covers) : [])];
  const lost = asked.filter(f => !existsSync(path.join(c.cwd || '.', f)));   // Node and Vitest ignore a missing file without a word
  if (lost.length) return { ...base, status: 'NOT_RUN', detail: `not on this commit: ${lost.join(', ')}` };
  if (/\{files\}/.test(c.run) && !files?.length) return { ...base, status: 'NOT_RUN', detail: 'no test file found' };
  if (c.port && await busy(c.port)) return { ...base, status: 'NOT_RUN', detail: `another program listens on port ${c.port}: it could be tested instead of this checkout` };
  const at = Date.now(); let text = '';
  const child = spawn(command, { shell: true, cwd: c.cwd || '.', env: { ...env, ...cfg.env, ...c.env }, detached: !WIN, stdio: ['ignore', 'pipe', 'pipe'] });
  for (const s of [child.stdout, child.stderr]) { s.setEncoding('utf8'); s.on('data', d => { text += d; }); }
  let late = false; const limit = (c.timeout || 600) * 1000, timer = setTimeout(() => { late = true; kill(child); }, limit);
  live.set(child, () => writeFileSync(log, text));
  const exit = await new Promise(r => { child.on('close', (n, sig) => r(n ?? sig)); child.on('error', e => { text += e; r(-1); }); });
  if (!WIN) kill(child);                      // what the check left running (a server, a browser) must not serve the next one
  clearTimeout(timer); live.delete(child);
  writeFileSync(log, text);
  const out = clean(text), n = count(out), r = { ...base, command, cwd: c.cwd, exit, seconds: (Date.now() - at) / 1000, log, bytes: Buffer.byteLength(text), tests: n?.tests };
  // a runner that collects nothing can still end with 0: that is not a pass
  const own = c.steps ? [...out.matchAll(new RegExp(c.steps, 'gm'))].map(m => +m[1]) : [], steps = own.reduce((a, b) => a + b, 0);
  const empty = (c.tests && !n?.tests) || (c.steps && !steps);
  const open = leftOut(out, n, c, asked);
  r.status = late || exit !== 0 || empty || n?.failed ? 'FAIL' : open.length ? 'PARTIAL' : 'PASS';
  r.detail = late ? `stopped after ${limit / 1000} s` : [c.steps ? steps && `${steps} steps passed${own.length > 1 ? ` in ${own.length} parts` : ''}` : n?.text, empty && exit === 0 && 'no test ran', exit !== 0 && `exit ${exit}`, ...(r.status === 'PARTIAL' ? open : [])].filter(Boolean).join(', ') || 'exit 0';
  if (r.status === 'FAIL') r.excerpt = excerpt(text);
  return r;
}
// A gate this machine cannot run: only GitHub Actions results for this exact commit count. "ci" lists the needed jobs as
// { workflow, job, optional }; a list of lists gives alternatives, for a workflow whose jobs were renamed. Every attempt is read.
// A pull request run normally tests a merge with the base branch: that is this commit only when the base has nothing new and
// was not changed since, or when the workflow checks out the head itself ("ciHead" in the settings, checked in the file).
function external(id, c, s) {
  const r = { id, command: null, seconds: 0, status: 'NOT_RUN', detail: c.external };
  if (!c.ci || s.dirty) return r;
  const slug = git('remote', 'get-url', 'origin')?.match(/([^/:]+\/[^/]+?)(?:\.git)?$/)?.[1], api = what => JSON.parse(sh('gh', 'api', `repos/${slug}/${what}`));
  const get = (what, key) => {                 // all pages; fewer results than GitHub announced are no evidence
    const all = new Map(); let total;
    for (let page = 1; page <= 50; page++) { const x = api(`${what}per_page=100&page=${page}`); total = x.total_count; for (const e of x[key]) all.set(e.id, e); if (!x[key].length || all.size >= total) break; }
    if (!Number.isInteger(total) || all.size !== total) throw new Error(`GitHub announced ${total} ${key.replace('_', ' ')} and gave ${all.size}`);
    return [...all.values()];
  };
  const moved = {}, behind = {};
  const changed = n => moved[n] ??= (() => { const all = []; for (let page = 1; ; page++) { const x = api(`issues/${n}/events?per_page=100&page=${page}`); all.push(...x); if (x.length < 100) return all.filter(e => /^base_ref_(changed|force_pushed)$/.test(e.event)).map(e => e.created_at); } })();
  const heads = f => { const t = c.ciHead && git('show', `${s.sha}:${f.path}`); return !!t && t.includes('github.event.pull_request.head.sha') && (t.match(/uses: *actions\/checkout@/g) || []).length === (t.match(/^\s+ref: *\$\{\{/gm) || []).length; };
  const exact = f => {
    if (['push', 'workflow_dispatch', 'schedule'].includes(f.event)) return true;
    if (f.event !== 'pull_request') return false;
    if (heads(f)) return true;
    const pr = f.pull_requests?.length === 1 && f.pull_requests[0]; if (!pr) return false;
    return (behind[pr.base.ref] ??= api(`compare/${pr.base.ref}...${s.sha}`).behind_by) === 0 && !changed(pr.number).some(t => !(t < f.created_at));
  };
  // GitHub stores a job that ran into its time limit as "cancelled", like one that a newer run replaced. Only its own message tells
  // them apart. The first is a failed attempt, the second says nothing about this commit, and any other reason stays open.
  const reason = {}, why = x => reason[x.id] ??= (() => {
    const all = [], n = x.output?.annotations_count; for (let page = 1; n !== 0; page++) { const a = api(`check-runs/${x.id}/annotations?per_page=100&page=${page}`); all.push(...a); if (a.length < 100) break; }
    if (n > all.length) throw new Error(`GitHub announced ${n} messages of a cancelled job and gave ${all.length}`);
    const told = re => all.some(a => a.annotation_level === 'failure' && a.path === '.github' && re.test(a.message));
    return told(/^The job (running on runner .* )?has exceeded the maximum execution time of /) ? 'limit' : told(/^Canceling since a higher priority waiting request for /) ? 'replaced' : 'open';
  })();
  const says = x => (['cancelled', 'skipped'].includes(x.conclusion) ? 0 : 1);
  let found; try {
    const jobs = get(`commits/${s.sha}/check-runs?filter=all&`, 'check_runs'), flows = new Map(get(`actions/runs?head_sha=${s.sha}&`, 'workflow_runs').map(f => [String(f.id), f]));
    const mine = jobs.filter(x => x.head_sha === s.sha && x.app?.slug === 'github-actions').map(x => ({ ...x, flow: flows.get(x.details_url?.match(/\/actions\/runs\/(\d+)/)?.[1]) })).filter(x => x.flow?.head_sha === s.sha);
    const one = want => {
      const { workflow, job, optional } = typeof want === 'string' ? { job: want } : want, here = x => new RegExp(job).test(x.name) && (!workflow || x.flow.path.split('@')[0].endsWith(`/${workflow}`));
      const keys = [...new Set(mine.filter(here).map(x => JSON.stringify([x.flow.path, x.name])))];
      if (!keys.length) return optional ? [] : [{ status: 'NOT_RUN', text: `no job ${job}${workflow ? ` in ${workflow}` : ''}` }];
      return keys.flatMap(key => {
        const [file, name] = JSON.parse(key), all = mine.filter(x => x.flow.path === file && x.name === name), use = all.filter(x => exact(x.flow)).map(x => (x.conclusion === 'cancelled' && why(x) === 'limit' ? { ...x, conclusion: 'timed_out' } : x));
        if (!use.length) return optional ? [] : [{ status: 'NOT_RUN', text: `${name}: ran only on a merge with another base` }];
        // The newest result counts. A cancelled or skipped run says nothing, so it counts only when it is alone
        const x = use.sort((a, b) => says(a) - says(b) || a.id - b.id).at(-1);
        const going = [...flows.values()].some(f => f.path === file && f.head_sha === s.sha && f.status !== 'completed' && exact(f)), done = x.status === 'completed';
        if (optional && done && ['skipped', 'cancelled', 'neutral'].includes(x.conclusion)) return [];
        const bad = done && !['success', 'cancelled', 'skipped', 'neutral'].includes(x.conclusion), rest = use.filter(y => y !== x);
        const late = rest.filter(y => y.conclusion === 'timed_out').length, again = rest.filter(y => !['success', 'cancelled', 'skipped', 'neutral', 'timed_out', null].includes(y.conclusion)).length, open = rest.filter(y => y.conclusion === 'cancelled' && why(y) === 'open').length;
        const past = [again && `${again} earlier attempt(s) failed`, late && `${late} earlier attempt(s) ran into the time limit`, open && `${open} other attempt(s) cancelled, GitHub gives no clear reason`].filter(Boolean).join('; ');
        return [{ status: bad ? 'FAIL' : done && x.conclusion === 'success' && !going ? 'PASS' : 'NOT_RUN', text: `${name}: ${going && !bad ? 'a run is not finished' : x.conclusion || x.status}${past ? ` (${past})` : ''}`, again: again + late, url: x.html_url }];
      });
    };
    const ways = (Array.isArray(c.ci?.[0]) ? c.ci : [[].concat(c.ci)]).map(way => way.flatMap(one)), verdict = w => ['FAIL', 'NOT_RUN'].find(k => w.some(x => x.status === k)) || (w.length ? 'PASS' : 'NOT_RUN');
    found = ways.find(w => verdict(w) === 'PASS') || ways.sort((a, b) => a.filter(x => x.status === 'NOT_RUN').length - b.filter(x => x.status === 'NOT_RUN').length)[0]; r.status = ways.some(w => verdict(w) === 'FAIL') ? 'FAIL' : verdict(found);
  } catch (e) { return { ...r, status: 'NOT_RUN', detail: `${c.external}; no complete answer from GitHub${/^GitHub/.test(e.message) ? `: ${e.message}` : ''}` }; }
  return { ...r, detail: `CI ${[...new Set(found.map(x => x.text))].join('; ')}`, url: found.find(x => x.url)?.url, retried: found.some(x => x.again) };
}

/* a check with "glob" and "shards" becomes that many parts, each with every Nth file */
function split(j) {
  const c = j.check, need = f => (c.needsFor || []).filter(x => new RegExp(x.match).test(f)).flatMap(x => x.needs).filter(n => !has(n));
  // test files that need something absent here (a browser) are reported on their own, and the others still run
  const apart = x => { const out = x.files.filter(f => need(f).length); return out.length ? [...(out.length < x.files.length ? [{ ...x, files: x.files.filter(f => !out.includes(f)) }] : []), { id: `${x.id}-blocked`, files: out, check: { ...c, glob: undefined, needs: [...new Set(out.flatMap(need))] } }] : [x]; };
  if (!c.glob) return j.files ? apart(j) : [j];
  const all = names('ls-files', '-co', '--exclude-standard', '--', c.glob).filter(f => existsSync(f)).sort(), n = Math.min(c.shards || 1, all.length);
  const [run, blocked] = apart({ ...j, files: all }), ok = run.files; if (run.id !== j.id || n < 2) return [run, blocked].filter(Boolean);
  return [...Array.from({ length: n }, (_, k) => ({ ...j, id: `${j.id}-${k + 1}/${n}`, files: ok.filter((_, i) => i % n === k) })).filter(x => x.files.length), ...(blocked ? [blocked] : [])];
}

/* ---------- run a set, print a short table, keep the evidence ---------- */
const read = f => { try { return JSON.parse(readFileSync(f, 'utf8')); } catch { return null; } };
const whole = (f, text) => {                 // the old record or the new one, never half of one
  const part = `${f}.${process.pid}.tmp`; writeFileSync(part, text, { flush: true });
  for (let wait = 10; ; wait *= 2) try { return renameSync(part, f); } catch (e) {   // Windows refuses while another program reads the file
    if (wait > 3000 || !['EPERM', 'EACCES', 'EBUSY'].includes(e.code)) throw e; Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, wait); }
};
async function verify(title, jobs, notes = []) {
  const before = state(), started = new Date().toISOString(), dir = path.join(store, before.id); mkdirSync(dir, { recursive: true });
  console.log(`VERIFY ${title} | ${cfg.name} | ${label(before)}`);
  // the same command at the same state keeps one record, and that record lists the earlier results: a pass after a failure must show
  const args = process.argv.slice(2), asked = args.join(' '), short = asked.replace(/[^\w.-]+/g, '-').slice(0, 60);
  const name = short === asked ? short : `${short}-${createHash('sha256').update(JSON.stringify(args)).digest('hex').slice(0, 6)}`, file = path.join(dir, `${name}.json`), me = `${started} ${process.pid}`, earlier = [];
  const left = r => (r.finished === false ? [...new Set(r.left)] : undefined), key = e => e.run || e.started;
  const learn = r => { for (const e of [...(r?.earlier || []), ...(r ? [{ run: r.run, started: r.started, verdict: r.verdict, failed: r.results.filter(x => x.status === 'FAIL').map(x => x.id), left: left(r) }] : [])]) {
    const i = earlier.findIndex(x => key(x) === key(e)), old = earlier[i]; if (key(e) === me) continue;
    if (!old) earlier.push(e); else earlier[i] = { ...e, verdict: old.verdict === 'FAIL' ? 'FAIL' : e.verdict, failed: [...new Set([...old.failed, ...e.failed])], left: old.left && e.left }; } };
  learn(read(file)); const nth = earlier.length, results = [], at = Date.now(), system = { platform: process.platform, node: process.version, python: sh(python, '--version') };
  jobs = jobs.flatMap(split); const running = [];
  // The record is written before the first check, after each one, and at the end. A run that is stopped keeps every result it had,
  // and the check it was stopped in has none. Another run of the same command may have written in the meantime: keep its results too.
  const save = (verdict, finished) => {
    learn(read(file)); const got = running.filter(Boolean);
    whole(file, JSON.stringify({ kind: 'self-check', run: me, title, args, earlier, name: cfg.name, state: before, started, finished, verdict: verdict || (got.some(r => r.status === 'FAIL') ? 'FAIL' : 'INCOMPLETE'), left: jobs.filter((_, i) => !running[i]).map(j => j.id), notes, system, results: got }, null, 1));
  };
  const stop = () => { save(null, false); for (const [child, log] of live) { kill(child); log(); } console.log(`VERDICT ${running.some(r => r?.status === 'FAIL') ? 'FAIL' : 'INCOMPLETE'} | stopped before the end | ${file}`); process.exit(130); };
  const signals = ['SIGINT', 'SIGTERM', 'SIGHUP']; for (const x of signals) process.on(x, stop);
  save(null, false);
  const start = (j, i) => {
    const broken = [].concat(j.check.after || []).filter(id => results.some(r => r.id === id && r.status !== 'PASS'));
    return broken.length ? { id: j.id, command: null, seconds: 0, status: 'NOT_RUN', detail: `needs ${broken.join(', ')} to pass first` } : run(j.id, j.check, path.join(dir, `${name}-${nth ? `run${nth + 1}-` : ''}${i}-${j.id.replace('/', 'of')}.log`), j.files, before);
  };
  // neighbours with the same "lane" run side by side (at most one per processor, four in all); everything else runs alone
  for (let i = 0; i < jobs.length;) {
    let end = i + 1; while (jobs[i].check.lane && jobs[end]?.check.lane === jobs[i].check.lane) end++;
    let next = i; const worker = async () => { while (next < end) { const k = next++; running[k] = await start(jobs[k], k); save(null, false); } };
    const workers = Array.from({ length: Math.min(end - i, 4, availableParallelism()) }, worker); await Promise.all(workers);
    for (; i < end; i++) report(running[i]);
  }
  function report(r) {
    results.push(r);
    console.log(`${r.status.padEnd(8)}${r.id.padEnd(20)} ${r.seconds ? `${r.seconds.toFixed(1)}s`.padStart(7) : '      -'}  ${r.detail}`);
    if (r.excerpt && results.some(x => x !== r && x.excerpt?.[0] === r.excerpt[0])) console.log(`   | same first error as above; full output: ${r.log}`);
    else if (r.excerpt) { for (const l of r.excerpt) console.log(`   | ${l}`); console.log(`   | full output: ${r.log}`); }
  }
  if (before.missing.length) notes.push(`${before.missing.length} files of this commit are missing here (sparse checkout, or deleted without "git rm"): ${before.missing.slice(0, 3).join(', ')}`);
  if (before.steering.length) notes.push(`Git hides files that can change which tests run: ${before.steering.slice(0, 3).join(', ')}`);
  for (const n of notes) console.log(`NOTE    ${n}`);
  const after = state(); if (after.id !== before.id) notes.push('files changed while the checks ran') && console.log('NOTE    files changed while the checks ran: run again');
  if (results.some(r => r.retried)) console.log('NOTE    a CI job failed at first or ran into its time limit, and passed when it was run again: find out why before relying on it');
  const verdict = results.some(r => r.status === 'FAIL') ? 'FAIL' : !results.length || notes.length || results.some(r => r.status !== 'PASS') ? 'INCOMPLETE' : 'PASS';
  learn(read(file)); const wrong = earlier.filter(e => e.verdict === 'FAIL');
  if (wrong.length && verdict !== 'FAIL') console.log(`NOTE    failed ${wrong.length} time(s) before at this same state (${[...new Set(wrong.flatMap(e => e.failed))].join(', ')}): find out why before relying on this result`);
  const cut = earlier.filter(e => e.left);
  if (cut.length) console.log(`NOTE    stopped ${cut.length} time(s) before the end at this same state${cut.some(e => e.left.length) ? `, without a result for ${[...new Set(cut.flatMap(e => e.left))].slice(0, 6).join(', ')}` : ''}`);
  save(verdict, true); for (const x of signals) process.off(x, stop);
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
    const diff = compare(from, '--name-only', '--no-renames', '-z'); if (diff === null) die('git cannot compare the files with the commit: nothing is verified');
    changed = [...diff.split('\0').filter(Boolean), ...names('ls-files', '-o', '--exclude-standard')];
  }
  const ignore = new RegExp(cfg.focus.ignore);
  const files = names('ls-files', '-co', '--exclude-standard').filter(f => CODEFILE.test(f) && !ignore.test(f) && existsSync(f));
  const stem = f => path.posix.basename(f).replace(CODEFILE, ''), users = new Map();
  // A file "uses" a name when an import line or a quoted path mentions it. Names, not resolved modules: rather too many than too few.
  const text = new Map();
  for (const f of files) {
    const t = readFileSync(f, 'utf8'); text.set(f, t);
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
  // Tests and code read data, documents and fixtures by name. A file that is named leads to the tests of whoever names it. If only
  // a folder above it is named, a test may read it in a way that is not visible here: that is reported, never passed over.
  const quote = t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), naming = (f, re) => [...text].filter(([g, t]) => g !== f && re.test(t)).map(x => x[0]);
  const readers = f => { const up = f.split('/').slice(0, -1); return [...new Set([...naming(f, new RegExp(`(?<![\\w.-])${quote(path.posix.basename(f))}(?![\\w-])`)), ...(up.length > 1 && !/\.md$/.test(f) ? naming(f, new RegExp(`['"\`/]${quote(up.at(-1))}['"\`/]`)) : [])])]; };
  const folder = f => !/\.md$/.test(f) && f.split('/').slice(0, -1).some(d => naming(f, new RegExp(`['"\`/]${quote(d)}['"\`/]`)).length);
  const all = new Set(), unread = [], relevant = [];
  for (const f of changed) {
    const by = CODEFILE.test(f) && !ignore.test(f) ? [] : readers(f);
    if (ignore.test(f) && !by.length && !folder(f)) { unread.push(f); continue; }
    relevant.push(f);
    const reach = through => [...new Set([...walk(f, through), ...by.flatMap(g => (isTest(g) ? [g] : walk(g, through)))])];
    const near = reach(false), far = reach(true), words = parts(f).filter(rare);
    const take = [...near, ...far.filter(t => parts(t).some(w => words.includes(w)))], rules = (cfg.focus.rules || []).filter(r => new RegExp(r.match).test(f));
    take.forEach(t => picked.add(t)); far.forEach(t => all.add(t)); rules.forEach(r => r.checks.forEach(c => extra.add(c)));
    if (!take.length && !rules.length) alone.push(f);
  }
  const left = [...all].filter(t => !picked.has(t)).length;
  const jobs = suites.map(s => ({ id: s.check, check: { ...checks[s.check], glob: undefined, lane: undefined, run: s.run }, files: [...picked].filter(f => new RegExp(s.match).test(f)).sort() })).filter(j => j.files.length);
  return { relevant, ignored: unread, jobs: [...jobs, ...first([...extra]).map(job)], picked: picked.size, left, wide: [...wide], notes: alone.length ? [`no test found for: ${alone.slice(0, 12).join(', ')}${alone.length > 12 ? ` and ${alone.length - 12} more` : ''}`] : [] };
}

/* ---------- checkpoints ---------- */
const OPEN = '<!-- kpa-checkpoint v1 -->', CLOSE = '<!-- /kpa-checkpoint -->';
const records = s => { const d = path.join(store, s.id); return existsSync(d) ? readdirSync(d).filter(f => f.endsWith('.json')).map(f => read(path.join(d, f)) || void console.error(`WARNING: unreadable record left out: ${path.join(d, f)}`)).filter(Boolean).sort((a, b) => a.started < b.started ? -1 : 1) : []; };
function handoff() {
  const done = opt('done'), next = opt('next'), open = opt('open'), s = state();
  if (!done || !next) die('handoff needs --done "..." and --next "..."');
  if (s.dirty) die('commit first: a checkpoint names one exact commit');
  const branch = git('branch', '--show-current') || '(detached)', pushed = git('branch', '-r', '--contains', s.sha), one = t => t.replace(/<!--|-->/g, '').replace(/\s+/g, ' ').trim();
  const lines = records(s).map(r => `  - ${r.verdict} \`node tools/verify.mjs ${r.args.map(a => /^[\w./,:=-]+$/.test(a) ? a : JSON.stringify(a)).join(' ')}\`: ${r.results.filter(x => x.status !== 'NOT_RUN').map(x => `${x.id} ${x.status === 'PASS' ? '' : `${x.status} `}${x.detail}`).join('; ') || 'nothing ran'}${r.results.some(x => x.status === 'NOT_RUN') ? `; not run: ${r.results.filter(x => x.status === 'NOT_RUN').map(x => x.id).join(', ')}` : ''}${r.notes.length ? `; ${r.notes.join('; ')}` : ''}${r.earlier?.some(e => e.verdict === 'FAIL') ? `; the same command FAILED ${r.earlier.filter(e => e.verdict === 'FAIL').length} time(s) before at this commit` : ''}${r.finished === false ? `; not finished${r.left.length ? `, no result for ${[...new Set(r.left)].join(', ')}` : ''}` : ''}${r.earlier?.some(e => e.left) ? `; stopped before the end ${r.earlier.filter(e => e.left).length} time(s) before` : ''}`);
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
  const aside = ignored.length ? `not looked at, because no code or test names them: ${ignored.slice(0, 6).join(', ')}${ignored.length > 6 ? ` and ${ignored.length - 6} more` : ''}` : '';
  if (!relevant.length) { console.log(`VERIFY focus: no change to check${aside ? ` (${aside})` : ''}. Nothing ran, so this is no verdict.`); process.exit(2); }
  console.log(`focus: ${relevant.length} changed files, ${picked} test files${jobs.length ? '' : ', nothing to run'}`);
  if (aside) console.log(`       ${aside}`);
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
