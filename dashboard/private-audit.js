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
      <p>Check approved HTML paths on getpurelabs.com in batches of up to 50,000. Each URL is checked anonymously first.
      The audit follows robots.txt and never follows redirects.</p>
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
      <div data-field="batches" hidden>
        <label>Batch to check<select data-field="batch"></select></label>
        <small>Each batch has its own counts and checkpoint. Select the same file and batch when resuming.</small>
      </div>
      <div class="row">
        <label>Document access<select data-field="mode">
          <option value="bearer">Read-only bearer</option>
          <option value="browser">Sign in on this Mac</option>
        </select></label>
        <label data-field="bearerInput">Read-only bearer<input type="password" data-field="token" autocomplete="new-password"
          maxlength="2048" spellcheck="false" placeholder="Scoped document token"></label>
        <label data-field="readerInput" hidden>Reader login inside this folder<select data-field="login">
          <option value="">Select a login path</option>
        </select></label>
        <label><input type="checkbox" data-field="authorized" autocomplete="off"> I control this folder
          and have read-only access limited to these documents.</label>
      </div>
      <small data-field="bearerHelp">Only a 401 or 403 Bearer challenge receives a token. Use a dedicated site-issued bearer.</small>
      <small data-field="readerHelp" hidden>Use a document reader account. On the first eligible challenge, sign in within
      three minutes in the temporary Chromium window. Requires one HTML form that posts to the selected path and sets
      a session cookie. JavaScript logins, external providers and multistep flows are unsupported. The window closes
      after submission. The session ends when the run pauses, stops or finishes.</small>
      <small>Never paste cookies, passwords or administrator keys here. The Mac saves aggregate counts and a
      fingerprint of the ordered list. Resume with the same list and folder plus fresh reader access.</small>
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
    redirects:'Redirects', http_errors:'HTTP errors', unreadable:'Unreadable', unsupported_auth:'Unsupported sign-in',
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
  function accessMode() {
    const browser = field('mode').value === 'browser';
    field('readerInput').hidden = field('readerHelp').hidden = !browser;
    field('bearerInput').hidden = field('bearerHelp').hidden = browser;
    field('token').value = '';
    field('authorized').checked = false;
    const folder = field('folder').value;
    field('login').replaceChildren(new Option('Select a login path', ''),
      ...['login','login/','signin','signin/','sign-in','sign-in/'].map(path=>new Option(folder+path,folder+path)));
  }
  field('mode').onchange = field('folder').oninput = accessMode;
  accessMode();
  function resetBatches() {
    field('batches').hidden = true;
    field('batch').replaceChildren();
  }
  field('file').onchange = field('paths').oninput = resetBatches;
  function selectedBatch(text) {
    const entries = [...new Set(text.split('\n').map(s=>s.trim()).filter(Boolean)
      .map(s=>s.replace(/^https:\/\/getpurelabs\.com\//,'/')))];
    if (!entries.length) throw new Error('Add an ordered path list.');
    const chunks = [];
    let bytes = 0;
    const encoder = new TextEncoder();
    for (const path of entries) {
      const size = encoder.encode(path).length+1;
      if (!chunks.length || chunks.at(-1).length === 50000 || bytes+size > 15*1024*1024) {
        chunks.push([]); bytes = 0;
      }
      chunks.at(-1).push(path); bytes += size;
    }
    if (chunks.length === 1) return chunks[0].join('\n');
    if (field('batches').hidden) {
      field('batch').replaceChildren(new Option('Choose a batch',''),
        ...chunks.map((batch,i)=>new Option('Batch '+(i+1)+' of '+chunks.length+' · '+batch.length+' paths',String(i))));
      field('batches').hidden = false;
    }
    const batch = chunks[field('batch').value];
    if (!batch) throw new Error('Choose one batch from the list, then start or resume it.');
    return batch.join('\n');
  }
  function clearInputs() {
    field('token').value = field('paths').value = field('file').value = '';
    field('authorized').checked = false;
    resetBatches();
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
        if (file && file.size > 64*1024*1024) throw new Error('Use a file under 64 MiB.');
        const paths = selectedBatch(file ? await file.text() : field('paths').value);
        const browser = field('mode').value === 'browser';
        const token = browser ? '' : field('token').value;
        field('token').value = '';
        if (browser && !field('login').value) throw new Error('Choose the document reader login path.');
        if (!browser && !/^[A-Za-z0-9._~-]{16,2048}$/.test(token)) throw new Error('Enter a scoped read-only bearer.');
        const receipt = await request('/start', {folder:field('folder').value, paths,
          ...(browser ? {login:field('login').value} : {}),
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
