;(() => {
const get = id => document.getElementById(id)
const pages = [
 ['/', 'Command Center','M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z'],
 ['/video','1. Video Factory','M3 5h18v14H3z M10 9l5 3-5 3z'],
 ['/mobile','2. Mobile Bot','M6 2h12v20H6z M11 18h2'],
 ['/antidetect','3. Browser Profiles','M2 4h20v16H2z M2 9h20 M6 6.5h1'],
 ['/seo','4. SEO &amp; Traffic','M3 20V4 M3 20h18 M7 15l5-6 3 3 6-8 M16 4h5v5'],
 ['/audit','5. Site Audit','M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M16 16l6 6 M6 10l3 3 5-6'],
 ['/outreach','6. Outreach','M3 5h18v14H3z M3 6l9 7 9-7'],
 ['/ads','7. Ad Swipe','M3 4h8v9H3z M14 4h7v5h-7z M3 16h8v4H3z M14 12h7v8h-7z'],
 ['/settings','Settings','M4 6h16M4 12h16M4 18h16M8 3v6M16 9v6M10 15v6']
]
const icon = i => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${pages[i][2]}"/></svg>`
document.body.insertAdjacentHTML('afterbegin', `<aside>
<a class="brand" href="/"><svg width="28" height="28" viewBox="15 11 68 68" style="overflow:visible;flex-shrink:0">
  <polygon points="28.5,39 39.5,39 33,58 22,58" fill="#111111"/>
  <polygon points="50,26 61,26 48,64 37,64" fill="#111111"/>
  <polygon points="65,32 76,32 67.1,58 56.1,58" fill="#111111"/>
</svg>PureStudio</a>
<button id="jump" aria-haspopup="dialog">Quick jump <kbd>⌘ K</kbd></button>
<h2>Workspace</h2>
<nav>${pages.map(([path,name],i)=>`<a href="${path}" ${location.pathname===path?'aria-current="page"':''}>${icon(i)}${name}</a>`).join('')}</nav>
<div class="health">
<div>Server · <b id="server">Checking</b></div>
<label>Proton VPN Active<input type="checkbox" role="switch" id="vpn"></label>
<small id="vpnHelp">Turn on after connecting this Mac. Saves confirmation only.</small>
<div>Android USB <b id="usb">Checking</b></div>
</div></aside>
<dialog aria-label="Quick jump" id="palette">
<input type="search" aria-label="Search workspace" placeholder="Search workspace…" aria-describedby="jumpHelp" autofocus>
<small id="jumpHelp">Type a page name, like Video, and press Return to open the first match.</small>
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
document.querySelectorAll('.flow article').forEach((card,i)=>card.insertAdjacentHTML('afterbegin',icon([1,2,4][i])))
async function read(path){
 const response=await fetch(path,{cache:'no-store',signal:AbortSignal.timeout(8000)})
 if(!response.ok)throw Error(path)
 return response.json()
}
function status(id,label,ok){
 get(id).textContent=label
 get(id).classList.toggle('ok',ok)
}
const guideSteps={
 '/':['Connect tools','/settings','Prepare a clip','/video','Schedule a post','/mobile'],
 '/mobile':['Check USB and cellular','/mobile#device','Choose a profile','/mobile#profile','Queue a task','/mobile#studio'],
 '/video':['Choose media','/video#url','Compose and caption','/video#studio','Review output','/video#jobs'],
 '/antidetect':['Create a profile','/antidetect#creator','Open the browser','/antidetect#profiles','Build a workflow','/antidetect#studio'],
 '/seo':['Research a term','/seo#intel','Edit a draft','/seo#draft','Queue indexing','/seo#indexQueue'],
 '/audit':['Connect VPN','#vpn','Set crawl limits','#crawl','Inspect results','#lastTool'],
 '/outreach':['Set up mail','/settings#key-SMTP_HOST','Collect prospects','#firstTool','Review placements','#lastTool'],
 '/ads':['Check connection','#vpn','Save a creative','#capture','Review your vault','#collection'],
 '/settings':['Enter credentials','#groups','Save changes','#saveKeys','Test services','#checks']
}
function installBanner(){
const main=document.querySelector('main')
const steps=guideSteps[location.pathname]||guideSteps['/']
for(const [id,section] of [['firstTool',main.querySelector('section')],['lastTool',Array.from(main.querySelectorAll('section')).at(-1)]]){
 if(section){const anchor=document.createElement('span');anchor.id=id;section.before(anchor)}
}
main.insertAdjacentHTML('afterbegin', '<div class="systemBanner"><strong>System Health</strong><span id="overviewHealth" role="status">Checking…</span><button class="alt" id="healthTest">Run health check</button><a href="/settings">Settings</a></div><div class="quickSteps"><b>Quick Start</b></div>')
for(let i=0;i<6;i+=2){
 const a=document.createElement('a');a.textContent=(1+i/2)+' · '+steps[i];a.href=steps[i+1];main.querySelector('.quickSteps').append(a)
}
get('healthTest').onclick=async()=>{
 tested=true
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
}
let tested=false
if(document.querySelector('main'))installBanner()
else document.addEventListener('DOMContentLoaded',installBanner)
async function monitor(){
 await Promise.all([
  read('/api/mobile/devices').then(()=>status('server','Online',true),()=>status('server','Offline',false)),
  read('/api/mobile/devices?dry=false').then(rows=>{
   const ready=rows.some(row=>row.state==='device')
   status('usb',ready?'Connected':rows.length?'Not ready':'Disconnected',ready)
  },()=>status('usb','Unavailable',false))
 ])
 if(!tested&&get('overviewHealth'))get('overviewHealth').textContent='Server '+get('server').textContent+' · Android '+get('usb').textContent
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
  row.innerHTML='<td>'+icon(type)+['','Video','Mobile','Browser','SEO'][type]+'</td><td><strong></strong></td><td><span></span></td><td><small></small></td>'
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
