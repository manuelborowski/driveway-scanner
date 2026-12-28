// Calibrate page: shows the received beacons, and records the run, the direction and the position of the car.
const REFRESH_MS = 1000;
const QUEUE_KEY = 'calibration-queue';

const field = document.querySelector('#beacons');
const notice = document.querySelector('#notice');
const recordingButton = document.querySelector('#recording');
const positions = [...document.querySelectorAll('[data-position]')];
const directions = [...document.querySelectorAll('[data-direction]')];
// Changes that the server has not confirmed yet, oldest first. They survive a reload of the page.
const queue = JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]');
// The run, direction, pushed buttons and whether beacons are recorded. The server only sets the first three when the page opens.
let session = null;
let sending = false;
let online = true;
let beaconCount = 0;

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
  queue.push({path, at: Date.now(), body: {run: session.run, direction: session.direction, ...body}});
  saveQueue();
  render();
  sendQueue();
}

function changeSession(change) {
  session = {...session, ...change, pressed: new Set()};
  beaconCount = 0;
  record('session', {});
}

function render() {
  const {run, direction, pressed, recording} = session;
  recordingButton.textContent = recording ? 'Stop recording' : 'Start recording';
  recordingButton.dataset.recording = recording;
  recordingButton.disabled = false;
  document.querySelector('#run').textContent = `Run ${run}`;
  document.querySelector('#previous-run').disabled = run <= 1;
  document.querySelector('#next-run').disabled = false;
  for (const button of directions) {
    button.disabled = false;
    button.setAttribute('aria-pressed', button.dataset.direction === direction);
  }
  for (const button of positions) {
    const {position} = button.dataset;
    button.disabled = !recording;
    button.setAttribute('aria-pressed', pressed.has(position));
    if (position.includes('-')) {
      // The garage is at the top, so the car goes down when it leaves.
      const [low, high] = position.split('-');
      button.textContent = direction === 'leaving' ? `${high} ↓ ${low}` : `${low} ↑ ${high}`;
      button.setAttribute('aria-label', direction === 'leaving' ? `From ${high} to ${low}` : `From ${low} to ${high}`);
    }
  }
}

function renderNotice() {
  if (online) notice.textContent = session ? `Beacons recorded in this run: ${beaconCount}` : '';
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
  // Without the queued changes, the server's run and direction are out of date.
  if (queue.length) return;
  const shown = session;
  try {
    const response = await fetch('api/calibration', {cache: 'no-store', signal: AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    const state = await response.json();
    online = true;
    if (!session) {
      session = {run: state.run, direction: state.direction, pressed: new Set(state.pressed)};
    }
    // Not if a button was pushed during the request.
    if (!queue.length && (shown === session || !shown)) {
      beaconCount = state.beacon_count;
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
  session = {...session, recording: !session.recording};
  record('recording', {recording: session.recording});
});
document.querySelector('#previous-run').addEventListener('click', () => changeSession({run: session.run - 1}));
document.querySelector('#next-run').addEventListener('click', () => changeSession({run: session.run + 1}));
directions.forEach((button) => button.addEventListener('click', () => {
  if (button.dataset.direction !== session.direction) changeSession({direction: button.dataset.direction});
}));
positions.forEach((button) => button.addEventListener('click', () => {
  const {position} = button.dataset;
  session.pressed.add(position);
  // The id lets the server ignore a repeated request.
  record('marks', {position, id: `${Date.now()}-${Math.random().toString(36).slice(2)}`});
}));
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
poll();
