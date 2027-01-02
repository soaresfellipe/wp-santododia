#!/usr/bin/env node
// Casos vermelho/verde da procedencia dos checks obrigatorios do ci-gate.yml.
// Le o script inline do workflow e o executa com um cliente GitHub falso.
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const ymlPath = path.join(__dirname, '..', 'workflows', 'ci-gate.yml');
const yml = fs.readFileSync(ymlPath, 'utf8');
const lines = yml.split('\n');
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
const codeForLib = code.replace(/\n\s*await main\(\);\s*$/, '');
assert.notStrictEqual(codeForLib, code, 'await main() deve existir');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const factory = new AsyncFunction('github', 'context', 'core', codeForLib + '\nreturn { evaluateOnce };');

function gh({ checkRuns = [], workflowRuns = {}, jobs = {} } = {}) {
  return {
    rest: {
      checks: { listForRef: async () => ({ data: checkRuns }) },
      actions: {
        listWorkflowRuns: async ({ workflow_id, event }) => ({
          data: { workflow_runs: workflowRuns[`${workflow_id}|${event}`] || [] },
        }),
        listJobsForWorkflowRun: async ({ run_id }) => ({
          data: { jobs: jobs[run_id] || [] },
        }),
      },
    },
    paginate: async (fn, params) => (await fn(params)).data,
  };
}

const ctxBase = { sha: 'abc', prNumber: 40, headRef: 'feat', changedFiles: new Set() };

(async () => {
  const { evaluateOnce } = await factory(gh(), {}, {});

  // P1 #1 verde: resultado vem da corrida de pull_request_target ligada a este PR,
  // mesmo sem nenhum check run no SHA do head.
  const cfgRegra = { checks: [{ name: 'regra-trailer-droid', required: true,
    workflow: '.github/workflows/ci-regras.yml', event: 'pull_request_target' }] };
  const prtRun = { id: 700, path: '.github/workflows/ci-regras.yml', event: 'pull_request_target',
    status: 'completed', head_sha: 'abc', head_branch: 'feat', pull_requests: [] };
  const r1 = await evaluateOnce({
    github: gh({
      checkRuns: [],
      workflowRuns: { 'ci-regras.yml|pull_request_target': [prtRun] },
      jobs: { 700: [{ name: 'regra-trailer-droid', status: 'completed', conclusion: 'success' }] },
    }),
    owner: 'o', repo: 'r', sha: 'abc', cfg: cfgRegra, ctx: ctxBase,
  });
  assert.strictEqual(r1.pending, false);
  assert.ok(r1.states.includes('regra-trailer-droid: success'), r1.states.join(' | '));

  // P1 #1 vermelho: check run solto no SHA da base/head com o mesmo nome nao vale.
  const r2 = await evaluateOnce({
    github: gh({
      checkRuns: [{ id: 1, name: 'regra-trailer-droid', status: 'completed', conclusion: 'success',
        app: { slug: 'github-actions' } }],
    }),
    owner: 'o', repo: 'r', sha: 'abc', cfg: cfgRegra, ctx: ctxBase,
  });
  assert.strictEqual(r2.pending, true);
  assert.ok(r2.states.includes('regra-trailer-droid: AUSENTE'));

  // P1 #3 verde: ci.yml inalterado no PR e job real da corrida de pull_request.
  const cfgCi = { checks: [{ name: 'test (7.4)', required: true,
    workflow: '.github/workflows/ci.yml', event: 'pull_request' }] };
  const prRun = { id: 800, path: '.github/workflows/ci.yml', event: 'pull_request',
    status: 'completed', head_sha: 'abc', head_branch: 'feat', pull_requests: [{ number: 40 }] };
  const ghCi = gh({
    workflowRuns: { 'ci.yml|pull_request': [prRun] },
    jobs: { 800: [{ name: 'test (7.4)', status: 'completed', conclusion: 'success' }] },
  });
  const r3 = await evaluateOnce({ github: ghCi, owner: 'o', repo: 'r', sha: 'abc', cfg: cfgCi, ctx: ctxBase });
  assert.strictEqual(r3.pending, false);
  assert.ok(r3.states.includes('test (7.4): success'));

  // P1 #3 vermelho: PR alterou ci.yml; a corrida usa a versao do PR e nao vale.
  const ctxChanged = { ...ctxBase, changedFiles: new Set(['.github/workflows/ci.yml']) };
  const r4 = await evaluateOnce({ github: ghCi, owner: 'o', repo: 'r', sha: 'abc', cfg: cfgCi, ctx: ctxChanged });
  assert.strictEqual(r4.pending, true);
  assert.ok(r4.states.includes('test (7.4): AUSENTE'));

  // P1 #3 vermelho: corrida de outro head/branch com mesmo path e evento nao vale.
  const otherRun = { ...prRun, id: 801, head_sha: 'outro', head_branch: 'outra', pull_requests: [] };
  const r5 = await evaluateOnce({
    github: gh({
      workflowRuns: { 'ci.yml|pull_request': [otherRun] },
      jobs: { 801: [{ name: 'test (7.4)', status: 'completed', conclusion: 'success' }] },
    }),
    owner: 'o', repo: 'r', sha: 'abc', cfg: cfgCi, ctx: ctxBase,
  });
  assert.strictEqual(r5.pending, true);

  // Verde por app: Semgrep OSS continua vindo do app github-advanced-security.
  const cfgApp = { checks: [{ name: 'Semgrep OSS', required: true, app: 'github-advanced-security' }] };
  const r6 = await evaluateOnce({
    github: gh({ checkRuns: [{ id: 9, name: 'Semgrep OSS', status: 'completed', conclusion: 'success',
      app: { slug: 'github-advanced-security' } }] }),
    owner: 'o', repo: 'r', sha: 'abc', cfg: cfgApp, ctx: ctxBase,
  });
  assert.strictEqual(r6.pending, false);

  // P1 #2: enforcement nao executa codigo de teste do PR nem aceita env que pule a avaliacao.
  assert.ok(!yml.includes('test_ci_gate.js'), 'ci-gate.yml nao pode rodar teste do PR');
  assert.ok(!/actions\/checkout@/.test(yml), 'ci-gate.yml nao precisa baixar codigo do PR');
  assert.ok(!code.includes('CI_GATE_LIBRARY_ONLY'), 'sem env que pule main()');
  assert.ok(/\n\s*await main\(\);\s*$/.test(code), 'main() roda incondicionalmente');

  console.log('OK test_ci_gate');
})().catch((e) => { console.error(e); process.exit(1); });
