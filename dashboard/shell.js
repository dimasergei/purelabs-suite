;(() => {
const get = id => document.getElementById(id)
// Standalone tool URLs remain usable as focused editors inside the workbenches.
if(window.parent!==window && new URLSearchParams(location.search).get('panel')==='1'){
 document.body.classList.add('inlineTool')
 window.protonConfirmed=()=>parent.protonConfirmed()
 window.fetch=(...args)=>parent.fetch(...args)
 return
}
const owners={'/':'/autopilot','/video':'/studio','/ads':'/studio','/mobile':'/fleet','/antidetect':'/fleet','/seo':'/growth','/outreach':'/growth','/audit':'/growth'}
const active=owners[location.pathname]||location.pathname
const pages = [
 ['/autopilot','Autopilot','M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M16 8l-2.5 5.5L8 16l2.5-5.5z'],
 ['/growth','Growth','M3 18l6-7 4 4 8-10 M14 5h7v7'],
 ['/studio','Studio','M3 5h18v14H3z M10 9l5 3-5 3z'],
 ['/fleet','Fleet','M11 17H2V4h17v4M6 21h5 M14 10h8v11h-8z M17 18h2'],
 ['/settings','Settings','M4 6h16M4 12h16M4 18h16M8 3v6M16 9v6M10 15v6']
]
const icon = i => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${pages[i][2]}"/></svg>`
document.body.insertAdjacentHTML('afterbegin', `<aside>
<a class="brand" href="/autopilot"><svg width="28" height="28" viewBox="15 11 68 68" style="overflow:visible;flex-shrink:0">
  <polygon points="28.5,39 39.5,39 33,58 22,58" fill="#111111"/>
  <polygon points="50,26 61,26 48,64 37,64" fill="#111111"/>
  <polygon points="65,32 76,32 67.1,58 56.1,58" fill="#111111"/>
</svg>PureStudio</a>
<button id="jump" aria-haspopup="dialog">Quick jump <kbd>⌘ K</kbd></button>
<h2>Workspace</h2>
<nav>${pages.map(([path,name],i)=>`<a href="${path}" ${active===path?'aria-current="page"':''}>${icon(i)}${name}</a>`).join('')}</nav>
<div class="health">
<div><strong>System health</strong><button id="healthTest">Check</button></div>
<small id="overviewHealth" role="status" hidden></small>
<div>Server <b id="server">Checking</b></div>
<label>Proton VPN<input type="checkbox" role="switch" id="vpn"></label>
<small id="vpnHelp">Confirm after connecting this Mac.</small>
<div>Android USB <b id="usb">Checking</b></div>
</div></aside>
<dialog aria-label="Quick jump" id="palette">
<input type="search" aria-label="Search workspace" placeholder="Search workspace…" aria-describedby="jumpHelp" autofocus>
<small id="jumpHelp">Type a view name, like Studio, and press Return to open the first match.</small>
<nav aria-label="Search results"></nav>
<p hidden>No matching pages</p>
</dialog>`)
const palette=get('palette'), search=palette.querySelector('input')
const results=palette.querySelector('nav')
results.innerHTML=document.querySelector('aside nav').innerHTML
search.oninput=()=>{
 for(const link of results.children)
  link.hidden=!link.textContent.toLowerCase().includes(search.value.trim().toLowerCase())
 const first=results.querySelector('a:not([hidden])')
 for(const link of results.children)link.classList.toggle('first',link===first)
 palette.querySelector('p').hidden=!!first
}
search.onkeydown=e=>{
 if(e.key==='Enter')results.querySelector('a:not([hidden])')?.click()
}
get('jump').onclick=()=>{
 search.value=''
 search.oninput()
 palette.showModal()
}
document.addEventListener('keydown',e=>{
 if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){
  e.preventDefault()
  if(palette.open)palette.close()
  else get('jump').click()
 }
})
palette.onclick=e=>{if(e.target===palette)palette.close()}

const toggle=get('vpn'), key='purelabs.vpn'
toggle.title=get('vpnHelp').textContent
toggle.setAttribute('aria-describedby','vpnHelp')
function storageWarning(){
 get('vpnHelp').textContent='Storage is unavailable. Confirm the VPN again after navigating.'
}
function restore(){
 try{toggle.checked=localStorage.getItem(key)==='true'}
 catch{toggle.checked=false;storageWarning()}
}
window.protonConfirmed=()=>toggle.checked
restore()
window.addEventListener('storage',restore)
window.addEventListener('pageshow',restore)
toggle.onchange=()=>{
 try{localStorage.setItem(key,String(toggle.checked))}
 catch{storageWarning()}
}
const nativeFetch=window.fetch.bind(window)
window.fetch=(input,init={})=>{
 const url=new URL(input instanceof Request?input.url:input,location.href)
 if(url.origin!==location.origin || !(url.pathname.startsWith('/api/') || url.pathname==='/jobs'))
  return nativeFetch(input,init)
 const headers=new Headers(init.headers ?? (input instanceof Request?input.headers:undefined))
 headers.set('X-Proton-VPN-Active',String(toggle.checked))
 return nativeFetch(input,{...init,headers})
}

async function read(path){
 const response=await fetch(path,{cache:'no-store',signal:AbortSignal.timeout(8000)})
 if(!response.ok)throw Error(path)
 return response.json()
}
function status(id,label,ok){
 get(id).textContent=label
 get(id).classList.toggle('ok',ok)
}

// Keep the requested controls and their dependencies together. The direct
// tool URLs still serve the complete original pages without these filters.
const sections={
 '/seo':{
  intel:'intel', draft:'keyword draft publish recipient logs',
  discovery:'discovery publication', indexQueue:'indexQueue publication',
  recipient:'recipient',bulkPanel:'terms bulkPanel',
  dripCampaign:'keyword draft publish dripCampaign recipient logs',
  studio:'keyword draft publish recipient studio logs'
 },
 '/antidetect':{
  creator:'creator profiles',launch:'profiles',cookieFormat:'profiles',sample:'sample',
  logs:'logs',dataset:'profiles dataset studio',studio:'profiles dataset studio'
 },
 '/mobile':{
  studio:'device minutes studio',target:'device target',progressive:'device minutes',
  clip:'device clip postResult',logs:'logs'
 },
 '/outreach':{
  urls:'urls filter prospect exportCSV',listing:'listing',
  filter:'filter prospect exportCSV',monitor:'filter prospect exportCSV'
 },
 '/video':{
  url:'url jobs',studio:'studio jobs',timeline:'timeline jobs',jobs:'jobs'
 },
 '/ads':{
  collection:'count narrow collection empty',spyder:'capture spyder count narrow collection empty'
 }
}
function focusTool(doc,path,id){
 const keys=sections[path]?.[id]
 const main=doc.querySelector('main')
 const keep=new Set()
 if(keys){
  for(const key of keys.split(' ')){
   let node=doc.getElementById(key)
   while(node&&node.parentElement!==main)node=node.parentElement
   if(node)keep.add(node)
  }
  if(path==='/video'){
   keep.add(doc.getElementById('jobs').previousElementSibling)
   if(id==='studio')keep.add(main.querySelector(':scope>details'))
  }
 }
 for(const child of main.children){
  if(!child.matches('script,template,style,#notice,#error')){
   child.classList.toggle('outsideTool',keep.size>0&&!keep.has(child))
  }
 }
}
// One reusable editor, independent of the active view's in-progress form state.
let editor
window.openTool=(path,anchor='')=>{
 if(owners[path]!==active||path==='/')return
 const main=document.querySelector('main')
 if(!editor){
  editor=document.createElement('div')
  editor.className='toolEditor'
  editor.innerHTML='<div><strong></strong><button type="button">Done</button></div><iframe></iframe>'
  main.append(editor)
  editor.querySelector('button').onclick=()=>{
   const home=editor.opener
   editor.remove()
   editor=null
   home?.focus()
   window.dispatchEvent(new Event('toolclosed'))
  }
 }
 const frame=editor.querySelector('iframe')
 const title={'/seo':'SEO tools','/audit':'Crawl report','/outreach':'Outreach workspace','/ads':'Swipe file','/video':'Video Factory','/mobile':'Device controls','/antidetect':'Browser tools'}[path]
 editor.querySelector('strong').textContent=frame.title=title
 if(!editor.contains(document.activeElement))editor.opener=document.activeElement
 function reveal(){
  const doc=frame.contentDocument
  if(!doc||!editor)return
  const el=doc.getElementById(anchor.replace(/^#/,''))||doc.getElementById('studio')?.shadowRoot?.getElementById(anchor.replace(/^#/,''))||doc.querySelector('main')
  if(!el)return
  focusTool(doc,path,anchor.slice(1))
  for(let n=el;n;n=n.parentElement)if(n.tagName==='DETAILS')n.open=true
  frame.contentWindow.scrollTo(0,Math.max(0,el.getBoundingClientRect().top+frame.contentWindow.scrollY-28))
  editor.scrollIntoView({block:'start'})
 }
 const newCut=path==='/video'&&anchor==='#timeline'&&sessionStorage.getItem('pure.remix')
 if(!newCut&&frame.dataset.path===path&&frame.contentWindow.location.pathname===path)reveal()
 else{
  frame.dataset.path=path
  frame.onload=reveal
  frame.src=path+'?panel=1'+(newCut?'&edit='+Date.now():'')+(anchor.startsWith('#')?anchor:'')
 }
}
get('healthTest').onclick=async()=>{
 get('overviewHealth').hidden=false
 const output=get('overviewHealth'),btn=get('healthTest')
 btn.disabled=true;output.textContent='Checking local services…'
 const names=['Ollama','ADB','Playwright','Camoufox']
 const rows=await Promise.all(names.map(async name=>{
  try{
   const r=await fetch('/api/settings/test/'+name.toLowerCase(),{method:'POST'})
   return name+((await r.json()).ok?' ✓':' unavailable')
  }catch{return name+' offline'}
 }))
 output.textContent=rows.join(' · ')
 btn.disabled=false
}
async function monitor(){
 await Promise.all([
  read('/api/mobile/devices').then(()=>status('server','Online',true),()=>status('server','Offline',false)),
  read('/api/mobile/devices?dry=false').then(rows=>{
   const ready=rows.some(row=>row.state==='device')
   status('usb',ready?'Connected':rows.length?'Not ready':'Disconnected',ready)
  },()=>status('usb','Unavailable',false))
 ])
 setTimeout(monitor,15000)
}
monitor()
const sources=[
 ['/jobs',rows=>rows.map(r=>[1,'Video · '+r.status,r.file||r.log?.trim().split('\n').pop()||'Processing clip',r.status==='Ready'?'/videos/'+r.id:null])],
 ['/api/mobile/logs',data=>data.events.map(r=>[2,r.mode+' · '+r.task,r.message,null,r.at])],
 ['/api/antidetect/logs',rows=>rows.map(r=>[3,r.profile_name,r.message,null,r.at])],
 ['/api/seo/state',data=>data.publications.map(r=>[4,'Published · '+r.platform,r.url,r.url])]
]
let groups=[], errors=0, filter=0
async function activity(){
 const results=await Promise.allSettled(sources.map(([path,format])=>read(path).then(format)))
 groups=results.map(r=>r.value||[])
 errors=results.filter(r=>r.status==='rejected').length
 status('sync',errors?errors+' sources unavailable':'Live',!errors)
 renderFeed()
 setTimeout(activity,7000)
}
function renderFeed(){
 const items=document.createDocumentFragment()
 for(let i=0;i<(filter?16:4);i++)for(const group of groups){
  if(!group[i] || (filter && group[i][0]!==filter))continue
  const [type,title,detail,url,at]=group[i]
  const row=document.createElement('tr')
  row.dataset.source=type
  row.innerHTML='<td>'+icon([0,2,3,3,1][type])+['','Video','Mobile','Browser','SEO'][type]+'</td><td><strong></strong></td><td><span></span></td><td><small></small></td>'
  row.querySelector('strong').textContent=title
  row.querySelector('small').textContent=at?new Date(at.replace(' ','T')+'Z').toLocaleString():'—'
  const content=row.querySelector('span')
  if(url && /^(https?:\/\/|\/videos\/)/i.test(url)){
   const link=document.createElement('a')
   link.href=url
   link.textContent=detail
   content.append(link)
  }else content.textContent=detail
  items.append(row)
 }
 const feed=get('feed')
 if(!items.childNodes.length){
  const cell=items.appendChild(document.createElement('tr')).insertCell()
  cell.colSpan=4
  cell.textContent=errors?'Activity unavailable. Retrying…':filter?'No recent activity for this tool.':'No activity yet. Open Video Factory to process your first clip.'
 }
 const unchanged=feed.childNodes.length===items.childNodes.length &&
  Array.from(feed.childNodes).every((child,i)=>child.isEqualNode(items.childNodes[i]))
 if(!unchanged)feed.replaceChildren(items)
}
if(get('feed')){
 const buttons=[...get('filters').children]
 buttons.forEach((button,i)=>{
  button.setAttribute('aria-pressed',String(i===filter))
  button.onclick=()=>{
   buttons[filter].setAttribute('aria-pressed','false')
   filter=i
   button.setAttribute('aria-pressed','true')
   renderFeed()
  }
 })
 activity()
}
})()
