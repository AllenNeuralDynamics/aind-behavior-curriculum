// Side panel for the curriculum explorer. Expects `cvInit` (diagram.js) to be loaded.
(function () {
  const data = JSON.parse(document.getElementById('cv-data').textContent);
  const nodes = data.curriculum.graph.nodes;
  const stages = Object.fromEntries(data.view.stages.map((s) => [s.id, s]));
  const transitions = data.view.transitions;
  const panel = document.getElementById('panel');
  let selection = null;
  let tab = 'changes';
  let filter = '';
  let api = null;

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const shortName = (ref) => String(ref).split('.').pop();
  const show = (v) => (v === undefined ? '—' : JSON.stringify(v));

  // Same rules as `flatten` in view.py, so counts match the diagram.
  function flatten(value, prefix = '', out = {}) {
    if (value !== null && typeof value === 'object') {
      for (const [k, v] of Object.entries(value)) {
        flatten(v, Array.isArray(value) ? `${prefix}[${k}]` : prefix ? `${prefix}.${k}` : k, out);
      }
    } else {
      out[prefix] = value;
    }
    return out;
  }

  function tree(value, key, depth) {
    if (value !== null && typeof value === 'object') {
      const n = Object.keys(value).length;
      const brackets = Array.isArray(value) ? `[${n}]` : `{${n}}`;
      const children = Object.entries(value).map(([k, v]) => tree(v, k, depth + 1)).join('');
      return `<details ${depth < 1 ? 'open' : ''}><summary><span class="k">${esc(key)}</span> <span class="b">${brackets}</span></summary><div class="kids">${children}</div></details>`;
    }
    return `<div class="leaf"><span class="k">${esc(key)}</span>: <span class="v ${typeof value}">${esc(JSON.stringify(value))}</span></div>`;
  }

  const button = (attrs, label) => `<button ${attrs}>${label}</button>`;
  const badge = (t) => `<span class="pb p${t.priority === 0 ? 1 : 2}">${t.priority + 1}</span>`;

  function renderTransition(t) {
    const from = nodes[t.source].name, to = nodes[t.target].name;
    panel.innerHTML = `
      <div><div class="eyebrow">Transition · priority ${t.priority + 1} of ${t.siblings}${t.kind === 'back' ? ' · goes back' : ''}</div>
      <h2>${esc(from)} → ${esc(to)}</h2></div>
      <dl><dt>rule</dt><dd><code>${esc(t.rule)}</code></dd>
      <dt>checked</dt><dd>${t.siblings > 1 ? `after ${t.priority} higher-priority transition(s) out of ${esc(from)}` : `the only transition out of ${esc(from)}`}</dd></dl>
      <div class="row">${button(`data-go="${t.source}"`, `◀ ${esc(from)}`)}${button(`data-go="${t.target}"`, `${esc(to)} ▶`)}</div>
      <div class="row foot">${button('data-act="open-transition"', 'Open JSON in new tab ↗')}</div>`;
  }

  function changesBody(stage, own) {
    if (stage.parent === null) return '<div class="empty">Start stage: nothing to compare against. See <b>Parameters</b>.</div>';
    const parentName = esc(stages[stage.parent].name);
    const before = flatten(nodes[stage.parent].task.task_parameters);
    const keys = [...new Set([...Object.keys(before), ...Object.keys(own)])]
      .filter((k) => JSON.stringify(before[k]) !== JSON.stringify(own[k])).sort();
    if (!keys.length) return `<div class="empty">Same parameters as <b>${parentName}</b>.</div>`;
    const rows = keys.filter((k) => k.toLowerCase().includes(filter)).map((k) =>
      `<tr><td><code>${esc(k)}</code></td><td class="old">${esc(show(before[k]))}</td><td class="new">${esc(show(own[k]))}</td></tr>`).join('');
    return `<table class="diff"><tr><th>parameter</th><th>${parentName}</th><th>this stage</th></tr>${rows}</table>`;
  }

  function parametersBody(node, own) {
    if (!filter) return `<div class="tree">${tree(node.task.task_parameters, 'task_parameters', 0)}</div>`;
    return `<div class="flat">${Object.entries(own).filter(([k]) => k.toLowerCase().includes(filter))
      .map(([k, v]) => `<div class="leaf"><code>${esc(k)}</code> = <span class="v">${esc(show(v))}</span></div>`).join('')}</div>`;
  }

  function renderStage(id) {
    const stage = stages[id], node = nodes[id];
    const own = flatten(node.task.task_parameters);
    const into = transitions.filter((t) => t.target === id);
    const out = transitions.filter((t) => t.source === id);
    const tag = [stage.is_start && 'start', stage.is_final && 'final'].filter(Boolean).join(' · ');
    const policies = stage.policies.length
      ? stage.policies.map((p) => `<span class="chip ${p.is_start ? 'start' : ''}" title="${esc(p.rule)}">${p.is_start ? '▶ ' : ''}${esc(shortName(p.rule))}</span>`).join('')
      : '<span class="faint">no policies</span>';
    const body = tab === 'changes' ? changesBody(stage, own)
      : tab === 'parameters' ? parametersBody(node, own)
      : `<pre class="raw">${esc(JSON.stringify(node, null, 2))}</pre>`;
    const tabs = [['changes', `Changes${stage.n_changed !== null ? ` (${stage.n_changed})` : ''}`], ['parameters', 'Parameters'], ['raw', 'Raw JSON']]
      .map(([k, label]) => button(`class="${tab === k ? 'on' : ''}" data-tab="${k}"`, label)).join('');

    panel.innerHTML = `
      <div><div class="eyebrow">Stage${tag ? ' · ' + tag : ''}</div><h2>${esc(stage.name)}</h2>
      <div class="meta">${esc(stage.task)}${stage.task_version ? ' v' + esc(stage.task_version) : ''} · ${stage.n_parameters} parameters${stage.metrics_provider ? ` · metrics <code>${esc(shortName(stage.metrics_provider))}</code>` : ''}</div></div>
      <div class="chips">${policies}</div>
      <div class="flow">
        <div><div class="eyebrow">comes from</div>${into.map((t) => button(`data-go="${t.source}"`, esc(nodes[t.source].name))).join('') || '<span class="faint">—</span>'}</div>
        <div><div class="eyebrow">goes to</div>${out.map((t) => button(`data-go="${t.target}" title="${esc(t.rule)}"`, `${badge(t)} ${esc(nodes[t.target].name)}`)).join('') || '<span class="faint">final stage</span>'}</div>
      </div>
      <div class="tabs">${tabs}<input id="filter" placeholder="filter by path…" value="${esc(filter)}"></div>
      <div class="body">${body}</div>
      <div class="row foot">${button('data-act="open"', 'Open JSON in new tab ↗')}${button('data-act="download"', 'Download stage JSON')}${button('data-act="copy"', 'Copy')}</div>`;
  }

  function render() {
    if (!selection) panel.innerHTML = '<div class="empty">Click a stage or a transition.<br><small>Ctrl/⌘-click a stage opens its raw JSON in a new tab.</small></div>';
    else if (selection.transition) renderTransition(selection.transition);
    else renderStage(selection.stage);
  }

  function select(sel) {
    selection = sel;
    document.querySelectorAll('.view svg').forEach((svg) => svg.querySelectorAll('.stage').forEach((g) =>
      g.classList.toggle('selected', !!sel && g.dataset.stage === sel.stage)));
    render();
  }

  document.querySelectorAll('.view svg').forEach((svg) => { api = cvInit(svg, select, data) || api; });

  document.addEventListener('click', (ev) => {
    const b = ev.target.closest('button');
    if (!b) return;
    const node = selection && selection.stage ? nodes[selection.stage] : null;
    if (b.dataset.go) select({ stage: b.dataset.go });
    if (b.dataset.tab) { tab = b.dataset.tab; render(); }
    if (b.dataset.view) {
      document.querySelectorAll('.view').forEach((v) => { v.hidden = v.dataset.view !== b.dataset.view; });
      document.querySelectorAll('header [data-view]').forEach((x) => x.classList.toggle('on', x === b));
    }
    if (b.dataset.act === 'download-all') api.download(data.curriculum, (data.curriculum.name || 'curriculum') + '.json');
    if (b.dataset.act === 'open-transition') api.openJson(api.transitionJson(selection.transition));
    if (!node) return;
    if (b.dataset.act === 'open') api.openJson(node);
    if (b.dataset.act === 'download') api.download(node, node.name + '.json');
    if (b.dataset.act === 'copy') navigator.clipboard.writeText(JSON.stringify(node, null, 2)).then(() => { b.textContent = 'Copied ✓'; });
  });

  document.addEventListener('input', (ev) => {
    if (ev.target.id !== 'filter') return;
    filter = ev.target.value.toLowerCase();
    const caret = ev.target.selectionStart;
    render();
    const input = document.getElementById('filter');
    input.focus();
    input.setSelectionRange(caret, caret);
  });

  render();
})();
