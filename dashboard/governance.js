;(() => {
  'use strict'
  // Discard incoming fragments and queries. Navigation is a user choice below.
  history.replaceState(null,'','/governance')
  const root=document.querySelector('main')
  const css=document.createElement('style')
  css.textContent=`
    *{box-sizing:border-box}body{margin:0;background:#f5f7fa;color:#172338;font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
    main{width:min(1080px,100%);margin:auto;padding:32px 28px 60px}
    h1,h2,p{margin:0}h1{font-size:30px;letter-spacing:-.85px}h2{font-size:18px;letter-spacing:-.35px}
    .hint,small{color:#53667f}.word{font-weight:700;color:#243f68}small{font-size:13px}
    .row,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.between{justify-content:space-between}
    nav{margin-top:24px;gap:2px;border-bottom:1px solid #d5dfef}nav button{background:transparent;border-radius:0;border:0;border-bottom:3px solid transparent;padding:10px 16px}
    nav button[aria-pressed=true]{border-color:#2768c9;color:#095aba}header{margin-bottom:22px}
    section,article{margin-top:16px;background:#fff;border:1px solid #dbe3ed;border-radius:13px;padding:22px}
    a{text-decoration:none;color:#0059b9}button,select,input{font:inherit;color:inherit;background:white;border:1px solid #bccadd;border-radius:7px;padding:7px 12px;max-width:100%}
    .destinations{gap:8px;margin:16px 0}.destinations a{background:#fff;border:1px solid #ccdaef;border-radius:7px;padding:8px 13px;font-weight:550}.destinations a:hover{background:#edf5ff;border-color:#94bbe9}
    button{cursor:pointer;font-weight:550;white-space:nowrap}button:hover{background:#eff5fe}button:disabled{opacity:.6;cursor:default}
    input{padding:9px 12px;min-width:0}button.primary{background:#1160c5;border-color:#1160c5;color:white}button.primary:hover{background:#084a9b}
    .stack{display:grid;gap:14px;min-width:0}.signin{max-width:425px;margin:7vh auto 0;padding:26px}
    .signin label{display:grid;font-weight:600;gap:6px}.signin input{font-weight:400}
    .scroll{overflow:auto;margin:15px -22px -22px;border-radius:0 0 13px 13px;max-height:56vh}table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
    th,td{border-top:1px solid #e1e8f1;padding:12px 22px;text-align:left;white-space:nowrap}th{position:sticky;top:0;background:#f8fafd;color:#4f637e;font-weight:550}
    td:first-child{font-weight:560}td button,td select{padding:5px 9px;font-size:13px}
    code{display:block;white-space:pre-wrap;overflow-wrap:anywhere;background:#edf1fa;color:#1a395d;padding:12px;border-radius:7px}
    .badge{border-radius:5px;padding:3px 8px;background:#edf2fa;color:#2e486d;font-size:13px}.on{background:#dbf4e7;color:#095637}.off{color:#99242c;background:#feedef}
    .metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin-top:8px}.metrics article{margin-top:0;padding:15px 20px}
    strong{display:block;font-size:23px;line-height:1.4;overflow-wrap:anywhere;letter-spacing:-.35px}
    details{margin-top:16px}summary{cursor:pointer;color:#1953a5;font-weight:600}details .stack{margin-top:12px}
    [role=status]:not(:empty){margin-top:18px;padding:10px 14px;border-radius:7px;background:#def3eb;color:#124c34}
    [role=status].error:not(:empty){background:#feecec;color:#962127}
    :focus-visible{outline:2px solid #2367c5;outline-offset:2px}
    @media(max-width:640px){main{padding:18px 14px}h1{font-size:25px}section{padding:15px}.scroll{margin:11px -15px -15px}td,th{padding:10px 12px}nav button{padding:8px}.signin{padding:18px}}
  `
  document.head.append(css)
  const el=(tag,text,cls)=>{
    const node=document.createElement(tag)
    if(text!==undefined) node.textContent=text
    if(cls) node.className=cls
    return node
  }
  const wrap=(tag,cls,...children)=>{const node=el(tag,undefined,cls);node.append(...children);return node}
  const btn=(label,action,cls)=>{const b=el('button',label,cls);b.type='button';b.onclick=action;return b}
  const link=(label,path)=>{const a=el('a',label);a.href=path;return a}
  function dashboards(){
    const shortcuts=wrap('div','row destinations',
      link('SEO Intelligence','/intelligence'),link('Site audit','/audit'),
      link('Web graph','/intelligence#open_graph'),link('Site structure','/intelligence#graph'),
      link('AI markets','/intelligence#market_answers'),link('JavaScript rendering','/intelligence#render_delta'))
    shortcuts.setAttribute('role','navigation')
    shortcuts.setAttribute('aria-label','Open a dashboard')
    return shortcuts
  }
  const stamp=v=>v?new Date(v*1000).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'}):'—'
  const notice=el('div');notice.setAttribute('role','status')
  const note=(s,error=false)=>{notice.className=error?'error':'';notice.textContent=s}
  const title=wrap('header','row between',el('span','PureStudio  /  Administration','word'))
  const page=el('div')
  root.replaceChildren(title,notice,page)
  let active='People', generation=0, expiry, busy=false, singleSignOn=false, workspace=''
  async function call(path='',data){
    const r=await fetch('/api/governance'+path,{cache:'no-store',credentials:'same-origin',
      ...(data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})})
    const output=await r.json()
    if(!r.ok) throw Error(typeof output.detail==='string'?output.detail:'Could not complete this request.')
    return output
  }
  async function update(path,data,success){
    if(busy)return
    busy=true
    note('')
    try{
      await call(path,data)
      await load()
      note(success)
    }catch(e){note(e.message,true)}
    finally{busy=false}
  }
  function explain(enabled){
    const box=el('details');box.open=!enabled
    const command='./venv/bin/python -m '+(workspace?'dashboard.workspace team '+workspace+' ':'dashboard.governance ')
    box.append(el('summary',enabled?'Add a member or reset a password':'Start with the local owner'),
      wrap('div','stack',
        el('p','Run these commands in Terminal from the purelabs-suite folder. Enter each passphrase at the hidden prompts. The Mac account controls local passwords and directory setup.'),
        ...(!enabled?[el('code',command+'setup owner')]:[]),
        el('p','Replace alex with a local username. Choose analyst, reviewer or admin.'),
        el('code',command+'add alex analyst'),el('p','A password reset closes every session for that user.'),
        el('code',command+'reset alex')))
    return box
  }
  function roles(result){
    const panel=wrap('section','stack',el('h2','Permissions'),
      el('p','Analyst · Read SEO reports, compare results and export saved reports.'),
      el('p','Reviewer · Also update local SEO tasks, publisher records and backlink decisions.'),
      el('p','Admin · Also manage analysts and reviewers, import SEO data and schedule reports.'),
      el('p','Owner · Full local access including credentials, connected services, automation and protected crawls.'),
      el('small','These controls govern dashboard requests. People with access to the underlying Mac account or files remain trusted.'))
    if(!result?.identity)return panel
    const {identity,permissions}=result
    for(const key of identity.denied)panel.append(el('small','Restricted for you · '+permissions[key]))
    if(identity.role!=='owner')return panel
    panel.append(el('h2','Member restrictions'),
      el('p','Check permissions to block for this member, even after a role change. Saving closes their active sessions.','hint'))
    for(const member of result.members){
      if(member.role==='owner')continue
      const box=el('details'), choices=wrap('div','stack'), fields=[]
      box.append(el('summary',member.name+' · '+member.role+' · '+member.denied.length+' blocked'),choices)
      for(const [key,label] of Object.entries(permissions)){
        const check=el('input')
        check.type='checkbox';check.value=key;check.checked=member.denied.includes(key)
        fields.push(check)
        choices.append(wrap('label','row',check,'Block · '+label))
      }
      choices.append(wrap('div','row',btn('Save restrictions',()=>update('/policy',{
        name:member.name,denied:fields.filter(c=>c.checked).map(c=>c.value).join(',')
      },'Saved restrictions for '+member.name+' and closed their sessions.'),'primary')))
      panel.append(box)
    }
    return panel
  }
  function directory(result){
    const services=result.services
    return wrap('section','stack',el('h2','Identity services'),
      el('p','OpenID Connect · '+(services.includes('oidc')?'Configured':'Off')),
      el('p','SCIM Users · '+(services.includes('scim')?'Configured':'Off')),
      el('p','Manage the issuer, account links and provisioning credential from Terminal. The owner always uses a local password. See TEAM.md for setup and recovery.','hint'),
      grid(['Member','Source','Single sign-on','Directory access'],result.members.map(r=>[
        r.name,r.directory_active===null?'Local':'SCIM',r.role==='owner'?'Local only':r.linked?'Linked':'Unlinked',
        r.directory_active===null?'—':r.directory_active?'Active':'Suspended'])))
  }
  function signin(){
    const form=wrap('form','stack'), name=el('input'), pass=el('input')
    form.method='post'
    name.autocomplete='username';name.required=true;name.maxLength=40;name.spellcheck=false;name.autocapitalize='none'
    pass.type='password';pass.autocomplete='current-password';pass.required=true;pass.maxLength=256
    const submit=el('button','Sign in','primary');submit.type='submit'
    form.append(wrap('label','','Username',name),wrap('label','','Passphrase',pass),submit)
    form.onsubmit=async e=>{
      e.preventDefault()
      const attempt={name:name.value.trim(),password:pass.value}
      pass.value='';submit.disabled=true
      await update('/login',attempt,'Signed in. Choose a dashboard or manage access below.')
      submit.disabled=false
    }
    page.append(wrap('section','signin stack',el('h1','Sign in to PureStudio'),el('p','Use a local account for this Mac.','hint'),form))
    if(singleSignOn)form.append(link('Sign in with OpenID Connect','/api/governance/oidc/start'))
    name.focus()
  }
  function grid(columns,rows){
    const table=el('table'),head=table.createTHead().insertRow(),body=table.createTBody()
    for(const c of columns){const h=el('th',c);h.scope='col';head.append(h)}
    for(const row of rows){
      const tr=body.insertRow()
      for(const c of row)tr.insertCell().append(c??'—')
    }
    if(!rows.length){const cell=body.insertRow().insertCell();cell.colSpan=columns.length;cell.textContent='No matching entries.'}
    return wrap('div','scroll',table)
  }
  function people(result){
    const self=result.identity
    const rows=result.members.map(r=>{
      const can=r.name!==self.name&&r.role!=='owner'&&(self.role==='owner'||r.role!=='admin')
      const role=el('select');role.setAttribute('aria-label','Role for '+r.name)
      for(const option of ['analyst','reviewer',...(self.role==='owner'&&r.directory_active===null?['admin']:[])]) role.add(new Option(option,option))
      role.value=r.role
      const action=(enabled,value)=>update('/member',{name:r.name,role:value,enabled:enabled?'yes':'no'},'Updated '+r.name+' and closed their sessions.')
      const save=btn('Save role',()=>action(r.enabled,role.value),'primary')
      save.disabled=true
      role.onchange=()=>{save.disabled=role.value===r.role}
      const toggle=btn(r.enabled?'Disable':'Enable',()=>action(!r.enabled,r.role))
      return [r.name,can?role:r.role,el('span',!r.enabled?'Disabled':r.directory_active===0?'Directory suspended':r.directory_active===1&&!r.linked?'Needs SSO link':'Enabled',
        r.enabled&&r.directory_active!==0&&(r.directory_active===null||r.linked)?'badge on':'badge off'),stamp(r.last_login),
        can?wrap('div','row',save,toggle):r.name===self.name?'This account':'Managed by owner']
    })
    return wrap('section','',el('h2','People'),el('p','Changing a role or disabling a member closes their local sessions.','hint'),
      grid(['Member','Role','Access','Last sign-in','Actions'],rows))
  }
  function sessions(result){
    const rows=result.sessions.map(r=>[r.name,stamp(r.created),stamp(r.seen),stamp(r.expires),
      r.id===result.identity.id?el('span','Current session','badge on'):btn('Revoke',()=>update('/revoke',{id:String(r.id)},'Session revoked.'))])
    return wrap('section','',el('h2','Sessions'),el('p','Access expires after 30 minutes of inactivity or 12 hours overall. Background refreshes cannot extend a session.','hint'),
      grid(['Member','Signed in','Last active','Expires','Access'],rows))
  }
  function events(result){
    const search=el('input'), slot=el('div')
    search.type='search';search.placeholder='Filter activity';search.setAttribute('aria-label','Filter activity')
    function draw(){
      const term=search.value.toLowerCase().trim()
      const rows=result.events.filter(r=>[r.actor,r.action,r.subject,r.status].join(' ').toLowerCase().includes(term))
      slot.replaceChildren(grid(['When','Account','Action','Subject','Status'],rows.map(r=>[
        stamp(r.at),r.actor,r.action,r.subject||'—',el('span',r.status,r.status>=400?'badge off':'badge on')])))
    }
    search.oninput=draw;draw()
    const tools=wrap('div','row between',el('h2','Access log'),search)
    if(result.identity.role==='owner')tools.append(link('Verify and download retained events','/api/governance/audit.json'))
    return wrap('section','',tools,
      el('p','Latest 250 sign-in, access and action events. Times use this browser’s time zone.','hint'),slot)
  }
  function draw(result){
    page.replaceChildren()
    workspace=result.workspace||''
    singleSignOn=Boolean(result.sso)
    title.replaceChildren(el('span','PureStudio  /  Administration'+(workspace?'  /  '+workspace:''),'word'))
    if(!result.enabled){
      title.append(link('SEO Intelligence →','/intelligence'))
      page.append(el('h1','Team access'),wrap('section','stack',el('h2','Single-user mode'),
        el('p','This dashboard currently trusts the local Mac. Create the owner account to require sign-in for data and operations. The server stays on this Mac.'),explain(false),
        wrap('div','row',btn('Check setup',load,'primary'))),roles())
      return
    }
    const who=result.identity
    if(!who)return signin()
    title.append(wrap('div','row',btn('Refresh',load),btn('Sign out',()=>update('/logout',{},'Signed out.'))))
    page.append(wrap('div','row between',el('h1','Team access'),el('span',who.name+' · '+who.role,'badge on')),dashboards())
    const tiles=wrap('div','metrics')
    const metric=(label,v)=>tiles.append(wrap('article','',el('small',label),el('strong',v)))
    if(result.members)metric('Enabled members',result.members.filter(r=>r.enabled&&r.directory_active!==0&&(r.directory_active===null||r.linked)).length+' / '+result.members.length)
    metric('Visible sessions',result.sessions.length);metric('Session expires',stamp(who.expires))
    const tabs=el('nav'), panel=el('div')
    const views=result.members?{'People':people,'Sessions':sessions,'Access log':events,'Permissions':roles}:{'Sessions':sessions,'Permissions':roles}
    if(result.services)views['Identity services']=directory
    if(!Object.hasOwn(views,active))active='Sessions'
    function show(){
      for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.textContent===active))
      panel.replaceChildren(views[active](result))
    }
    for(const key of Object.keys(views))tabs.append(btn(key,()=>{active=key;show()}))
    page.append(tiles,tabs,panel);show()
    if(who.role==='owner')page.append(explain(true))
    expiry=setTimeout(load,Math.max(2000,who.expires*1000-Date.now()+1500))
  }
  async function load(){
    const id=++generation
    clearTimeout(expiry)
    note('')
    try{const data=await call();if(id===generation)draw(data)}
    catch(e){if(id===generation){page.replaceChildren(btn('Retry',load));note(e.message,true)}}
  }
  window.addEventListener('pageshow',e=>{if(e.persisted)load()})
  window.addEventListener('pagehide',()=>{generation++;clearTimeout(expiry);page.replaceChildren()})
  load()
})()
