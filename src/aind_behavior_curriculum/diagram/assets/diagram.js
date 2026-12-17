// Makes a curriculum SVG interactive. Runs only where the viewer allows scripts.
// `onSelect` is optional: without it, clicking a stage opens its JSON in a new tab.
function cvInit(svg, onSelect, data) {
  if (!data) {
    const el = svg.querySelector('script.cv-data');
    if (!el) return null;
    data = JSON.parse(el.textContent);
  }
  const nodes = data.curriculum.graph.nodes;
  const transitions = data.view.transitions;

  const blobUrl = (obj) => URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' }));
  const openJson = (obj) => window.open(blobUrl(obj), '_blank');
  const download = (obj, filename) => {
    const a = document.createElementNS('http://www.w3.org/1999/xhtml', 'a');
    a.href = blobUrl(obj);
    a.download = filename;
    document.documentElement.appendChild(a);
    a.click();
    a.remove();
  };
  const transitionJson = (t) => ({
    from: nodes[t.source].name, to: nodes[t.target].name,
    priority: t.priority + 1, of: t.siblings, rule: t.rule,
  });

  const api = {
    data, openJson, download, transitionJson,
    select(id) { svg.querySelectorAll('.stage').forEach((g) => g.classList.toggle('selected', g.dataset.stage === id)); },
  };

  svg.classList.add('live');
  svg.querySelectorAll('.stage').forEach((g) => g.addEventListener('click', (ev) => {
    const id = g.dataset.stage;
    if (onSelect && !(ev.ctrlKey || ev.metaKey)) { api.select(id); onSelect({ stage: id }); }
    else openJson(nodes[id]);
  }));
  svg.querySelectorAll('.edge[data-edge]').forEach((g) => g.addEventListener('click', () => {
    const t = transitions[Number(g.dataset.edge)];
    if (onSelect) onSelect({ transition: t });
    else openJson(transitionJson(t));
  }));
  svg.querySelectorAll('.download').forEach((el) => el.addEventListener('click', () => {
    download(data.curriculum, (data.curriculum.name || 'curriculum') + '.json');
  }));
  return api;
}
