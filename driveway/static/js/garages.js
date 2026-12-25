// Garage node cards. Loaded before config.js, which provides esc, api, refresh, heartbeatText, firmwareText, bindNodeMenus and the node toggle helpers.
const DOOR_TEXT = {open: 'Door open', closed: 'Door closed', transit: 'Door between limits', conflict: 'Door limit switches conflict'};
const GARAGE_TOPICS = [['port', 'Door'], ['light', 'Light'], ['heartbeat', 'Heartbeat'], ['logging', 'Logging']];

function garageMeta(node) {
  return `${node.ip_address} · Seen ${node.last_seen} · ${firmwareText(node)}`;
}

function garageStatusText(node) {
  if (!node.status) return 'No status received yet.';
  const parts = [DOOR_TEXT[node.status.port], node.status.out_relais_light ? 'Light on' : 'Light off'];
  if (node.status.mode !== 'active') parts.push(`In ${node.status.mode} mode`);
  return `${node.heartbeat_ok ? '' : 'Last known: '}${parts.join(' · ')}`;
}

function adoptingGarageHtml(node) {
  return `<article class="adopting-row"><div><div class="node-name">${esc(node.hostname)} <span class="badge">Garage</span></div>
    <div class="node-meta">${esc(garageMeta(node))}</div></div>
    <button type="button" data-adopt-garage="${esc(node.hostname)}">Adopt node</button></article>`;
}

function savedGarageHtml(node) {
  const urls = GARAGE_TOPICS.map(([topic, label]) => `
      <label>${label} callback URL<input name="${topic}_callback_url" type="url" pattern="http://.+" title="An http:// URL" maxlength="255" placeholder="Not subscribed" value="${esc(node[`${topic}_callback_url`])}"></label>`).join('');
  return `<article class="garage-card" data-hostname="${esc(node.hostname)}"><div class="node-top"><div>${nodeToggleHtml('garage', node.hostname)}
    <div class="node-meta garage-meta"></div><div class="garage-status"></div></div>
    <div class="node-actions"><span class="badge on">Adopted</span><span class="heartbeat-badge"></span>
    <button class="menu-trigger" type="button" aria-label="Node actions" aria-haspopup="menu">⋯</button>
    <div class="context-menu" role="menu" hidden><button type="button" role="menuitem" data-delete-garage="${esc(node.hostname)}">Delete node</button></div></div></div>
    <form class="node-form" data-id="${esc(node.hostname)}"${nodeFormHidden('garage', node.hostname)}>${urls}
      <div class="save-row"><label class="toggle"><input name="adopted" type="checkbox" checked> Adopted</label><button type="submit">Save settings</button></div>
    </form></article>`;
}

function renderGarages(saved, forceRender) {
  const container = document.querySelector('#garages');
  const editing = [...container.querySelectorAll('.node-form')].some((form) => form.dataset.dirty === 'true' || form.contains(document.activeElement));
  if (forceRender || !editing) {
    document.querySelector('#garage-count').textContent = `${saved.length} saved`;
    container.innerHTML = saved.length ? saved.map(savedGarageHtml).join('') :
      '<div class="empty">No saved garage nodes yet. Put a garage node in orphan mode, then adopt it above.</div>';
    container.querySelectorAll('.node-form').forEach((form) => {
      form.addEventListener('submit', saveGarage);
      form.addEventListener('input', () => { form.dataset.dirty = 'true'; });
    });
    container.querySelectorAll('[data-delete-garage]').forEach((button) => button.addEventListener('click', deleteGarage));
    bindNodeMenus(container);
    bindNodeToggles(container);
  }
  // Keep the reported status current even while a form is being edited.
  const nodes = new Map(saved.map((node) => [node.hostname, node]));
  container.querySelectorAll('.garage-card').forEach((card) => {
    const node = nodes.get(card.dataset.hostname);
    if (!node) return;
    card.classList.toggle('node-heartbeat-ok', node.heartbeat_ok);
    card.classList.toggle('node-heartbeat-stale', !node.heartbeat_ok);
    const badge = card.querySelector('.heartbeat-badge');
    badge.classList.toggle('ok', node.heartbeat_ok);
    badge.classList.toggle('stale', !node.heartbeat_ok);
    badge.textContent = heartbeatText(node);
    card.querySelector('.garage-meta').textContent = garageMeta(node);
    card.querySelector('.garage-status').textContent = garageStatusText(node);
  });
}

async function garageRequest(hostname, options, message) {
  const notice = document.querySelector('#garage-notice');
  notice.textContent = '';
  try {
    await api(`/api/garage-nodes/${encodeURIComponent(hostname)}`, options);
    notice.textContent = message;
    await refresh(false, false, true);
  } catch (error) { notice.textContent = error.message; }
}

function adoptGarage(event) {
  const hostname = event.currentTarget.dataset.adoptGarage;
  return garageRequest(hostname, {method: 'PATCH', body: JSON.stringify({adopted: true})},
    `${hostname} adopted; door, light and heartbeat callbacks configured.`);
}

function saveGarage(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const settings = {adopted: data.has('adopted')};
  GARAGE_TOPICS.forEach(([topic]) => { settings[`${topic}_callback_url`] = data.get(`${topic}_callback_url`); });
  return garageRequest(form.dataset.id, {method: 'PATCH', body: JSON.stringify(settings)},
    settings.adopted ? 'Garage node settings saved.' : `${form.dataset.id} released. It is announcing itself for adoption again.`);
}

function deleteGarage(event) {
  const hostname = event.currentTarget.dataset.deleteGarage;
  return garageRequest(hostname, {method: 'DELETE'},
    `Removed ${hostname}. To adopt it again, put it in orphan mode: hold its GP9 button for 10 to 15 seconds.`);
}
