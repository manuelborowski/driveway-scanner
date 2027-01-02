// Tags that leave and return, and the switch for the automatic garage control. Loaded after config.js, which provides esc and api.
const EVENT_TEXT = {leaving: 'Leaving', returning: 'Returning', home: 'At home, return not noticed in time'};

const controlSwitch = document.querySelector('#garage-control');
const controlNotice = document.querySelector('#garage-control-notice');
const tagLabel = (tag, mac) => (tag.type ? `${tag.type} ${tag.name}`.trim() : mac);

async function refreshEvents() {
  const {enabled, tags, events} = await api('api/garage-control');
  if (!controlSwitch.disabled || !controlSwitch.dataset.loaded) controlSwitch.checked = enabled;
  if (!controlSwitch.dataset.loaded) {
    controlSwitch.dataset.loaded = 'true';
    controlSwitch.disabled = false;
  }
  document.querySelector('#tag-locations').textContent = tags
    .map((tag) => `${tagLabel(tag, tag.mac_address)}: ${tag.enabled ? (tag.event === 'leaving' ? 'away' : 'at home') : 'disabled'}`).join(' · ');
  const rows = events.map((event) => `
    <tr><td>${esc(new Date(event.occurred_at).toLocaleString('en-GB'))}</td><td>${esc(tagLabel(event, event.beacon_mac))}</td>
    <td>${esc(EVENT_TEXT[event.event] || event.event)}</td><td>${esc(event.result)}</td></tr>`).join('');
  document.querySelector('#tag-events').innerHTML = events.length
    ? `<table class="beacon-table event-table"><thead><tr><th>Time</th><th>Tag</th><th>Event</th><th>Garage</th></tr></thead><tbody>${rows}</tbody></table>`
    : '<div class="empty">No tag has left or returned yet.</div>';
}

controlSwitch.addEventListener('change', async () => {
  const enabled = controlSwitch.checked;
  controlSwitch.disabled = true;
  try {
    await api('api/garage-control', {method: 'PUT', body: JSON.stringify({enabled})});
    controlNotice.textContent = enabled ? 'The garage is now operated automatically.' : 'The garage is no longer operated automatically.';
  } catch (error) {
    controlSwitch.checked = !enabled;
    controlNotice.textContent = error.message;
  }
  controlSwitch.disabled = false;
});

refreshEvents().catch((error) => { controlNotice.textContent = error.message; });
setInterval(() => refreshEvents().catch(() => {}), 5000);
