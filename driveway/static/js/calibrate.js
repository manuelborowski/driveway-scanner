// Calibrate page: shows the received beacons, and records the position of the car.
const REFRESH_MS = 1000;
const QUEUE_KEY = 'calibration-queue';

const field = document.querySelector('#beacons');
const notice = document.querySelector('#notice');
const recordingButton = document.querySelector('#recording');
const positions = [...document.querySelectorAll('[data-position]')];
// From the garage to the road, as on the page.
const order = positions.map((button) => button.dataset.position);
// Changes that the server has not confirmed yet, oldest first. They survive a reload of the page.
const queue = JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]');
// Whether beacons are recorded, and the pushed buttons since the car last turned. The server only sets the buttons when the page opens.
let session = null;
let sending = false;
let online = true;
let counts = '';

async function post(path, body) {
  const response = await fetch(`api/calibration/${path}`, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), signal: AbortSignal.timeout(5000)});
  // The server will never accept an invalid request, so do not repeat it.
  if (!response.ok && response.status !== 422) throw new Error(`Request failed (${response.status})`);
  return response.json();
}

function saveQueue() { localStorage.setItem(QUEUE_KEY, JSON.stringify(queue)); }

async function sendQueue() {
  if (sending) return;
  sending = true;
  try {
    while (queue.length) {
      const {path, at, body} = queue[0];
      await post(path, {...body, age_ms: Math.max(0, Date.now() - at)});
      queue.shift();
      saveQueue();
    }
    online = true;
  } catch { online = false; }
  sending = false;
  renderNotice();
}

function record(path, body) {
  queue.push({path, at: Date.now(), body});
  saveQueue();
  render();
  sendQueue();
}

function markPressed(position) {
  const {pressed} = session;
  const places = pressed.map((item) => order.indexOf(item));
  const step = order.indexOf(position) - places.at(-1);
  // When the car turns, a new trip starts at the last pushed button.
  if ((places.at(-1) - places[0]) * step < 0) pressed.splice(0, pressed.length - 1);
  pressed.push(position);
}

function render() {
  const {pressed, recording} = session;
  recordingButton.textContent = recording ? 'Stop recording' : 'Start recording';
  recordingButton.dataset.recording = recording;
  recordingButton.disabled = false;
  for (const button of positions) {
    button.disabled = !recording;
    button.setAttribute('aria-pressed', pressed.includes(button.dataset.position));
  }
}

function renderNotice() {
  if (online) notice.textContent = counts;
  else notice.textContent = queue.length ? `No connection. ${queue.length} to send later.` : 'No connection with the server.';
}

function renderBeacons(beacons) {
  // Replacing the text would undo a selection or scroll position.
  const text = beacons.map(({received_at: time, scanner, rssi, beacon_mac: mac, type, name}) =>
    `${new Date(time).toLocaleTimeString('en-GB')} ${scanner} ${rssi} ${type ? `${type} ${name}`.trim() : mac}`).join('\n') || 'No beacons received yet.';
  if (field.value !== text) field.value = text;
}

async function refresh() {
  await sendQueue();
  // Without the queued changes, the server's state is out of date.
  if (queue.length) return;
  const shown = session;
  try {
    const response = await fetch('api/calibration', {cache: 'no-store', signal: AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    const state = await response.json();
    online = true;
    if (!session) session = {pressed: state.pressed};
    // Not if a button was pushed during the request.
    if (!queue.length && (shown === session || !shown)) {
      counts = `Trips: ${state.leaving_count} leaving, ${state.returning_count} returning. Beacons: ${state.beacon_count}`;
      // The server also stops by itself after a while.
      if (session.recording !== state.recording) {
        session.recording = state.recording;
        render();
      }
    }
    renderBeacons(state.latest_beacons);
  } catch { online = false; }
  renderNotice();
}

async function poll() {
  if (!document.hidden) await refresh();
  setTimeout(poll, REFRESH_MS);
}

recordingButton.addEventListener('click', () => {
  session = {recording: !session.recording, pressed: []};
  record('recording', {recording: session.recording});
});
positions.forEach((button) => button.addEventListener('click', () => {
  const {position} = button.dataset;
  markPressed(position);
  // The id lets the server ignore a repeated request.
  record('marks', {position, id: `${Date.now()}-${Math.random().toString(36).slice(2)}`});
}));
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
poll();
