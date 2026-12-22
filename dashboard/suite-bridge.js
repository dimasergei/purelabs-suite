// This page stays local. Give a private MessagePort to just the chosen Admin
// Studio tab, never a token, network listener, general proxy or shell command.
(() => {
  'use strict';
  const admin = 'https://getpurelabs.com';
  const protocol = 'pure-suite.v1';
  const actions = new Set(['status','analyze','leads','audit','discover','grow',
    'lab','model_panel','inbox','portfolio_watch','references','verification','render_delta','journal','open_graph','public_rank','archive_index','provider_index','market_answers','paired_google','local_answers',
    'tasks','priorities','pulse','competitive','portfolio','traffic','forecast','keywords',
    'magic','writing','rankings','share','briefs','web_index','explorer','backlink_audit',
    'links','coverage','history','sources','publishers','register','activity','graph',
    'comparison','release','quality','extraction','logs','prompts','perception','ai',
    'voice','social','maps','analytics','console','experiments','delivery'
  ]);
  const button = document.getElementById('pairStudio');
  const status = document.getElementById('pairStatus');
  if (!button || !status || window !== window.top) return;
  let peer, port, busy = false, timer, confirming = false;
  const fromAdmin = location.hash === '#connect' && window.opener;
  const show = text => { status.hidden = false; status.textContent = text; };
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.textContent = 'Cancel';
  cancel.hidden = true;
  button.after(cancel);
  const resetConfirmation = () => {
    confirming = false;
    cancel.hidden = true;
    button.textContent = 'Connect Admin Studio';
  };
  cancel.addEventListener('click', () => {
    resetConfirmation();
    show('Connection cancelled. No commands have run.');
    button.focus();
  });
  function disconnect() {
    clearTimeout(timer);
    if (port) { port.postMessage({type:'closed'}); port.close(); }
    port = null; peer = null;
    resetConfirmation();
    show('Disconnected. No pending command will be replayed.');
  }
  async function command(channel, data) {
    const inspection = data?.type === 'google-inspection-v1';
    const transfer = inspection || data?.type === 'google-history-v1';
    if (port !== channel || !data || (!transfer && (!actions.has(data.action) || data.type !== 'command')) ||
        typeof data.id !== 'string' || !/^[a-f0-9-]{36}$/.test(data.id)) return;
    const reply = (message, ok) => {
      if (channel === port) channel.postMessage({type:'result', id:data.id, message, ok});
    };
    if (busy) return reply('A local check is still running.', false);
    if (transfer && (!data.report || typeof data.report !== 'object' || Array.isArray(data.report) ||
        Object.keys(data).some(key=>!['report','id','type'].includes(key)))) return reply('Invalid Google transfer.',false);
    const network = !transfer && ['audit','discover','grow'].includes(data.action);
    const vpn = network && window.protonConfirmed?.() === true;
    if (network && !vpn) return reply('Confirm Proton VPN in the local sidebar first.', false);
    busy = true;
    try {
      const res = await fetch(inspection?'/api/intelligence/inspections/import':transfer?'/api/intelligence/paired_google':'/api/intelligence/command', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify(transfer?data.report:{action:data.action, vpn}), signal:AbortSignal.timeout(30000)
      });
      const body = await res.json();
      const message = res.ok ? body.message : typeof body.detail === 'string' ? body.detail : 'The command was refused.';
      reply(message, res.ok);
      if (port === channel) {
        show('Admin Studio · '+(transfer?'Google history':data.action)+' · '+(res.ok?'Response sent':'Check needed'));
        if ((network || transfer) && res.ok) void window.refreshIntelligence?.();
      }
    } catch { reply('Response unavailable. Check Autopilot before retrying.',false); }
    finally { busy = false; }
  }
  function pair() {
    if (!peer || peer.closed) return disconnect();
    const channel = new MessageChannel();
    port = channel.port1;
    port.onmessage = event => {
      if (port !== channel.port1) return;
      if (event.data?.type === 'closed') return disconnect();
      if (event.data?.type === 'connected') {
        clearTimeout(timer);
        show('Connected to Admin Studio in this browser. Keep both tabs open.');
      } else void command(channel.port1, event.data);
    };
    peer.postMessage({protocol,type:'offer',features:['google-history-v1','google-inspection-v1'],actions:Array.from(actions)}, admin, [channel.port2]);
  }
  window.addEventListener('message', event => {
    if (!peer || port || event.origin !== admin || event.source !== peer ||
        event.data?.protocol !== protocol || event.data?.type !== 'ready') return;
    pair();
  });
  button.addEventListener('click', () => {
    if (peer || port) return disconnect();
    if (!confirming) {
      confirming = true;
      button.textContent = 'Allow this session';
      cancel.hidden = false;
      show('Allow Admin Studio at getpurelabs.com to read SEO summaries, run public getpurelabs.com audits, request due link checks and save Google checks and filtered performance reports from this owner session to this Mac while paired? It cannot publish or send mail.');
      return;
    }
    resetConfirmation();
    peer = fromAdmin || window.open(admin+'/admin-studio.html#suite-connect','_blank');
    if (!peer || peer.closed) { peer = null; show('Open Admin Studio and enter /suite connect.'); return; }
    button.textContent = 'Disconnect Admin Studio';
    show('Waiting for the signed-in Admin Studio tab…');
    timer = setTimeout(() => { disconnect(); show('No authenticated response. Reconnect from Admin Studio.'); }, 120000);
    if (fromAdmin) pair();
  });
  if (fromAdmin) show('Select Connect Admin Studio to approve this tab. No commands have run.');
  window.addEventListener('pagehide', disconnect);
})();
