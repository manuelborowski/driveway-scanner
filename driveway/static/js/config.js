const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

async function api(path, options = {}) {
  const response = await fetch(path, {headers: {'Content-Type': 'application/json'}, ...options});
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = Array.isArray(body.detail) ? body.detail.map((item) => item.msg).join('; ') : body.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.status === 204 ? null : response.json();
}

async function refresh(forceNodeRender = false, forceBeaconRender = false, forceGarageRender = false) {
  const [nodes, beacons, garages] = await Promise.all([api('/api/nodes'), api('/api/beacons'), api('/api/garage-nodes')]);
  const adopting = nodes.filter((node) => !node.adopted);
  const saved = nodes.filter((node) => node.adopted);
  const adoptingGarages = garages.filter((node) => !node.adopted);
  renderAdopting(adopting, adoptingGarages);
  renderGarages(garages.filter((node) => node.adopted), forceGarageRender);
  const nodeForms = [...document.querySelectorAll('#nodes .node-form')];
  const preserveEdits = !forceNodeRender && nodeForms.some((form) => form.dataset.dirty === 'true' || form.contains(document.activeElement));
  if (!preserveEdits) {
    document.querySelector('#node-count').textContent = `${saved.length} saved`;
    document.querySelector('#nodes').innerHTML = saved.length ? saved.map((node) => `
      <article class="node-card ${node.heartbeat_ok ? 'node-heartbeat-ok' : 'node-heartbeat-stale'}" data-scanner-id="${esc(node.scanner_id)}"><div class="node-top"><div>${nodeToggleHtml('scanner', node.scanner_id)}
      <div class="node-meta">${esc(scannerMeta(node))}</div></div>
      <div class="node-actions"><span class="badge on">Adopted</span>
      <span class="heartbeat-badge ${node.heartbeat_ok ? 'ok' : 'stale'}">${esc(heartbeatText(node))}</span>
      <button class="menu-trigger" type="button" aria-label="Node actions" aria-haspopup="menu">⋯</button>
      <div class="context-menu" role="menu" hidden><button type="button" role="menuitem" data-delete-node="${esc(node.scanner_id)}">Delete node</button></div></div></div>
      <form class="node-form" data-id="${esc(node.scanner_id)}"${nodeFormHidden('scanner', node.scanner_id)}>
        <label>Scanner ID<input name="scanner_id" value="${esc(node.scanner_id)}" required maxlength="80"></label>
        <label>Beacon callback URL<input name="beacon_callback_url" type="url" placeholder="http://server:5124/api/v1/callbacks/beacon" value="${esc(node.beacon_callback_url)}"></label>
        <label>Heartbeat callback URL<input name="heartbeat_callback_url" type="url" placeholder="http://server:5124/api/v1/callbacks/heartbeat" value="${esc(node.heartbeat_callback_url)}"></label>
        <div class="save-row"><label class="toggle"><input name="adopted" type="checkbox" checked> Adopted</label><button type="submit">Save settings</button></div>
      </form></article>`).join('') : '<div class="empty">No saved nodes yet. Adopt an announcing node to add it here.</div>';
    document.querySelectorAll('#nodes .node-form').forEach((form) => {
      form.addEventListener('submit', saveNode);
      form.addEventListener('input', () => { form.dataset.dirty = 'true'; });
      form.addEventListener('change', () => { form.dataset.dirty = 'true'; });
    });
    bindNodeMenus(document.querySelector('#nodes'));
    bindNodeToggles(document.querySelector('#nodes'));
    document.querySelectorAll('[data-delete-node]').forEach((button) => button.addEventListener('click', deleteNode));
  }
  updateHeartbeatStatus(saved);
  const beaconForms = [...document.querySelectorAll('.beacon-rssi-form')];
  const preserveBeaconEdits = !forceBeaconRender && beaconForms.some((form) => form.dataset.dirty === 'true' || form.contains(document.activeElement));
  if (!preserveBeaconEdits) {
    document.querySelector('#beacon-count').textContent = `${beacons.length} configured`;
    const beaconRows = beacons.map((beacon) => `
      <tr><td>${esc(beacon.mac_address)}</td><td><form class="beacon-rssi-form" data-mac="${esc(beacon.mac_address)}">
      <input name="min_rssi" type="number" min="-127" max="0" value="${esc(beacon.min_rssi)}" required aria-label="Minimum RSSI for ${esc(beacon.mac_address)}">
      <button type="submit">Update</button></form></td><td><button class="remove" data-delete="${esc(beacon.mac_address)}">Remove</button></td></tr>`).join('');
    document.querySelector('#beacons').innerHTML = beacons.length
      ? `<table class="beacon-table"><thead><tr><th>MAC address</th><th>Minimum RSSI</th><th></th></tr></thead><tbody>${beaconRows}</tbody></table>`
      : '<div class="empty">No beacon filters yet.</div>';
    document.querySelectorAll('.beacon-rssi-form').forEach((form) => {
      form.addEventListener('submit', updateBeaconRssi);
      form.addEventListener('input', () => { form.dataset.dirty = 'true'; });
      form.addEventListener('change', () => { form.dataset.dirty = 'true'; });
    });
    document.querySelectorAll('[data-delete]').forEach((button) => button.addEventListener('click', removeBeacon));
  }
}

function renderAdopting(scanners, garages) {
  const container = document.querySelector('#adopting-nodes');
  document.querySelector('#adopting-count').textContent = `${scanners.length + garages.length} waiting`;
  const rows = scanners.map((node) => `
    <article class="adopting-row"><div><div class="node-name">${esc(node.scanner_id)} <span class="badge">Scanner</span></div>
    <div class="node-meta">${esc(scannerMeta(node))}</div></div>
    <button type="button" data-adopt-node="${esc(node.scanner_id)}">Adopt node</button></article>`).concat(garages.map(adoptingGarageHtml));
  container.innerHTML = rows.join('') || '<div class="empty">No nodes are currently announcing for adoption.</div>';
  container.querySelectorAll('[data-adopt-node]').forEach((button) => button.addEventListener('click', adoptNode));
  container.querySelectorAll('[data-adopt-garage]').forEach((button) => button.addEventListener('click', adoptGarage));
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

// Collapsed panels are remembered per browser, because the cards are rebuilt on every refresh.
const COLLAPSED_KEY = 'collapsedNodes';
const collapsedNodes = new Set(loadCollapsedNodes());

function loadCollapsedNodes() {
  try {
    const saved = JSON.parse(localStorage.getItem(COLLAPSED_KEY));
    return Array.isArray(saved) ? saved : [];
  } catch { return []; }
}

function nodeToggleHtml(kind, id) {
  const key = `${kind}:${id}`;
  return `<div class="node-name"><button class="node-toggle" type="button" data-panel="${esc(key)}" aria-expanded="${!collapsedNodes.has(key)}">${esc(id)}</button></div>`;
}

function nodeFormHidden(kind, id) {
  return collapsedNodes.has(`${kind}:${id}`) ? ' hidden' : '';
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

function firmwareText(node) {
  return `Firmware ${node.firmware_version || 'unknown'}`;
}

function scannerMeta(node) {
  return `${node.ip_address}:${node.api_port} · Seen ${node.last_seen} · ${firmwareText(node)}`;
}

function heartbeatText(node) {
  if (node.heartbeat_ok) return 'Heartbeat OK';
  if (node.heartbeat_age_seconds === null) return 'No heartbeat';
  return `Heartbeat stale (${Math.floor(node.heartbeat_age_seconds)}s)`;
}

function updateHeartbeatStatus(nodes) {
  const saved = new Map(nodes.map((node) => [node.scanner_id, node]));
  document.querySelectorAll('.node-card').forEach((card) => {
    const node = saved.get(card.dataset.scannerId);
    if (!node) return;
    card.classList.toggle('node-heartbeat-ok', node.heartbeat_ok);
    card.classList.toggle('node-heartbeat-stale', !node.heartbeat_ok);
    const badge = card.querySelector('.heartbeat-badge');
    badge.classList.toggle('ok', node.heartbeat_ok);
    badge.classList.toggle('stale', !node.heartbeat_ok);
    badge.textContent = heartbeatText(node);
    card.querySelector('.node-meta').textContent = scannerMeta(node);
  });
}

function closeNodeMenus() {
  document.querySelectorAll('.context-menu').forEach((menu) => { menu.hidden = true; });
}

document.addEventListener('click', (event) => {
  if (!event.target.closest('.node-actions')) closeNodeMenus();
});

async function saveNode(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const notice = document.querySelector('#node-notice');
  notice.textContent = '';
  try {
    await api(`/api/nodes/${encodeURIComponent(form.dataset.id)}`, {method: 'PATCH', body: JSON.stringify({
      scanner_id: data.get('scanner_id'),
      beacon_callback_url: data.get('beacon_callback_url'),
      heartbeat_callback_url: data.get('heartbeat_callback_url'),
      adopted: data.has('adopted')
    })});
    notice.textContent = 'Node settings saved.';
    await refresh(true);
  } catch (error) { notice.textContent = error.message; }
}

async function adoptNode(event) {
  const scannerId = event.currentTarget.dataset.adoptNode;
  const notice = document.querySelector('#node-notice');
  notice.textContent = '';
  try {
    await api(`/api/nodes/${encodeURIComponent(scannerId)}`, {method: 'PATCH', body: JSON.stringify({adopted: true})});
    notice.textContent = `${scannerId} adopted; callbacks and beacon filters configured.`;
    await refresh(true);
  } catch (error) {
    notice.textContent = error.message;
    await refresh(true);
  }
}

document.querySelector('#beacon-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const notice = document.querySelector('#beacon-notice');
  notice.textContent = '';
  try {
    await api('/api/beacons', {method: 'POST', body: JSON.stringify({mac_address: data.get('mac_address'), min_rssi: Number(data.get('min_rssi'))})});
    form.reset();
    form.elements.namedItem('min_rssi').value = '-80';
    notice.textContent = 'Beacon saved and sent to adopted nodes.';
    await refresh(false, true);
  } catch (error) { notice.textContent = error.message; }
});

async function updateBeaconRssi(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const notice = document.querySelector('#beacon-notice');
  notice.textContent = '';
  try {
    await api('/api/beacons', {method: 'POST', body: JSON.stringify({mac_address: form.dataset.mac, min_rssi: Number(data.get('min_rssi'))})});
    notice.textContent = `Updated ${form.dataset.mac}; filter sent to adopted nodes.`;
    await refresh(false, true);
  } catch (error) { notice.textContent = error.message; }
}

async function removeBeacon(event) {
  const notice = document.querySelector('#beacon-notice');
  notice.textContent = '';
  try { await api(`/api/beacons/${encodeURIComponent(event.currentTarget.dataset.delete)}`, {method: 'DELETE'}); await refresh(false, true); }
  catch (error) { notice.textContent = error.message; }
}

async function deleteNode(event) {
  const scannerId = event.currentTarget.dataset.deleteNode;
  const notice = document.querySelector('#node-notice');
  notice.textContent = '';
  try {
    await api(`/api/nodes/${encodeURIComponent(scannerId)}`, {method: 'DELETE'});
    notice.textContent = `Removed ${scannerId} from saved nodes.`;
    await refresh();
  } catch (error) { notice.textContent = error.message; }
}

refresh().catch((error) => { document.querySelector('#node-notice').textContent = error.message; });
setInterval(() => refresh().catch(() => {}), 5000);
