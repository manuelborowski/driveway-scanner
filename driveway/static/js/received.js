const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

const formatReceivedAt = (value) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(undefined, {
    timeZone: 'Europe/Brussels', dateStyle: 'short', timeStyle: 'medium'
  }).format(date);
};

async function refresh() {
  const response = await fetch('/api/received-beacons');
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  const records = await response.json();
  document.querySelector('#count').textContent = `${records.length} recent`;
  const rows = records.map((item) => `
    <tr><td>${esc(formatReceivedAt(item.received_at))}</td><td>${esc(item.scanner_id)}</td>
    <td>${esc(item.beacon_mac)}</td><td>${esc(item.rssi)} dBm</td><td>${esc(item.uptime_ms)} ms</td></tr>`).join('');
  document.querySelector('#observations').innerHTML = records.length
    ? `<table><thead><tr><th>Received</th><th>Scanner</th><th>Beacon MAC</th><th>RSSI</th><th>Uptime</th></tr></thead><tbody>${rows}</tbody></table>`
    : '<div class="empty">No beacons received yet. Enable the callback feed on an adopted node.</div>';
}

refresh().catch((error) => { document.querySelector('#observations').textContent = error.message; });
setInterval(() => refresh().catch(() => {}), 2000);
