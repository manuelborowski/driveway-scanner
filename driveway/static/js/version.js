fetch('/api/version')
  .then((response) => (response.ok ? response.json() : {}))
  .then(({version}) => { if (version) document.querySelector('#version').textContent = `v${version}`; })
  .catch(() => {});
