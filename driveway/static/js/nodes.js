// Node cards, the same for every node type. Loaded before config.js, which provides esc, api and refresh.
const DOOR_TEXT = {open: 'Door open', opening: 'Door opening', closed: 'Door closed', closing: 'Door closing', stopped: 'Door stopped', conflict: 'Door limit switches conflict'};
const TOPIC_LABELS = {port: 'Door'};

// What the page adds for the node types it knows. Other types work without an entry here.
const NODE_TYPES = {
  scanner: {rename: true, empty: 'No saved scanner nodes yet. Adopt an announcing node to add it here.'},
  garage: {
    empty: 'No saved garage nodes yet. Put a garage node in orphan mode, then adopt it above.',
    orphanHint: 'hold its GP9 button for 10 to 15 seconds',
    statusText: (status) => {
      const parts = [DOOR_TEXT[status.port], status.out_relais_light ? 'Light on' : 'Light off'];
      if (status.mode !== 'active') parts.push(`In ${status.mode} mode`);
      return parts.filter(Boolean).join(' · ');
    }
  }
};

const nodeType = (type) => NODE_TYPES[type] || {empty: ''};
const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const nodeKey = (node) => `${node.node_type}:${node.name}`;
const nodePath = (element) => `api/nodes/${encodeURIComponent(element.dataset.type)}/${encodeURIComponent(element.dataset.name)}`;
const nodeData = (node) => `data-type="${esc(node.node_type)}" data-name="${esc(node.name)}"`;

function nodeMeta(node) {
  return `${node.ip_address}:${node.api_port} · Seen ${node.last_seen} · Firmware ${node.firmware_version || 'unknown'}`;
}

function nodeStatusText(node) {
  const statusText = nodeType(node.node_type).statusText;
  if (!statusText) return '';
  if (!node.status) return 'No status received yet.';
  return `${node.heartbeat_ok ? '' : 'Last known: '}${statusText(node.status)}`;
}

function heartbeatText(node) {
  if (node.heartbeat_ok) return 'Heartbeat OK';
  if (node.heartbeat_age_seconds === null) return 'No heartbeat';
  return `Heartbeat stale (${Math.floor(node.heartbeat_age_seconds)}s)`;
}

function renderAdopting(nodes) {
  const container = document.querySelector('#adopting-nodes');
  document.querySelector('#adopting-count').textContent = `${nodes.length} waiting`;
  container.innerHTML = nodes.map((node) => `
    <article class="adopting-row"><div><div class="node-name">${esc(node.name)} <span class="badge">${esc(node.node_type)}</span></div>
    <div class="node-meta">${esc(nodeMeta(node))}</div></div>
    <button type="button" data-adopt ${nodeData(node)}>Adopt node</button></article>`).join('')
    || '<div class="empty">No nodes are currently announcing for adoption.</div>';
  container.querySelectorAll('[data-adopt]').forEach((button) => button.addEventListener('click', adoptNode));
}

function savedNodeHtml(node) {
  const collapsed = collapsedNodes.has(nodeKey(node));
  const name = nodeType(node.node_type).rename
    ? `<label>Name<input name="name" value="${esc(node.name)}" required maxlength="32" pattern="[A-Za-z0-9]([A-Za-z0-9\\-]*[A-Za-z0-9])?" title="Letters, digits and hyphens, with no hyphen at either end"></label>` : '';
  const urls = Object.entries(node.callbacks).map(([topic, url]) => `
      <label>${esc(TOPIC_LABELS[topic] || capitalize(topic))} callback URL<input name="callback:${esc(topic)}" type="url" pattern="http://.+" title="An http:// URL" maxlength="255" placeholder="Not subscribed" value="${esc(url)}"></label>`).join('');
  return `<article class="node-card" ${nodeData(node)}><div class="node-top"><div>
    <div class="node-name"><button class="node-toggle" type="button" data-panel="${esc(nodeKey(node))}" aria-expanded="${!collapsed}">${esc(node.name)}</button></div>
    <div class="node-meta"></div><div class="node-status"></div></div>
    <div class="node-actions"><span class="badge on">Adopted</span><span class="heartbeat-badge"></span>
    <button class="menu-trigger" type="button" aria-label="Node actions" aria-haspopup="menu">⋯</button>
    <div class="context-menu" role="menu" hidden><button type="button" role="menuitem" data-delete ${nodeData(node)}>Delete node</button></div></div></div>
    <form class="node-form" ${nodeData(node)}${collapsed ? ' hidden' : ''}>${name}${urls}
      <div class="save-row"><label class="toggle"><input name="adopted" type="checkbox" checked> Adopted</label><button type="submit">Save settings</button></div>
    </form></article>`;
}

function nodeSection(type) {
  let section = document.querySelector(`#saved-nodes [data-section="${type}"]`);
  if (!section) {
    section = document.createElement('section');
    section.dataset.section = type;
    section.innerHTML = `<div class="section-head"><h2>Saved ${esc(type)} nodes</h2><span class="count"></span></div>
      <div class="node-list"></div><div class="notice" role="status"></div>`;
    document.querySelector('#saved-nodes').append(section);
  }
  return section;
}

const nodeNotice = (type, text) => { nodeSection(type).querySelector('.notice').textContent = text; };

function renderSaved(nodes, forceType) {
  const types = new Set([...Object.keys(NODE_TYPES), ...nodes.map((node) => node.node_type)]);
  document.querySelectorAll('#saved-nodes [data-section]').forEach((section) => types.add(section.dataset.section));
  types.forEach((type) => renderSection(type, nodes.filter((node) => node.node_type === type), type === forceType));
}

function renderSection(type, nodes, force) {
  const section = nodeSection(type);
  const editing = [...section.querySelectorAll('.node-form')].some((form) => form.dataset.dirty === 'true' || form.contains(document.activeElement));
  if (force || !editing) {
    section.querySelector('.count').textContent = `${nodes.length} saved`;
    const list = section.querySelector('.node-list');
    list.innerHTML = nodes.map(savedNodeHtml).join('') || `<div class="empty">${esc(nodeType(type).empty)}</div>`;
    list.querySelectorAll('.node-form').forEach((form) => {
      form.addEventListener('submit', saveNode);
      form.addEventListener('input', () => { form.dataset.dirty = 'true'; });
      form.addEventListener('change', () => { form.dataset.dirty = 'true'; });
    });
    list.querySelectorAll('[data-delete]').forEach((button) => button.addEventListener('click', deleteNode));
    bindNodeMenus(list);
    bindNodeToggles(list);
  }
  // Keep the reported status current even while a form is being edited.
  const saved = new Map(nodes.map((node) => [node.name, node]));
  section.querySelectorAll('.node-card').forEach((card) => {
    const node = saved.get(card.dataset.name);
    if (!node) return;
    card.classList.toggle('node-heartbeat-ok', node.heartbeat_ok);
    card.classList.toggle('node-heartbeat-stale', !node.heartbeat_ok);
    const badge = card.querySelector('.heartbeat-badge');
    badge.classList.toggle('ok', node.heartbeat_ok);
    badge.classList.toggle('stale', !node.heartbeat_ok);
    badge.textContent = heartbeatText(node);
    card.querySelector('.node-meta').textContent = nodeMeta(node);
    card.querySelector('.node-status').textContent = nodeStatusText(node);
  });
}

function bindNodeMenus(container) {
  container.querySelectorAll('article').forEach((card) => card.addEventListener('contextmenu', (event) => {
    event.preventDefault();
    closeNodeMenus();
    card.querySelector('.context-menu').hidden = false;
  }));
  container.querySelectorAll('.menu-trigger').forEach((button) => button.addEventListener('click', (event) => {
    event.stopPropagation();
    const menu = button.parentElement.querySelector('.context-menu');
    const wasOpen = !menu.hidden;
    closeNodeMenus();
    menu.hidden = wasOpen;
  }));
}

function closeNodeMenus() {
  document.querySelectorAll('.context-menu').forEach((menu) => { menu.hidden = true; });
}

document.addEventListener('click', (event) => {
  if (!event.target.closest('.node-actions')) closeNodeMenus();
});

// Collapsed panels are remembered per browser, because the cards are rebuilt on every refresh.
const COLLAPSED_KEY = 'collapsedNodes';
const collapsedNodes = new Set(loadCollapsedNodes());

function loadCollapsedNodes() {
  try {
    const saved = JSON.parse(localStorage.getItem(COLLAPSED_KEY));
    return Array.isArray(saved) ? saved : [];
  } catch { return []; }
}

function bindNodeToggles(container) {
  container.querySelectorAll('.node-toggle').forEach((button) => button.addEventListener('click', () => {
    const collapse = button.getAttribute('aria-expanded') === 'true';
    button.setAttribute('aria-expanded', String(!collapse));
    button.closest('article').querySelector('.node-form').hidden = collapse;
    if (collapse) collapsedNodes.add(button.dataset.panel);
    else collapsedNodes.delete(button.dataset.panel);
    try { localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...collapsedNodes])); } catch { /* Not remembered after a reload. */ }
  }));
}

async function nodeRequest(element, options, message) {
  const type = element.dataset.type;
  nodeNotice(type, '');
  try {
    await api(nodePath(element), options);
    nodeNotice(type, message);
    await refresh(type);
  } catch (error) { nodeNotice(type, error.message); }
}

function adoptNode(event) {
  const button = event.currentTarget;
  return nodeRequest(button, {method: 'PATCH', body: JSON.stringify({adopted: true})}, `${button.dataset.name} adopted; callbacks configured.`);
}

async function forceAdoptNode(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button');
  const notice = document.querySelector('#force-adopt-notice');
  const address = form.elements.namedItem('ip_address').value;
  notice.textContent = `Contacting ${address}…`;
  button.disabled = true;
  try {
    const node = await api('api/nodes/adopt', {method: 'POST', body: JSON.stringify({ip_address: address})});
    form.reset();
    notice.textContent = `${capitalize(node.node_type)} node ${node.name} adopted; callbacks configured.`;
    await refresh(node.node_type);
  } catch (error) { notice.textContent = error.message; }
  finally { button.disabled = false; }
}

document.querySelector('#force-adopt-form').addEventListener('submit', forceAdoptNode);

function saveNode(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const settings = {adopted: false, callbacks: {}};
  for (const [field, value] of new FormData(form)) {
    if (field === 'name') settings.name = value;
    else if (field === 'adopted') settings.adopted = true;
    else settings.callbacks[field.slice('callback:'.length)] = value;
  }
  return nodeRequest(form, {method: 'PATCH', body: JSON.stringify(settings)},
    settings.adopted ? 'Node settings saved.' : `${settings.name || form.dataset.name} released. It is announcing itself for adoption again.`);
}

function deleteNode(event) {
  const {type, name} = event.currentTarget.dataset;
  const hint = nodeType(type).orphanHint;
  return nodeRequest(event.currentTarget, {method: 'DELETE'},
    `Removed ${name}.${hint ? ` To adopt it again, put it in orphan mode: ${hint}.` : ''}`);
}
