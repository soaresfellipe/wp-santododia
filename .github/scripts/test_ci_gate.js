#!/usr/bin/env node
// Casos vermelho/verde da autenticacao dos checks obrigatorios do ci-gate.yml.
// Le o proprio script inline do workflow e o executa com um cliente GitHub falso.
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const ymlPath = path.join(__dirname, '..', 'workflows', 'ci-gate.yml');
const lines = fs.readFileSync(ymlPath, 'utf8').split('\n');
const start = lines.findIndex((l) => /^\s*script:\s*\|/.test(l));
assert(start >= 0, 'script inline do gate nao encontrado');
const indent = lines[start].match(/^\s*/)[0].length;
const body = [];
for (let i = start + 1; i < lines.length; i++) {
  const line = lines[i];
  if (line.trim() !== '' && line.match(/^\s*/)[0].length <= indent) break;
  body.push(line.slice(Math.min(line.length, indent + 2)));
}
const code = body.join('\n');
process.env.CI_GATE_LIBRARY_ONLY = '1';
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const factory = new AsyncFunction('github', 'context', 'core', code + '\nreturn { evaluateOnce };');

const ctx = { repo: { owner: 'o', repo: 'r' } };
function gh(runs, wfRuns) {
  return {
    rest: {
      checks: { listForRef: async () => ({ data: runs }) },
      actions: {
        getWorkflowRun: async ({ run_id }) => {
          if (!(run_id in wfRuns)) {
            const e = new Error('not found');
            e.status = 404;
            throw e;
          }
          return { data: wfRuns[run_id] };
        },
      },
    },
    paginate: async (fn, params) => (await fn(params)).data,
  };
}
function runJob(id, name, conclusion, runId, pathName) {
  return {
    id, name, status: 'completed', conclusion,
    app: { slug: 'github-actions' },
    details_url: `https://github.com/o/r/actions/runs/${runId}/job/${id}`,
    _path: pathName,
  };
}
const CFG = {
  checks: [{
    name: 'regra-trailer-droid', required: true,
    workflow: '.github/workflows/ci-regras.yml', event: 'pull_request_target',
  }],
};

(async () => {
  const { evaluateOnce } = await factory(gh([], {}), ctx, { info() {}, setFailed() {}, warning() {} });

  // Vermelho: job do proprio PR (ci.yml, evento pull_request) com o nome exigido
  // nao pode satisfazer o check obrigatorio.
  const spoof = runJob(10, 'regra-trailer-droid', 'success', 500, '.github/workflows/ci.yml');
  const r1 = await evaluateOnce({
    github: gh([spoof], { 500: { path: '.github/workflows/ci.yml', event: 'pull_request', repository: { full_name: 'o/r' } } }),
    context: ctx, owner: 'o', repo: 'r', sha: 'abc', cfg: CFG, wfCache: new Map(),
  });
  assert.strictEqual(r1.pending, true);
  assert.ok(r1.states.includes('regra-trailer-droid: AUSENTE'), r1.states.join(' | '));

  // Vermelho: check criado por API (sem /actions/runs/<id>/job/) tambem nao vale.
  const apiCheck = { id: 11, name: 'regra-trailer-droid', status: 'completed', conclusion: 'success',
    app: { slug: 'github-actions' }, details_url: 'https://github.com/o/r/runs/11' };
  const r2 = await evaluateOnce({
    github: gh([apiCheck], {}),
    context: ctx, owner: 'o', repo: 'r', sha: 'abc', cfg: CFG, wfCache: new Map(),
  });
  assert.strictEqual(r2.pending, true);

  // Verde: job do workflow confiavel (ci-regras.yml em pull_request_target).
  const real = runJob(12, 'regra-trailer-droid', 'success', 501, '.github/workflows/ci-regras.yml');
  const r3 = await evaluateOnce({
    github: gh([real], { 501: { path: '.github/workflows/ci-regras.yml', event: 'pull_request_target', repository: { full_name: 'o/r' } } }),
    context: ctx, owner: 'o', repo: 'r', sha: 'abc', cfg: CFG, wfCache: new Map(),
  });
  assert.strictEqual(r3.pending, false);
  assert.strictEqual(r3.failed, false);
  assert.ok(r3.states.includes('regra-trailer-droid: success'));

  // Vermelho: mesmo workflow, evento errado (push) nao vale para exigencia pull_request.
  const cfg2 = { checks: [{ name: 'test (7.4)', required: true, workflow: '.github/workflows/ci.yml', event: 'pull_request' }] };
  const pushRun = runJob(13, 'test (7.4)', 'success', 502, '.github/workflows/ci.yml');
  const r4 = await evaluateOnce({
    github: gh([pushRun], { 502: { path: '.github/workflows/ci.yml', event: 'push', repository: { full_name: 'o/r' } } }),
    context: ctx, owner: 'o', repo: 'r', sha: 'abc', cfg: cfg2, wfCache: new Map(),
  });
  assert.strictEqual(r4.pending, true);

  // Verde por app: Semgrep OSS e do github-advanced-security.
  const cfg3 = { checks: [{ name: 'Semgrep OSS', required: true, app: 'github-advanced-security' }] };
  const semgrep = { id: 14, name: 'Semgrep OSS', status: 'completed', conclusion: 'success',
    app: { slug: 'github-advanced-security' }, details_url: 'https://github.com/o/r/runs/14' };
  const r5 = await evaluateOnce({
    github: gh([semgrep], {}),
    context: ctx, owner: 'o', repo: 'r', sha: 'abc', cfg: cfg3, wfCache: new Map(),
  });
  assert.strictEqual(r5.pending, false);
  assert.ok(r5.states.includes('Semgrep OSS: success'));

  console.log('OK test_ci_gate');
})().catch((e) => { console.error(e); process.exit(1); });
