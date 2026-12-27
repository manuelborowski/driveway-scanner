// Mobile page: shows the state that each adopted garage node reports, and sends it pulses.
const PORT_TEXT = {open: 'Deur open', opening: 'Deur gaat open', closed: 'Deur dicht', closing: 'Deur gaat dicht', stopped: 'Deur gestopt', unknown: 'Stand van de deur onbekend'};
const LIGHT_TEXT = {on: 'Licht aan', off: 'Licht uit', unknown: 'Stand van het licht onbekend'};
const REFRESH_MS = 1000;

const container = document.querySelector('#garages');
const notice = document.querySelector('#notice');
const cards = new Map();
let errorUntil = 0;

function createCard(name) {
  const card = document.querySelector('#garage').content.firstElementChild.cloneNode(true);
  card.querySelector('h2').textContent = name;
  card.querySelectorAll('button').forEach((button) => button.addEventListener('click', () => pulse(name, button)));
  container.append(card);
  return card;
}

function setState(card, output, icon, state, text) {
  const image = card.querySelector(`.${output}-icon`);
  const source = `/static/img/${icon}-${state}.svg`;
  // Setting the same source again would restart the animation.
  if (image.getAttribute('src') !== source) image.src = source;
  image.alt = text[state];
  const button = card.querySelector(`[data-output="${output}"]`);
  button.disabled = state === 'unknown' || button.dataset.busy === 'true';
}

function render(nodes) {
  for (const [name, card] of cards) {
    if (!nodes.some((node) => node.name === name)) { card.remove(); cards.delete(name); }
  }
  for (const {name, status, heartbeat_ok: online} of nodes) {
    if (!cards.has(name)) cards.set(name, createCard(name));
    const card = cards.get(name);
    card.querySelector('h2').hidden = nodes.length === 1;
    setState(card, 'port', 'garage', online && status.port in PORT_TEXT ? status.port : 'unknown', PORT_TEXT);
    setState(card, 'light', 'light', online ? (status.out_relais_light ? 'on' : 'off') : 'unknown', LIGHT_TEXT);
  }
}

async function refresh() {
  let message = '';
  try {
    const response = await fetch('/api/nodes', {cache: 'no-store', signal: AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error();
    const nodes = (await response.json()).filter((node) => node.node_type === 'garage' && node.adopted);
    render(nodes);
    if (!nodes.length) message = 'Nog geen garage gekoppeld. Voeg de garage-node toe op de configuratiepagina.';
  } catch {
    render([...cards.keys()].map((name) => ({name, heartbeat_ok: false})));
    message = 'Geen verbinding met de server.';
  }
  if (Date.now() >= errorUntil) notice.textContent = message;
}

function showError(text) {
  notice.textContent = text;
  errorUntil = Date.now() + 6000;
}

async function pulse(name, button) {
  button.dataset.busy = 'true';
  button.disabled = true;
  errorUntil = 0;
  try {
    const response = await fetch(`/api/nodes/garage/${encodeURIComponent(name)}/${button.dataset.output}/pulse`, {method: 'POST'});
    if (!response.ok) showError(response.status === 409 ? 'De garage is in testmodus of wordt bijgewerkt. Probeer het later opnieuw.' : 'De garage antwoordt niet.');
  } catch { showError('Geen verbinding met de server.'); }
  button.dataset.busy = 'false';
  await refresh();
}

async function poll() {
  if (!document.hidden) await refresh();
  setTimeout(poll, REFRESH_MS);
}

document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
poll();
