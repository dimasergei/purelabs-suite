/* Private list audits have no shared state or rows with public site reports. */
(() => {
  'use strict';
  const form = document.getElementById('crawl');
  if (!form || document.getElementById('protectedAudit')) return;
  const section = document.createElement('section');
  section.id = 'protectedAudit';
  section.innerHTML = `
    <details>
      <summary>Protected document audit</summary>
      <p>Check up to 50,000 approved HTML paths on getpurelabs.com. Each URL is checked anonymously first.
      Only paths returning a 401 or 403 Bearer challenge receive the read-only token. The audit follows robots.txt and never follows redirects.</p>
      <div class="row">
        <label>Document folder<input data-field="folder" value="/research-documentation/" maxlength="240"
          autocomplete="off" autocapitalize="none" spellcheck="false"></label>
        <label>URL list (.txt)<input type="file" data-field="file" accept=".txt,text/plain"></label>
      </div>
      <small>Choose a UTF-8 text file or paste one HTTPS URL or path per line. Use one content folder.
      Omit query strings, fragments, account and action URLs.</small>
      <details><summary>Supported folders</summary>
        <small>articles, docs, documentation, education, guides, learn, library, private, protected, reports,
        research, research-documentation, research-tools, research-glossary, resources or staging.
        Start and end the folder with a slash. Subfolders are supported.</small>
      </details>
      <label>Or paste paths<textarea data-field="paths" spellcheck="false" rows="3" autocomplete="off"
        placeholder="/research-documentation/example"></textarea></label>
      <div class="row">
        <label>Read-only bearer<input type="password" data-field="token" autocomplete="new-password"
          maxlength="2048" spellcheck="false" placeholder="Scoped document token"></label>
        <label><input type="checkbox" data-field="authorized" autocomplete="off"> I control this folder
          and have a token limited to reading its listed documents.</label>
      </div>
      <small>Use a dedicated site-issued bearer. Never enter cookies, passwords or administrator keys.
      Credentials and paths stay in memory during the job. The Mac saves aggregate counts and a fingerprint
      of the ordered list. Resuming requires the same list and folder plus a fresh bearer.</small>
      <div class="row">
        <button type="button" data-field="start">Start protected audit</button>
        <button type="button" class="alt" data-field="refresh">Refresh history</button>
      </div>
      <p data-field="status" role="status"></p>
      <div data-field="history" hidden>
        <label>Protected audits · UTC<select data-field="select"></select></label>
        <p data-field="message"></p>
        <progress data-field="progress" aria-label="Protected paths processed" style="width:100%"></progress>
        <div class="row">
          <button type="button" data-field="pause" hidden>Pause</button>
          <button type="button" data-field="resume" hidden>Resume with supplied list</button>
          <button type="button" data-field="stop" class="alt" hidden>Stop permanently</button>
          <button type="button" data-field="export" class="alt">Export counts CSV</button>
        </div>
        <div class="audit-metrics" data-field="counts"></div>
        <small>Public responses, redirects and denied paths do not establish authenticated coverage.
          Document checks apply to protected HTML only. Requests run 3–7 seconds apart.</small>
      </div>
    </details>`;
  form.after(section);
  const details = section.querySelector('details');
  const field = name => section.querySelector('[data-field="'+name+'"]');
  const summary = {
    protected:'Protected HTML', public:'Public responses', blocked:'Robots blocked',
    redirects:'Redirects', http_errors:'HTTP errors', unreadable:'Unreadable', unsupported_auth:'No Bearer challenge',
    missing_title:'Missing title', missing_h1:'Missing H1', missing_canonical:'Missing canonical',
    missing_alt:'Missing alt', missing_noindex:'No general noindex', missing_cache_policy:'No private cache directive'
  };
  let runs = [], timer, busy = false;
  const selected = () => runs.find(r => String(r.id) === field('select').value);
  function paint() {
    const r = selected();
    field('history').hidden = !r;
    field('start').disabled = busy || runs.some(x => x.state === 'Running');
    for (const action of ['pause','stop','resume','refresh']) field(action).disabled = busy;
    if (!r) return;
    field('pause').hidden = r.state !== 'Running';
    field('resume').hidden = r.state !== 'Paused';
    field('stop').hidden = !['Running','Paused'].includes(r.state);
    field('message').textContent = r.state+' · '+r.checked+' of '+r.total+' processed'+
      (r.reason?' · '+r.reason:'');
    field('progress').max = r.total;
    field('progress').value = r.checked;
    field('counts').replaceChildren(...Object.entries(summary).map(([key, name]) => {
      const tile = document.createElement('div'), title = document.createElement('span'), value = document.createElement('b');
      title.className = 'micro'; title.textContent = name; value.textContent = r[key];
      tile.append(title,value); return tile;
    }));
  }
  async function request(path='', body, token='') {
    const headers = {'Content-Type':'application/json'};
    if (token) headers['X-Pure-Audit-Read'] = token;
    const res = await fetch('/api/private-audit'+path, {
      method: body ? 'POST' : 'GET', cache:'no-store', redirect:'error', credentials:'same-origin',
      headers, body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(25000)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check your inputs.');
    return data;
  }
  function clearInputs() {
    field('token').value = field('paths').value = field('file').value = '';
    field('authorized').checked = false;
  }
  async function run(action='refresh') {
    if (busy) return;
    busy = true; clearTimeout(timer); paint();
    let target = selected()?.id;
    field('status').textContent = '';
    try {
      if (action === 'start' || action === 'resume') {
        if (window.protonConfirmed?.() !== true || !field('authorized').checked)
          throw new Error('Confirm Proton VPN and your permission to read this folder.');
        const file = field('file').files[0];
        if (file && field('paths').value.trim()) throw new Error('Choose either a file or pasted paths.');
        if (file && file.size > 16*1024*1024) throw new Error('Use a file under 16 MiB.');
        const paths = file ? await file.text() : field('paths').value;
        const token = field('token').value;
        field('token').value = '';
        if (!/^[A-Za-z0-9._~-]{16,2048}$/.test(token)) throw new Error('Enter a scoped read-only bearer.');
        if (!paths.trim()) throw new Error('Add an ordered path list.');
        const receipt = await request('/start', {folder:field('folder').value, paths,
          authorized:field('authorized').checked, resume:action==='resume'?target:0}, token);
        target = receipt.id;
        clearInputs();
      } else if (action === 'pause' || action === 'stop') {
        if (action === 'stop' && !confirm('Stop this protected audit permanently? Only paused audits can resume.')) return;
        await request('/control',{id:target,action});
      }
      const list = await request();
      runs = list.runs;
      field('select').replaceChildren(...runs.map(r=>new Option('#'+r.id+' · '+r.created+' · '+r.state, String(r.id))));
      if (runs.some(r=>r.id===target)) field('select').value = String(target);
    } catch(e) {
      field('status').textContent = e.constructor === Error ? e.message : 'Request unavailable. Refresh history before retrying.';
    } finally {
      busy = false; paint();
      if (details.open && runs.some(r=>r.state==='Running')) timer = setTimeout(()=>run(),5000);
    }
  }
  field('select').onchange = paint;
  for (const key of ['start','pause','resume','stop','refresh']) field(key).onclick = ()=>run(key);
  field('export').onclick = () => {
    const r = selected();
    if (!r) return;
    const keys = ['id','total','checked',...Object.keys(summary)];
    if (keys.some(k=>!Number.isSafeInteger(r[k]))) return;
    const text = keys.join(',')+'\r\n'+keys.map(k=>r[k]).join(',')+'\r\n';
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));
    link.download = 'protected-audit-'+r.id+'.csv';
    section.append(link); link.click(); link.remove();
    setTimeout(()=>URL.revokeObjectURL(link.href),1500);
  };
  details.ontoggle = () => {
    if (details.open) run();
    else { clearTimeout(timer); field('token').value = ''; field('authorized').checked = false; }
  };
  window.addEventListener('pagehide',()=>{clearTimeout(timer);clearInputs();});
})();
