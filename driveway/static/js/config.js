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

async function refresh(forceNodeType = null, forceBeaconRender = false) {
  const [nodes, beacons] = await Promise.all([api('/api/nodes'), api('/api/beacons')]);
  renderAdopting(nodes.filter((node) => !node.adopted));
  renderSaved(nodes.filter((node) => node.adopted), forceNodeType);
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
    document.querySelectorAll('#beacons [data-delete]').forEach((button) => button.addEventListener('click', removeBeacon));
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
    await refresh(null, true);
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
    await refresh(null, true);
  } catch (error) { notice.textContent = error.message; }
}

async function removeBeacon(event) {
  const notice = document.querySelector('#beacon-notice');
  notice.textContent = '';
  try { await api(`/api/beacons/${encodeURIComponent(event.currentTarget.dataset.delete)}`, {method: 'DELETE'}); await refresh(null, true); }
  catch (error) { notice.textContent = error.message; }
}

refresh().catch((error) => { nodeNotice(Object.keys(NODE_TYPES)[0], error.message); });
setInterval(() => refresh().catch(() => {}), 5000);
