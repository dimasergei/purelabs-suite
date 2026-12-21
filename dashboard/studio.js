;(() => {
const host=document.getElementById('studio'),root=host.attachShadow({mode:'open'})
const by=id=>root.getElementById(id), main=id=>document.getElementById(id)
const val=id=>by(id).value.trim(), selected=id=>Array.from(by(id).selectedOptions,o=>o.value)
const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
const option=(text,value)=>new Option(text,value)
root.innerHTML=`<link rel="stylesheet" href="/style.css"><p id="msg" role="status"></p><div id="panel"></div>`
const ui=html=>by('panel').innerHTML=html
async function api(path,body,method=body?'POST':'GET'){
 const res=await fetch('/api/'+path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
 const data=await res.json()
 if(!res.ok)throw Error(Array.isArray(data.detail)?data.detail.map(e=>e.loc.at(-1)+' · '+e.msg).join(', '):data.detail)
 return data
}
const msg=text=>by('msg').textContent=text
function bind(id,fn){
 by(id).onclick=async()=>{
  const b=by(id);b.disabled=true;msg('Working…')
  try{msg(await fn()||'Done')}catch(e){msg(e.message)}
  finally{b.disabled=false}
 }
}
function tick(fn){fn().catch(e=>msg(e.message));setInterval(()=>fn().catch(e=>msg(e.message)),3000)}
function video(){
 ui(`<section><h2>Vertical video · 9:16</h2>
 <p>Add clips or images to data/raw_videos and audio to data/audio. Whisper base runs on this Mac.</p>
 <div class="row"><label>Visual source<select id="source"></select></label><button id="reload">Refresh files</button></div>
 <label>Background music · 10% volume<select id="music"></select></label>
 <label>Soundtrack<select id="audio"></select></label>
 <label>Optional transcript<textarea id="transcript" placeholder="Leave blank for Whisper or use your narration script"></textarea></label>
 <small>Supplied text uses estimated timing. Batch processing uses Whisper.</small>
 <details><summary>Voiceover and lip sync</summary>
 <label>Narration<select id="tts"><option value="edge">Edge TTS</option><option value="local">macOS voice</option><option value="voice_clone">Voice clone · Qwen3-TTS</option></select></label>
 <div id="cloneFields" hidden><label>Voice sample<select id="reference"></select></label>
 <label>Sample transcript<textarea id="referenceText"></textarea></label></div>
 <label>Script<textarea id="script" placeholder="Overrides selected audio"></textarea></label>
 <label>Voice<input id="voice" value="en-US-AriaNeural"></label>
 <small>Only Edge TTS sends your script to Microsoft.</small>
 <label>Lip sync<select id="sync"><option value="">Off</option><option value="cli">Local command</option><option value="remote">Remote GPU · uploads media</option></select></label>
 <label><input id="consent" type="checkbox"> I have permission to use this voice and likeness and authorize the selected processing.</label></details>
 <div class="row"><button id="render" class="go">Compose and caption</button><button id="batch">Batch all videos</button></div>
 <small>Batch uses each clip’s own sound, applies the video adjustments and saves MP4 + SRT files. Track progress in Recent jobs.</small></section>`)
 by('tts').onchange=()=>{
  by('cloneFields').hidden=val('tts')!=='voice_clone'
  by('voice').parentNode.hidden=val('tts')!=='edge'
 }
 async function files(){
  const data=await api('video/files')
  by('source').replaceChildren(...data.sources.map(n=>option(n,n)))
  by('reference').replaceChildren(option('Choose sample',''),...data.audio.filter(n=>/\.(mp3|wav)$/i.test(n)).map(n=>option(n,n)))
  by('music').replaceChildren(option('None',''),...data.audio.map(n=>option(n,n)))
  by('audio').replaceChildren(option('Original clip audio',''),...data.audio.map(n=>option(n,n)))
  return data.sources.length+' visual sources'
 }
 bind('reload',files);files().catch(e=>msg(e.message))
 for(const id of ['render','batch'])bind(id,async()=>{
  const data=await api('video/compose',id==='batch'?{batch:true,music:val('music')}:{music:val('music'),source:val('source'),transcript:val('transcript'),audio:val('audio'),narration:val('script'),voice:val('voice'),mode:val('tts'),reference:val('reference'),reference_text:val('referenceText'),lipsync_avatar:val('sync'),consent:by('consent').checked})
  return data.queued+' queued'
 })
}
function workflows(){
 ui(`<section><h2>Workflow builder</h2>
 <p>Choose a saved browser profile above. Steps run in a new tab. Workflow JSON stores entered text in plain text. Keep passwords out of steps.</p>
 <div class="row"><label>Saved workflow<select id="saved"></select></label><label>Name<input id="name" placeholder="Homepage QA"></label></div>
 <label>Starter workflow<select id="starter"><option value="">Choose template</option><option value="medium">Medium article draft</option><option value="review">Website review</option></select></label>
 <small>Use Mobile Bot for Instagram and TikTok. Review drafts before publishing.</small>
 <div id="canvas" class="flowCanvas" aria-label="Workflow graph"></div>
 <small>Select a node to edit. Drag to reorder, then review step numbers and branches.</small>
 <div class="row" id="columns"></div>
 <div id="steps"></div>
 <div class="row"><button id="add">+ Add step</button><button id="saveFlow">Save workflow</button><button id="json">Export JSON</button></div>
 <label><input id="review" type="checkbox"> I’ve reviewed all steps.</label>
 <button id="runFlow" class="go">Save and run</button><div id="shots" class="row"></div>
 <details><summary>Run on multiple profiles</summary>
 <p>Choose desktop profiles only. Every selected browser runs all CSV rows. Use unique headers and 1–100 complete rows.</p>
 <div class="row"><label>Profiles<select multiple size="4" id="batchProfiles"></select></label>
 <label>Concurrent workers<input type="number" min="1" max="6" id="parallel" value="3"></label></div>
 <button id="runBatch">Save and run batch</button><pre id="batchResult"></pre></details></section>`)
 const actions={if_selector_exists:'If selector exists',retry:'Retry next step',manual_challenge:'Wait for challenge to close',sms_otp:'Wait for manual SMS submission',open:'Open URL',wait:'Wait random seconds',click:'Click selector',type:'Type Spintax text',scroll:'Scroll page',screenshot:'Save screenshot',solve_captcha:'Read test image (local or PureLabs)'}
 let flows=[],dragged,currentField
 function graph(){
  by('review').checked=false
  const canvas=by('canvas')
  canvas.replaceChildren()
  const items=Array.from(by('steps').children)
  items.forEach((item,i)=>{
   const step=item.read(),card=node('div',''),name=node('button',(i+1)+' · '+actions[step.action])
   card.className='flowNode'
   name.draggable=true
   name.ondragstart=()=>dragged=item
   name.ondragend=()=>dragged=null
   name.ondragover=e=>e.preventDefault()
   name.ondrop=e=>{
    e.preventDefault()
    if(!dragged||dragged===item)return
    if(items.indexOf(dragged)<i)item.after(dragged);else item.before(dragged)
   }
   function focus(n){
    const row=items[n]
    if(row){row.scrollIntoView({block:'center'});row.querySelector('select').focus()}
   }
   name.onclick=()=>focus(i)
   card.append(name)
   if(step.action==='if_selector_exists'){
    const jump=node('button','No ↘ '+(step.else_goto_step===items.length+1?'End':step.else_goto_step||'?'))
    jump.className='alt';jump.onclick=()=>focus(step.else_goto_step-1);card.append(jump)
   }else if(step.action==='retry')card.append(node('small','↻ '+step.max_retries+' retries · '+step.backoff_seconds+'s'))
   else if(step.selector||step.value)card.append(node('small',(step.selector||step.value).slice(0,40)))
   canvas.append(card,node('span',step.action==='if_selector_exists'?'Yes →':'→'))
  })
  canvas.append(node('span','End'))
 }
 new MutationObserver(graph).observe(by('steps'),{childList:true})
 by('steps').oninput=graph
 by('steps').onchange=graph
 by('steps').onfocusin=e=>{if(e.target.matches('input:not([type=number])'))currentField=e.target}
 main('dataset').onchange=async()=>{
  by('review').checked=false
  const raw=await main('dataset').files[0]?.text()||''
  const cols=by('columns');cols.replaceChildren()
  if(!raw)return
  cols.append(node('small','Focus a selector or value, then insert a column'))
  const header=raw.replace(/^\uFEFF/,'').split(/\r?\n/)[0]
  for(const key of header.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/).map(s=>s.replace(/^"|"$/g,'').replaceAll('""','"'))){
   const b=node('button','{{'+key+'}}');b.className='alt'
   b.onclick=()=>{
    if(!currentField?.isConnected)return msg('Focus a selector or value first.')
    currentField.setRangeText(b.textContent,currentField.selectionStart,currentField.selectionEnd,'end')
    currentField.focus();graph()
   }
   cols.append(b)
  }
 }
 function batchProfiles(){
  const old=selected('batchProfiles')
  by('batchProfiles').replaceChildren(...Array.from(main('profiles').options,o=>new Option(o.text,o.value,false,old.includes(o.value))))
 }
 new MutationObserver(batchProfiles).observe(main('profiles'),{childList:true})
 batchProfiles()
 function add(s={action:'open',value:'',selector:''}){
  const row=node('div','');row.className='step row'
  const select=node('select',''),selector=node('input',''),value=node('input','')
  const field=(name,n)=>{const label=node('label',name);n.dataset.help=name;label.append(n);row.append(label);return label}
  for(const key in actions)select.add(option(actions[key],key))
  select.value=s.action;selector.value=s.selector;value.value=s.value
  field('Action',select)
  const sel=field('Selector',selector),arg=field('Value',value)
  const number=(name,v,max)=>{
   const input=node('input','');input.type='number';input.min=0;input.max=max;input.value=v;field(name,input);return input
  }
  const jump=number('Else go to step',s.else_goto_step||'',81), retries=number('Max retries',s.max_retries||0,5), delay=number('Backoff seconds',s.backoff_seconds??1,60)
  selector.placeholder='#search'
  function change(reset){
   const k=select.value
   sel.hidden=!['click','type','solve_captcha','if_selector_exists','manual_challenge','sms_otp'].includes(k)
   arg.hidden=!['type','open','scroll','wait'].includes(k)
   jump.parentElement.hidden=k!=='if_selector_exists'
   retries.parentElement.hidden=delay.parentElement.hidden=k!=='retry'
   if(reset&&k==='retry')retries.value=2
   value.placeholder=({open:'https://getpurelabs.com',type:'{Hello|Hi} there',scroll:'600',wait:'2-6'})[k]||''
   if(reset){value.value=({wait:'2-6',scroll:'600'})[k]||'';selector.value=''}
  }
  select.onchange=()=>change(true);change(false)
  for(const [icon,fn] of [['↑',()=>row.previousElementSibling?.before(row)],['↓',()=>row.nextElementSibling?.after(row)],['Remove',()=>row.remove()]]){
   const b=node('button',icon);b.onclick=fn;row.append(b)
  }
  row.read=()=>({else_goto_step:select.value==='if_selector_exists'?+jump.value:null,max_retries:select.value==='retry'?+retries.value:0,backoff_seconds:+delay.value,action:select.value,selector:selector.value,value:value.value})
  by('steps').append(row)
 }
 by('starter').onchange=()=>{
  if(!val('starter'))return
  const medium=val('starter')==='medium'
  by('steps').replaceChildren()
  by('name').value=by('starter').selectedOptions[0].text
  by('review').checked=false
  add({action:'open',value:medium?'https://medium.com/new-story':'https://getpurelabs.com',selector:''})
  add({action:'wait',value:'3-7',selector:''})
  if(medium)add({action:'type',selector:'[contenteditable=true] p:first-of-type',value:'{A guide|An introduction} to …'})
  else add({action:'scroll',value:'600',selector:''})
  add({action:'screenshot',value:'',selector:''})
 }
 const read=()=>({name:val('name'),steps:Array.from(by('steps').children,r=>r.read())})
 async function reload(){
  flows=await api('workflows')
  by('saved').replaceChildren(option('New workflow',''),...flows.map(f=>option(f.name,f.name)))
  by('saved').value=val('name')
 }
 by('saved').onchange=()=>{
  const f=flows.find(x=>x.name===val('saved'))
  by('name').value=f?.name||'';by('steps').replaceChildren()
  if(f)f.steps.forEach(add);else add()
 }
 const save=async()=>{const data=await api('workflows',read());await reload();return data.name}
 by('add').onclick=()=>add()
 bind('saveFlow',async()=>'Saved '+await save())
 bind('json',()=>{
  const a=node('a','');a.href=URL.createObjectURL(new Blob([JSON.stringify(read(),null,2)],{type:'application/json'}))
  a.download='workflow.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
 })
 bind('runBatch',async()=>{
  const profiles=selected('batchProfiles')
  if(!profiles.length||!protonConfirmed()||!by('review').checked)throw Error('Choose profiles, review the workflow and confirm VPN.')
  const results=await api('antidetect/workflows/run-batch',{profiles,name:await save(),concurrency:+val('parallel'),vpn:true,csv_data:await main('dataset').files[0]?.text()||''})
  by('batchResult').textContent=results.map(r=>Array.from(by('batchProfiles').options).find(o=>o.value===r.profile)?.text+' · '+(r.ok?'Complete':(r.status?'HTTP '+r.status+' · ':'')+r.detail)).join('\n')
  return results.filter(r=>r.ok).length+' of '+results.length+' completed'
 })
 bind('runFlow',async()=>{
  const profile=main('profiles').value
  if(!profile||!protonConfirmed()||!by('review').checked)throw Error('Select a profile, review the steps and confirm Proton VPN in the sidebar.')
  by('shots').replaceChildren()
  const result=await api('workflows/run',{profile,csv_data:await main('dataset').files[0]?.text()||'',name:await save(),vpn:protonConfirmed()})
  for(const [i,url] of result.screenshots.entries()){
   const button=node('button','Screenshot '+(i+1))
   button.onclick=async()=>{
    try{
     const response=await fetch(url)
     if(!response.ok)throw Error('Screenshot unavailable')
     const link=node('a','')
     link.href=URL.createObjectURL(await response.blob())
     link.target='_blank'
     link.rel='noopener'
     link.click()
     setTimeout(()=>URL.revokeObjectURL(link.href),60000)
    }catch(error){msg(error.message)}
   }
   by('shots').append(button)
  }
  return result.readings?.length?'Image readings · '+result.readings.join(' / '):'Workflow complete'
 })
 add();reload().catch(e=>msg(e.message))
}
function mobile(){
 ui(`<section><h2>Scheduled profile queue</h2>
 <p>Use the device and platform above. Select secondary profiles in their listed order. Warm-up and outreach use the settings above.</p>
 <div class="row"><label>Android profiles<select multiple id="profiles" size="3"></select></label>
 <label>Task<select id="kind"><option value="warmup">Warm-up</option><option value="outreach">Outreach</option><option value="latest">Like latest unpinned post</option></select></label>
 <label>Local start time · blank for now<input id="when" type="datetime-local"></label></div>
 <div id="latest" hidden><label>Primary username<input id="primary"></label><label>Optional comment<input id="comment"></label></div>
 <label><input type="checkbox" id="cycle" checked> Cycle Airplane Mode on phones or pause for emulator VPN review</label>
 <button class="go" id="queue">Add to queue</button>
 <small>Keep the server running and the phone unlocked. Cancellation stops before the next profile.</small>
 <div class="list" id="jobs"></div></section>`)
 function options(){
  by('profiles').replaceChildren(...Array.from(main('profile').options,o=>option(o.text,o.value)))
 }
 new MutationObserver(options).observe(main('profile'),{childList:true})
 options()
 by('kind').onchange=()=>by('latest').hidden=val('kind')!=='latest'
 async function load(){
  const rows=await api('mobile/queue')
  by('jobs').replaceChildren(...rows.map(r=>{
   const div=node('div',new Date(r.scheduled*1000).toLocaleString()+' · '+(r.dry?'Simulator':r.emulator?r.serial:'USB '+r.serial)+' · '+r.platform+' · '+r.kind+(r.kind==='progressive_warmup'?' · day '+r.day+'/14':'')+' · '+r.profiles.join(' → ')+' · '+r.state)
   div.className='item row'
   if(r.state==='Awaiting VPN'){
    const resume=node('button','VPN reviewed · Resume')
    resume.onclick=async()=>{await api('mobile/queue/'+r.id+'/resume',{});await load()}
    div.append(resume)
   }
   if(['Queued','Running','Awaiting VPN'].includes(r.state)){
    const b=node('button','Cancel')
    b.onclick=async()=>{await api('mobile/queue/'+r.id,null,'DELETE');await load()}
    div.append(b)
   }
   return div
  }))
 }
 bind('queue',async()=>{
  const serial=main('device').value,dry=serial==='SIM',kind=val('kind'),profiles=selected('profiles').map(Number)
  if(!profiles.length)throw Error('Choose Android profiles.')
  if(serial.startsWith('emulator-'))throw Error('Use Simulator or a physical USB phone for social tasks.')
  const target=(kind==='latest'?val('primary'):main('target').value.trim())
  if(!dry&&!confirm('Run '+kind+' on '+serial+' for profiles '+profiles.join(', ')+'? This can interact publicly, send messages or interrupt connectivity.'))return 'Cancelled'
  const task={serial,dry,kind,profiles,platform:main('platform').value,confirm:!dry,cycle:by('cycle').checked,
   scheduled:val('when')?Date.parse(val('when'))/1000:0,comment:val('comment')}
  if(kind==='warmup')Object.assign(task,{duration_minutes:+main('minutes').value,niche:main('niche').value})
  else task.target_username=target||(dry?'demo':'')
  if(kind==='outreach')Object.assign(task,{story:main('story').checked,source:main('source').value,spintax_dm_template:main('template').value,max_actions:+main('count').value})
  await api('mobile/queue',task);await load();return 'Scheduled'
 })
 tick(load)
}
function seo(){
 ui(`<section><h2>Bulk status check</h2>
 <label>Public HTTPS URLs · one per line<textarea id="links" rows="4"></textarea></label>
 <label><input id="proxies" type="checkbox"> Test configured CHECK_PROXIES against the first URL</label>
 <button id="checkLinks">Check URLs</button><pre id="linkResults"></pre></section>
 <section><h2>Domain research</h2>
 <p>Use the keyword and VPN confirmation above. Search for guest posts and directory submissions, or check outbound HTTPS links from a page.</p>
 <div class="row"><label>Page to inspect<input id="page" placeholder="https://getpurelabs.com"></label>
 <label>Result limit<input type="number" id="limit" min="1" max="30" value="8"></label></div>
 <div class="row"><button id="search" class="go">Find opportunities</button><button id="inspect">Check links</button></div>
 <small>404 and 410 indicate broken links. Unresolved .com and .net names get a registry lookup. Confirm availability with a registrar.</small>
 <div class="list" id="domains"></div></section>
 <section><h2>Two-tier campaigns</h2>
 <p>Supports keyword variants like {compare|review}. Uses the keyword, Ollama model and Medium profile above. Choose destinations for each tier.</p>
 <div class="row"><label>Tier 1 · long-form articles<select id="primary" multiple size="4"></select></label>
 <label>Tier 2 · summaries<select id="support" multiple size="4"></select></label></div>
 <button id="plan">Create plan</button>
 <label>Campaign<select id="campaign"></select></label>
 <div id="placements"></div>
 <p>Generate and review Tier 1 in the article editor. Publish to get live links, then repeat for Tier 2. Discovery submits verified-host URLs and pings the configured feed.</p>
 <div class="row"><button class="go" id="generate">Generate ready drafts</button><button id="publish">Publish ready drafts</button><button id="discover">Submit for discovery</button></div></section>`)
 const vpn=()=>{if(!protonConfirmed())throw Error('Confirm Proton VPN in the sidebar first.')}
 bind('checkLinks',async()=>{
  vpn()
  const rows=await api('domains/check',{urls:val('links').split(/\s+/),proxies:by('proxies').checked,vpn:true})
  by('linkResults').textContent=rows.map(r=>r.label+' · '+r.status).join('\n')
  return rows.length+' checked'
 })
 async function domains(){
  const rows=await api('domains')
  by('domains').replaceChildren(...rows.map(r=>{
   const box=node('div','');box.className='item'
   box.append(node('small',r.keyword+' · '+r.kind+' · '+r.status),node('p',r.url))
   return box
  }))
 }
 for(const id of ['inspect','search'])bind(id,async()=>{
  vpn()
  if(id==='inspect'&&!val('page'))throw Error('Enter the page URL.')
  const result=await api('domains',{keyword:main('keyword').value.trim(),vpn:protonConfirmed(),page:id==='inspect'?val('page'):'',limit:+val('limit')})
  await domains();return result.count+' results'
 })
 for(const id of ['primary','support'])
  for(const name of ['Medium','Blogger','Telegraph','WordPress'])by(id).add(option(name,name.toLowerCase()))
 let rows=[]
 function render(){
  const current=rows.find(c=>c.id===+val('campaign'))
  by('placements').replaceChildren()
  for(const p of current?.items||[]){
   const line=node('div','Tier '+p.tier+' · '+p.platform+' · '+(p.url?'Published':p.draft?'Draft #'+p.draft+' · '+p.source+' · '+p.words+' words':p.parent?'Awaiting primary URL or generation':'Planned'))
   line.className='item row'
   if(p.draft){
    const b=node('button','Review')
    b.onclick=async()=>{
     try{
      if(dirty)await save()
      await refresh();await load(p.draft);main('editor').scrollIntoView()
     }catch(e){msg(e.message)}
    }
    line.append(b)
   }
   if(p.url)line.append(node('small',p.url+' · '+p.discovery))
   by('placements').append(line)
  }
 }
 async function reload(key=val('campaign')){
  rows=await api('campaigns')
  by('campaign').replaceChildren(...rows.map(c=>option('#'+c.id+' · '+c.keyword,c.id)))
  if(key)by('campaign').value=key
  render()
 }
 by('campaign').onchange=render
 bind('plan',async()=>{
  const result=await api('campaigns',{keyword:main('keyword').value.trim(),model:main('model').value,primary:selected('primary'),supporting:selected('support')})
  await reload(result.id);return 'Campaign created'
 })
 for(const action of ['generate','publish','discover'])bind(action,async()=>{
  const key=val('campaign')
  if(!key)throw Error('Choose a campaign.')
  if(dirty)await save()
  if(action!=='generate'){
   vpn()
   if(!confirm(action==='publish'?'Publish all ready drafts in campaign #'+key+' publicly?':'Submit eligible links and notify your feed hub?'))return 'Cancelled'
  }
  try{
   const result=await api('campaigns/'+key+'/'+action,{confirm:true,vpn:protonConfirmed(),profile:main('profile').value})
   return result.count+' placements processed'
  }finally{await reload(key);await refresh()}
 })
 Promise.all([reload(),domains()]).catch(e=>msg(e.message))
}
;({index:video,antidetect:workflows,mobile,seo})[host.dataset.page]()
})()

;(() => {
const hints={
 profile_name:'Give this browser a memorable name, like Storefront QA.',
 viewport:'Enter width x height in pixels, for example 1280x800.',
 timezone:'Use a city time zone such as America/Toronto.',
 locale:'Use a language and country code, like en-CA for Canadian English.',
 user_agent:'Leave blank to use the browser’s own identity.',
 notes:'Describe what this profile is for. Leave out passwords.',
 profiles:'Choose the browser you want to open or edit.',
 url:({'/video':'Paste the full link to a clip you have permission to use.',
 '/seo':'Paste the live getpurelabs.com article link before notifying search services.'})[location.pathname]||'Paste a full https:// address or leave blank for a new tab.',
 device:'Choose Simulator to practice or a connected Android phone for live actions.',
 profile:location.pathname==='/seo'?'Choose the browser already signed in to Medium.':'Choose the Android profile that contains your account.',
 platform:location.pathname==='/seo'?'Select where this article should go live.':'Choose the app installed in that Android profile.',
 minutes:'Enter a session length from ⅙ to 60 minutes.',
 niche:'Separate interests with commas, like laboratory research, peptides.',
 source:'Choose followers or people who commented on the first visible post.',
 target:'Enter the public account name, like @example.',
 template:'Write your message. Use {Hi|Hello} to vary the greeting.',
 count:'Set a limit of 1 to 20 people for this run.',
 keyword:'Enter a research question, such as how to read a peptide COA report or GHK-Cu copper peptide stability.',
 sitemap:'Paste the full link to a sitemap.xml file or skip this.',
 low:'Shortest pause between requests, from 3 to 7 seconds.',
 high:'Longest pause in seconds, at least the minimum and up to 7.',
 model:'Choose Automatic for a local model or Offline template for a basic draft.',
 draft:'Select an article to review and edit.',
 title:'Write the headline readers will see.',
 meta:'Summarize the page for search results in one or two sentences.',
 body:'Edit the article here. Start a heading with ## and a space.'
}
const studioHints={
 source:'Select a clip or image from data/raw_videos. Refresh after adding files.',
 audio:'Keep the original sound or choose a track from data/audio.',
 script:'Paste the words to read aloud. Leave empty to keep the soundtrack.',
 voice:'Use the suggested voice or enter an Edge voice name.',
 saved:'Load a saved sequence or choose New workflow.',
 name:'Enter a name so you can reuse these steps.',
 review:'Check the pages and text before running this sequence.',
 Action:'Pick what the browser should do next.',
 Selector:'Paste the page element’s CSS selector, such as #search.',
 Value:'For Open, paste a URL. For Type, enter text. Use seconds like 2-6 for Wait or pixels like 600 for Scroll.',
 profiles:'Hold Command to select multiple Android profiles.',
 kind:'Choose the action to repeat on each selected profile.',
 when:'Choose a local date and time, such as tomorrow at 9 AM, or leave empty to start now.',
 primary:location.pathname==='/mobile'?'Enter the account whose latest post to use.':'Select destinations for full articles. Hold Command for more than one.',
 comment:'Leave empty to like without commenting.',
 cycle:'Temporarily disconnect cellular data between profiles.',
 page:'Paste a full web address to check the links on that page.',
 limit:'Choose how many results to show, from 1 to 30.',
 support:'Select destinations for short summaries. Hold Command for more than one.',
 campaign:'Choose a saved campaign to review its articles and progress.'
}
const examples={
 profile_name:'Storefront QA',viewport:'1280x800',timezone:'America/Toronto',locale:'en-CA',
 user_agent:'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)',notes:'Check the homepage before a launch',
 url:({'/video':'https://example.com/clip.mp4','/seo':'https://getpurelabs.com/blog/peptide-coa'})[location.pathname]||'https://getpurelabs.com/',
 minutes:'5',niche:'laboratory research, peptides',target:'@example',template:'{Hi|Hello}! Thanks for your interest.',count:'3',
 keyword:'BPC-157 vs TB-500 laboratory study design',sitemap:'https://example.com/sitemap.xml',low:'3',high:'7',
 title:'How to read a peptide COA report',meta:'Learn how to check the batch number and purity results on a peptide COA.',
 body:'## GHK-Cu copper peptide stability',script:'Here’s how to read a peptide COA report.',voice:'en-US-AriaNeural',
 name:'Homepage review',primary:'@example',comment:'Thanks for sharing!',page:'https://getpurelabs.com',limit:'8'
}
let seq=0
function guide(container,map){
 for(const field of container.querySelectorAll('input,select,textarea')){
  const text=map[field.id||field.name||field.dataset.help]
  if(!text||field.hasAttribute('aria-describedby'))continue
  const hint=document.createElement('small')
  hint.className='hint'
  hint.id='hint-'+(++seq)
  const example=examples[field.id||field.name]
  if(example && field.matches('input,textarea'))field.placeholder=example
  const description=example && field.matches('input,textarea') && !text.includes(example)
   ? text+' Example: '+example : text
  function updateHint(){
   const option=field.tagName==='SELECT' && Array.from(field.options).find(o=>o.value && !o.disabled)
   hint.textContent=option ? description+' Example: '+option.text : description
   if(field.dataset.help==='Value' && field.placeholder){
    const action=field.closest('.step').querySelector('select').value
    const help={open:'Enter the full page address.',type:'Enter the text to type.',wait:'Enter a range in seconds.',scroll:'Enter the distance in pixels.'}
    hint.textContent=help[action]+' Example: '+field.placeholder
   }
  }
  updateHint()
  if(field.dataset.help==='Value')field.closest('.step').addEventListener('change',updateHint)
  if(field.tagName==='SELECT')new MutationObserver(updateHint).observe(field,{childList:true})
  field.setAttribute('aria-describedby',hint.id)
  if(field.type==='checkbox')field.parentElement.append(hint)
  else field.after(hint)
 }
}
guide(document.querySelector('main'),hints)
const studio=document.getElementById('studio').shadowRoot
guide(studio,studioHints)
const steps=studio.getElementById('steps')
if(steps)new MutationObserver(()=>guide(steps,studioHints)).observe(steps,{childList:true})
})()
