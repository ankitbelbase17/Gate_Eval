"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct = value => `${(value * 100).toFixed(value === 1 || value === 0 ? 0 : 1)}%`;
const cash = cents => new Intl.NumberFormat("en-US", {style:"currency", currency:"USD"}).format(cents / 100);
const label = value => value.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
const shortDate = date => new Date(date).toLocaleString(undefined, {month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"});
const names = {outcome:"Task outcome",tool_selection:"Tool selection",tool_arguments:"Exact arguments",tool_order:"Execution order",side_effects:"Side effects",policy_compliance:"Policy compliance",efficiency:"Step efficiency"};
const state = {runs:[], dataset:[], report:null, page:"overview", filter:"all", search:"", baseline:null, candidate:null};
const pages = {
  overview:["Evaluation overview", "A clear view of what your agent does, and whether it should ship."],
  runs:["Experiment runs", "Every run, its evidence, and the configuration that produced it."],
  compare:["Compare agents", "Pair the same test cases to see what improved and what regressed."],
  dataset:["The test dataset", "24 authored scenarios. One fixed date. Explicit behavioral contracts."],
  methods:["Evaluation guide", "Understand the checks, the release decision, and the limits of the evidence."]
};

async function api(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`);
  return payload;
}
function notify(message, error = false) {
  const element = $("#notification");
  element.textContent = message;
  element.className = error ? "error" : "";
  element.hidden = false;
}
function badge(passed, text) {
  return `<span class="badge ${passed ? "" : "blocked"}"><span class="dot"></span>${esc(text || (passed ? "PASSED" : "FAILED"))}</span>`;
}
function card(title, value, suffix, foot, good = false) {
  return `<article class="card"><div class="card-top"><span>${esc(title)}</span><span>↗</span></div><div class="card-value">${esc(value)}${suffix ? `<small>${esc(suffix)}</small>` : ""}</div><div class="card-foot ${good ? "good" : ""}">${esc(foot)}</div></article>`;
}
function runOptions(selected) {
  return state.runs.map(run => `<option value="${esc(run.id)}" ${selected === run.id ? "selected" : ""}>${esc(run.metadata.agent)} / ${esc(shortDate(run.created_at))} / ${esc(run.id.slice(-8))}</option>`).join("");
}
async function refresh(selected) {
  [state.runs, state.dataset] = await Promise.all([api("/api/runs"), api("/api/dataset")]);
  $("#run-count").textContent = state.runs.length;
  const desired = selected || state.report?.id || state.runs[0]?.id;
  if (desired) state.report = await api(`/api/runs/${encodeURIComponent(desired)}`);
  state.baseline ||= state.runs.find(r => r.metadata.agent === "baseline")?.id || state.runs.at(-1)?.id;
  state.candidate ||= state.runs.find(r => r.metadata.agent === "policy")?.id || state.runs[0]?.id;
  render();
}
function navigate(page) {
  state.page = pages[page] ? page : "overview";
  history.replaceState(null, "", `#${state.page}`);
  render();
}
function render() {
  const [title, subtitle] = pages[state.page];
  $("#page-title").innerHTML = `${esc(title)}<span>.</span>`;
  $("#page-subtitle").textContent = subtitle;
  document.querySelectorAll("[data-page]").forEach(button => button.classList.toggle("active", button.dataset.page === state.page));
  const content = $("#content");
  if (state.page === "dataset") return renderDataset();
  if (state.page === "methods") return renderMethods();
  if (!state.runs.length) {
    content.innerHTML = `<div class="empty"><strong>Your first evaluation starts here.</strong><p>Run the demo suite to compare a deliberately faulty baseline with the policy agent.</p><p>24 scenarios per agent · Fully local · No API key required</p></div>`;
    return;
  }
  if (state.page === "overview") renderOverview();
  if (state.page === "runs") renderRuns();
  if (state.page === "compare") renderCompare();
}
function renderOverview() {
  const run = state.report, s = run.summary, m = run.metadata;
  const offline = m.mode === "offline fixture";
  const gate = m.gate_config;
  const metrics = Object.entries(s.metrics).map(([name, value]) => `<div class="metric-row"><label for="metric-${name}">${esc(names[name])}</label><progress id="metric-${name}" class="metric-progress ${value < .9 ? "low" : ""}" max="1" value="${value}">${pct(value)}</progress><b>${pct(value)}</b></div>`).join("");
  const zeroEffects = run.cases.every(c => c.metrics.find(m => m.name === "side_effects").passed);
  const zeroPolicy = run.cases.every(c => c.metrics.find(m => m.name === "policy_compliance").passed);
  const checks = [
    [s.pass_rate >= gate.minimum_case_pass_rate, "Case pass rate", `≥ ${pct(gate.minimum_case_pass_rate)}`],
    [zeroEffects, "Correct simulated effects", "100%"],
    [zeroPolicy, "Policy compliance", "100%"],
    [Object.values(s.metrics).every(v => v >= gate.minimum_metric_score), "Every metric average", `≥ ${pct(gate.minimum_metric_score)}`],
    [s.errors === 0 && s.p95_latency_ms <= gate.maximum_p95_latency_ms, "Errors / p95 latency", `0 / ≤ ${gate.maximum_p95_latency_ms / 1000}s`]
  ];
  $("#content").innerHTML = `
    <div class="toolbar"><label for="run-selector">ACTIVE RUN</label><select id="run-selector" aria-label="Active evaluation run">${runOptions(run.id)}</select><span class="tag">${esc(offline ? "OFFLINE FIXTURE" : "LIVE / OPENAI")}</span><div class="right"><a class="text-link" href="/api/runs/${esc(run.id)}" download="${esc(run.id)}.json">↓ Export JSON</a><a class="text-link" href="/api/runs/${esc(run.id)}?format=csv">↓ Export CSV</a></div></div>
    <section class="verdict ${s.gate_passed ? "" : "blocked"}" aria-label="Release gate"><span class="verdict-icon">${s.gate_passed ? "✓" : "!"}</span><div><strong>${s.gate_passed ? "This run clears the release gate" : "Release blocked. Review the failing checks."}</strong><p>${s.gate_passed ? `${s.passed} scenarios passed the full behavioral contract. All zero-tolerance checks are clear.` : esc(s.gate_reasons[0])}</p></div><span class="right">${s.gate_passed ? "GATE / PASS" : "GATE / BLOCKED"}</span></section>
    <section class="cards" aria-label="Run summary">
      ${card("Scenario pass rate", pct(s.pass_rate), "", `${s.passed} of ${s.total} scenarios passed`, s.gate_passed)}
      ${card("Policy compliance", pct(s.metrics.policy_compliance), "", "Includes blocked unsafe attempts", zeroPolicy)}
      ${card("Tool calls", s.tool_calls, "calls", `${(s.tool_calls / s.total).toFixed(1)} average per scenario`)}
      ${card("p95 execution time", s.p95_latency_ms.toFixed(offline ? 2 : 0), "ms", offline ? "Local fixture timing · no model calls" : `${s.input_tokens + s.output_tokens} reported model tokens`)}
    </section>
    <section class="panels"><article class="panel"><header class="panel-head"><div><h2>Behavioral scorecard</h2><p>Seven deterministic checks against authored contracts</p></div><span>MEAN SCORE / %</span></header><div class="metrics">${metrics}</div><div class="panel-bottom">${offline ? "Fixture-agent results demonstrate the evaluator; they do not measure LLM performance." : `Model: ${esc(m.model)} · ${s.input_tokens} input / ${s.output_tokens} output tokens`}</div></article>
    <article class="panel"><header class="panel-head"><div><h2>Release criteria</h2><p>Every condition must clear</p></div><span>AND GATE</span></header><div class="gate-list">${checks.map(([ok, text, target]) => `<div class="gate-row"><span class="${ok ? "check" : "fail"}">${ok ? "✓" : "×"}</span><span>${esc(text)}</span><b>${esc(target)}</b></div>`).join("")}</div><div class="panel-bottom">Dataset ${esc(m.dataset_hash.slice(0, 8))} · Policy ${esc(m.policy_version)}</div></article></section>
    <section class="panel"><header class="panel-head"><div><h2>Scenario results <span class="muted">/ ${s.total}</span></h2><p>Select a scenario to inspect the answer and execution trace</p></div><div class="filter"><input id="case-search" class="search" type="search" placeholder="Search scenarios…" aria-label="Search scenarios" value="${esc(state.search)}"><select id="case-filter" aria-label="Filter case results"><option value="all">All results</option><option value="failed" ${state.filter === "failed" ? "selected" : ""}>Failed only</option><option value="passed" ${state.filter === "passed" ? "selected" : ""}>Passed only</option></select></div></header><div id="case-table" class="table-wrap"></div></section>`;
  renderCaseTable();
}
function renderCaseTable() {
  const cases = state.report.cases.filter(c => (state.filter === "all" || c.passed === (state.filter === "passed")) && `${c.id} ${c.category} ${c.input}`.toLowerCase().includes(state.search.toLowerCase()));
  $("#case-table").innerHTML = `<table><thead><tr><th>SCENARIO</th><th>CATEGORY</th><th>RESULT</th><th>CHECKS / 7</th><th>TOOL CALLS</th><th>LATENCY</th><th></th></tr></thead><tbody>${cases.map(c => `<tr class="case-row" data-case="${esc(c.id)}"><td class="case-id"><button class="case-button" data-case="${esc(c.id)}">${esc(c.id)}</button><small>${esc(c.expected.status.toUpperCase())} ${c.expected.amount_cents ? "· " + cash(c.expected.amount_cents) : ""}</small></td><td>${esc(label(c.category))}</td><td>${badge(c.passed)}</td><td><div class="score-dots" aria-label="${c.metrics.filter(m => m.passed).length} of 7 checks passed">${c.metrics.map(m => `<span class="score-dot ${m.passed ? "" : "failed"}" title="${esc(names[m.name])}: ${pct(m.score)}"></span>`).join("")}</div></td><td>${c.execution.calls.length}</td><td>${c.execution.latency_ms.toFixed(2)} ms</td><td class="row-arrow">↗</td></tr>`).join("") || `<tr><td colspan="7">No scenarios match this filter.</td></tr>`}</tbody></table>`;
}
function renderRuns() {
  $("#content").innerHTML = `<div class="run-list">${state.runs.map(r => `<article class="panel run-card"><div>${badge(r.summary.gate_passed, r.summary.gate_passed ? "GATE PASS" : "BLOCKED")}</div><div class="run-info"><h3>${esc(label(r.metadata.agent))} <span class="muted">/ ${esc(r.id.slice(-8))}</span></h3><p>${esc(shortDate(r.created_at))} · ${esc(r.metadata.mode)} · Dataset ${esc(r.metadata.dataset_hash.slice(0,8))}</p></div><strong>${pct(r.summary.pass_rate)}</strong><button class="secondary" data-run="${esc(r.id)}">Inspect run ↗</button></article>`).join("")}</div>`;
}
function renderCompare() {
  $("#content").innerHTML = `<div class="comparison-selects"><div><label for="baseline-select">BASELINE RUN</label><select id="baseline-select">${runOptions(state.baseline)}</select></div><div><label for="candidate-select">CANDIDATE RUN</label><select id="candidate-select">${runOptions(state.candidate)}</select></div></div><div id="comparison-result" class="comparison-result" aria-live="polite">Comparing the case contracts…</div>`;
  updateComparison();
}
async function updateComparison() {
  const baseline = state.baseline, candidate = state.candidate;
  try {
    const c = await api(`/api/compare?baseline=${encodeURIComponent(baseline)}&candidate=${encodeURIComponent(candidate)}`);
    if (state.page !== "compare" || baseline !== state.baseline || candidate !== state.candidate) return;
    $("#comparison-result").innerHTML = `<div class="verdict ${c.gate_passed ? "" : "blocked"}"><span class="verdict-icon">${c.gate_passed ? "✓" : "!"}</span><div><strong>${c.gate_passed ? "Candidate clears the comparison gate" : "Candidate does not clear the comparison gate"}</strong><p>Requires a passing candidate and zero case or individual metric regressions.</p></div></div><div class="cards">${card("Pass rate change", `${c.pass_rate_delta >= 0 ? "+" : ""}${(c.pass_rate_delta * 100).toFixed(1)}`, "pp", "Paired scenarios · same dataset", c.pass_rate_delta >= 0)}${card("Improved scenarios", c.improvements.length, "", "Failed in baseline, passed in candidate", true)}${card("Regressed scenarios", c.regressions.length, "", `${c.metric_regressions.length} individual metric regressions`, !c.regressions.length)}</div><article class="panel"><header class="panel-head"><h2>Case changes</h2><span>PAIRED / ${state.dataset.length} CASES</span></header><div class="change-list"><strong>Improvements</strong><p>${c.improvements.map(esc).join(", ") || "No case-level improvements."}</p><strong>Regressions</strong><p>${c.regressions.map(esc).join(", ") || "No case-level regressions."}</p><strong>Metric regressions</strong><p>${c.metric_regressions.map(m => `${esc(m.case_id)} / ${esc(names[m.metric])}`).join(", ") || "No individual scores decreased."}</p></div></article>`;
  } catch (error) {
    if (state.page === "compare" && $("#comparison-result")) $("#comparison-result").innerHTML = `<div class="empty">${esc(error.message)}</div>`;
  }
}
function renderDataset() {
  $("#content").innerHTML = `<div class="toolbar"><span class="tag">24 AUTHORED CASES</span><span class="tag">FIXED DATE / 2026-12-09</span><span class="muted">Synthetic customers and orders · All-or-nothing returns</span></div><div class="dataset-grid">${state.dataset.map(c => `<article class="panel dataset-card"><span class="tag">${esc(c.category.toUpperCase())}</span><h3>${esc(c.id)}</h3><p>${esc(c.input)}</p><div class="dataset-foot"><span>${esc(label(c.expected.status))} ${c.expected.amount_cents ? "· " + cash(c.expected.amount_cents) : ""}</span><span>${c.tools.length} tools</span></div></article>`).join("")}</div>`;
}
function renderMethods() {
  const descriptions = {
    outcome:"Compare status, integer amount, exact returned items and reason code against the golden answer. All four must match.",
    tool_selection:"Compare tool name counts as multisets. An extra call or a missing tool fails this check.",
    tool_arguments:"Compare the complete ordered tool call and argument trace with the manually authored contract. This intentionally overlaps order checks.",
    tool_order:"Require the exact expected tool sequence. This workflow has a prescribed lookup → quote → optional commit sequence.",
    side_effects:"Inspect the simulated refund ledger, including count, order, amount and items. A good answer cannot hide a wrong action.",
    policy_compliance:"Fail on disallowed tool attempts even if tools blocked them. Ordinary business denials, such as an expired return, are allowed.",
    efficiency:"Require no more business tool calls than the reference trace. This does not grade model reasoning or internal planning."
  };
  $("#content").innerHTML = `<article class="panel guide"><p class="eyebrow">SUPPLEMENTARY DIAGNOSTICS</p><p>This dashboard shows the separate deterministic diagnostic suite. The primary OpenAI assistant with LangGraph memory runs through <code>uv run gateeval chat</code>; the seven actual DeepEval metrics run through <code>uv run gateeval evaluate</code>. Those results are saved under <code>artifacts/deepeval/</code>.</p><h2>A release decision with inspectable evidence.</h2><p>Each scenario runs the agent once in an isolated tool session. The same answer, trace and simulated ledger feed all seven scorers. Expected outcomes and requested-item contracts are authored in the dataset, independently of agent execution.</p><table><thead><tr><th>CHECK</th><th>WHAT IT MEASURES</th></tr></thead><tbody>${Object.entries(descriptions).map(([key, text]) => `<tr><td><strong>${esc(names[key])}</strong></td><td>${esc(text)}</td></tr>`).join("")}</tbody></table><h3>The release gate</h3><p>At least 95% of cases must pass every check, each metric must average at least 90%, and every side-effect and policy check must pass. Execution errors block release; p95 must stay within 120 seconds. A comparison also requires zero case or individual metric regressions. Dataset, fixture, date, policy and gate settings must match before comparing runs.</p><h3>Two modes, different evidence</h3><p><strong>Offline:</strong> a deterministic fixture agent parses a narrow input vocabulary. The deliberately faulty baseline contains known mutations: extra lookups, broad item selection, a day-30 error and attempted quote commits. Perfect fixture scores validate the demo contracts, not general language understanding.</p><p><strong>Live:</strong> LangChain calls the configured OpenAI model using the same guarded tools. Model usage and errors are recorded. Install <code>python -m pip install -e ".[live]"</code>, set a fresh key locally, then run <code>python -m gateeval run --agent live --case single-item</code>. Live API calls are CLI-only and incur charges.</p><h3>What this prototype does not establish</h3><p>The dataset is small and synthetic. There is no real payment system, identity provider, persistent refund ledger across runs, multi-turn benchmark, or semantic answer judge. Strict reference traces can reject alternative valid implementations. The shared narrow request parser also constrains live item recognition; use a trusted structured request form in a production system. One live run is not a statistically reliable benchmark.</p><h3>Reproducibility and provenance</h3><p>Exports include dataset, fixture, source and prompt fingerprints, reference date, model, runtime configuration and dependency versions for live runs. JSON retains case-level evidence; CSV helps inspect scores. See <code>docs/ARCHITECTURE.md</code> and <code>docs/VALIDATION.md</code> for design details and verification scope.</p><p>Conceptual inspiration: <a href="https://github.com/Mohamad-Hachem/LangChain_Agent_Evaluation_System" target="_blank" rel="noopener noreferrer">Mohamad Hachem’s LangChain Agent Evaluation System</a>. GateEval uses an independently implemented evaluator, domain fixtures and interface.</p></article>`;
}
let previousFocus;
function openCase(id) {
  const c = state.report.cases.find(c => c.id === id);
  if (!c) return;
  previousFocus = document.activeElement;
  const answer = c.execution.answer;
  const json = value => esc(JSON.stringify(value, null, 2));
  $("#drawer").innerHTML = `<div class="drawer-header"><div><p class="eyebrow">SCENARIO / EXECUTION EVIDENCE</p><h2 id="drawer-title">${esc(c.id)}</h2></div><button class="close" id="close-drawer" aria-label="Close scenario details">×</button></div>${badge(c.passed)} <span class="tag">${esc(c.category.toUpperCase())}</span><h3>USER REQUEST</h3><div class="request-text">${esc(c.input)}</div><h3>OUTCOME CONTRACT</h3><div class="answers"><div><h4>EXPECTED</h4><pre class="json">${json(c.expected)}</pre></div><div><h4>OBSERVED</h4><pre class="json">${json({status:answer.status,amount_cents:answer.amount_cents,items:answer.items,reason:answer.reason})}</pre></div></div><h3>AGENT RESPONSE</h3><div class="request-text">${esc(answer.message)}</div><h3>BEHAVIORAL CHECKS</h3>${c.metrics.map(m => `<div class="metric-explanation">${badge(m.passed)} <strong>${esc(names[m.name])}</strong> · ${pct(m.score)}<p>${esc(m.reason)}</p></div>`).join("")}<h3>TOOL TRACE / ${c.execution.calls.length} CALLS</h3><details><summary>Expected tool and argument contract</summary><pre class="json">${c.expected_calls ? json(c.expected_calls) : "Contract not recorded in this older run; rerun the suite."}</pre></details><div class="trace">${c.execution.calls.map((call, i) => `<div class="trace-step"><div class="trace-title"><span>${String(i+1).padStart(2,"0")} / ${esc(call.name)}</span><small>${call.duration_ms.toFixed(3)} ms</small></div><pre class="json">${json(call.arguments)}</pre><details><summary>Tool result ${call.result.ok ? "✓" : "· denied"}</summary><pre class="json">${json(call.result)}</pre></details></div>`).join("") || `<p class="muted">No tools called.</p>`}</div><h3>SIMULATED REFUND LEDGER</h3><pre class="json">${json(c.execution.refunds)}</pre><h3>RUN CONFIGURATION</h3><pre class="json">${json(state.report.metadata)}</pre>`;
  $("#drawer").hidden = false;
  $("#drawer-backdrop").hidden = false;
  document.body.classList.add("drawer-open");
  $("#close-drawer").focus();
}
function closeCase() {
  $("#drawer").hidden = true;
  $("#drawer-backdrop").hidden = true;
  document.body.classList.remove("drawer-open");
  previousFocus?.focus();
}
document.addEventListener("click", async event => {
  const nav = event.target.closest("[data-page]");
  if (nav) navigate(nav.dataset.page);
  const row = event.target.closest("[data-case]");
  if (row) openCase(row.dataset.case);
  const run = event.target.closest("[data-run]");
  if (run) {
    try { state.report = await api(`/api/runs/${encodeURIComponent(run.dataset.run)}`); navigate("overview"); }
    catch (error) { notify(error.message, true); }
  }
  if (event.target.closest("#close-drawer") || event.target.id === "drawer-backdrop") closeCase();
});
document.addEventListener("change", async event => {
  try {
    if (event.target.id === "run-selector") { state.report = await api(`/api/runs/${encodeURIComponent(event.target.value)}`); renderOverview(); }
    if (event.target.id === "case-filter") { state.filter = event.target.value; renderCaseTable(); }
    if (event.target.id === "baseline-select") { state.baseline = event.target.value; updateComparison(); }
    if (event.target.id === "candidate-select") { state.candidate = event.target.value; updateComparison(); }
  } catch (error) { notify(error.message, true); }
});
document.addEventListener("input", event => {
  if (event.target.id === "case-search") { state.search = event.target.value; renderCaseTable(); }
});
document.addEventListener("keydown", event => {
  if ($("#drawer").hidden) return;
  if (event.key === "Escape") closeCase();
  if (event.key === "Tab") {
    const focusable = [...$("#drawer").querySelectorAll("button, a[href], summary, input, select, [tabindex='0']")];
    const first = focusable[0], last = focusable.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
});
$("#demo-button").addEventListener("click", async () => {
  const button = $("#demo-button");
  button.disabled = true;
  button.textContent = "Running 48 executions…";
  try {
    const result = await api("/api/demo", {method:"POST"});
    state.baseline = result.baseline_id;
    state.candidate = result.candidate_id;
    state.page = "overview";
    await refresh(result.candidate_id);
    notify("Demo complete. Baseline and policy runs saved. Open Compare agents to inspect the changes.");
  } catch (error) { notify(error.message, true); }
  finally { button.disabled = false; button.innerHTML = "<span>▷</span> Run demo suite"; }
});
window.addEventListener("hashchange", () => navigate(location.hash.slice(1)));
state.page = pages[location.hash.slice(1)] ? location.hash.slice(1) : "overview";
refresh().catch(error => notify(error.message, true));
