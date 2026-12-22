;(() => {
const get = id => document.getElementById(id)
// A previous server can report an interrupted crawl even while its owning
// Autopilot run is saving pages. Reconcile only that run and leave history alone.
window.reconcileCrawl=async audit=>{
 if(!audit?.id||!['Interrupted','Queued'].includes(audit.state))return
 try{
  const response=await fetch('/api/autopilot',{cache:'no-store'})
  if(!response.ok)return
  const {runs}=await response.json()
  if(runs.some(r=>r.state==='Running'&&r.audit_id===audit.id))audit.state='Running'
 }catch{ /* Keep the stored status if the engine is unavailable. */ }
}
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
 ['/intelligence','SEO Intelligence','M3 20h18 M5 16v-4 M11 16V8 M17 16V4 M3 9l7-6'],
 ['/governance','Team access','M12 2l8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5z M8 11l3 3 5-5'],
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
  editor.querySelector('button').onclick=async event=>{
   const frame=editor.querySelector('iframe')
   const doc=frame.contentDocument
   const save=doc?.defaultView?.saveDraftBeforeClose
   if(save){
    const done=event.currentTarget
    done.disabled=true
    try{if(!await save()||frame.contentDocument!==doc)return}
    finally{done.disabled=false}
   }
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
  const topic=path==='/seo'&&anchor==='#draft'&&doc.getElementById('keyword')
  if(topic&&!topic.value.trim())topic.value=(get('term')?.value||'').trim().slice(0,140)
  const el=topic||doc.getElementById(anchor.replace(/^#/,''))||doc.getElementById('studio')?.shadowRoot?.getElementById(anchor.replace(/^#/,''))||doc.querySelector('main')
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

// Shared presentation primitives. Provider data is always rendered as text or
// caller-created DOM nodes. Table state lives only as long as its container.
;(()=>{
const node=(tag,cls,text)=>{
 const n=document.createElement(tag)
 if(cls)n.className=cls
 if(text!=null)n.textContent=text
 return n
}
function pill(text,tone='neutral'){
 const n=node('span','pill psBadge',text)
 n.dataset.tone=tone
 return n
}
function delta(number,suffix='',invert=false){
 if(number==null||!Number.isFinite(Number(number)))return pill('—')
 const n=Number(number),good=invert?n<0:n>0
 const el=pill((n>0?'↑ ':n<0?'↓ ':'')+Math.abs(n).toLocaleString(undefined,{maximumFractionDigits:2})+suffix,n===0?'neutral':good?'green':'red')
 el.classList.add('psDelta')
 return el
}
function drawer(title,content){
 const dialog=node('dialog','psDrawer'),bar=node('header'),close=node('button','','Done')
 close.type='button'
 bar.append(node('h2','',title),close)
 dialog.setAttribute('aria-label',title)
 dialog.append(bar,content)
 document.body.append(dialog)
 const opener=document.activeElement
 close.onclick=()=>dialog.close()
 dialog.onclose=()=>{dialog.remove();opener?.focus({preventScroll:true})}
 dialog.onclick=e=>{
  if(e.target===dialog&&e.clientX<dialog.getBoundingClientRect().left)dialog.close()
 }
 dialog.showModal()
 return ()=>dialog.close()
}

let series=0
function chart(container,points,options={}){
 const {color='#0071e3',height=150,unit='',label='Trend',compact=false,invert=false}=options
 const data=points.filter(p=>p.value!=null&&Number.isFinite(+p.value))
 container.replaceChildren()
 if(!data.length){
  if(!compact)container.append(node('p','psEmpty',options.empty||'No observations yet.'))
  return
 }
 const values=data.map(p=>+p.value)
 let low=options.min??Math.min(...values),high=options.max??Math.max(...values)
 if(low===high){high=low+1;if(options.min==null)low-=1}
 const ns='http://www.w3.org/2000/svg'
 function svg(tag,attrs){
  const n=document.createElementNS(ns,tag)
  for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v)
  return n
 }
 const box=node('div','psChart'+(compact?' psSpark':'')),h=Math.max(24,height)
 const plot=svg('svg',{viewBox:'0 0 500 '+h,preserveAspectRatio:'none',role:'img'})
 box.style.height=h+'px'
 const fmt=n=>Number(n).toLocaleString(undefined,{maximumFractionDigits:2})+unit
 const desc=svg('title',{})
 desc.textContent=label+' · '+data.map(p=>p.label+' '+fmt(p.value)).join(', ')
 const id='psGradient'+(++series)
 const gradient=svg('linearGradient',{id,x1:'0%',x2:'0%',y1:'0%',y2:'100%'})
 for(const [offset,alpha] of [[0,.2],[1,.015]])gradient.append(svg('stop',{offset,'stop-color':color,'stop-opacity':alpha}))
 plot.append(desc,gradient)
 box.append(plot)
 const coords=values.map((value,i)=>{
  const ratio=Math.max(0,Math.min(1,(value-low)/(high-low)))
  return [data.length===1?250:i*500/(data.length-1),5+(h-10)*(invert?ratio:1-ratio)]
 })
 if(!compact){
  for(const t of [0,.5,1]){
   const y=5+(h-10)*t
   plot.append(svg('line',{x1:0,x2:500,y1:y,y2:y,stroke:'#e1e4ec','stroke-dasharray':'4 4'}))
   const tick=node('span','psTick',fmt(low+(high-low)*(invert?t:1-t)))
   tick.style.top=y+'px';box.append(tick)
  }
  const x=node('div','psAxis')
  for(const i of new Set([0,...(data.length>3?[Math.floor(data.length/2)]:[]),data.length-1]))x.append(node('span','',data[i].label))
  box.append(x)
 }
 if(data.length>1){
  const d='M'+coords.map(p=>p.join(',')).join(' L')
  plot.append(svg('path',{d:d+' L500,'+h+' L0,'+h+' Z',fill:'url(#'+id+')'}))
  plot.append(svg('path',{d,stroke:color,fill:'none','stroke-width':compact?1.8:2.4,'stroke-linejoin':'round','stroke-linecap':'round','vector-effect':'non-scaling-stroke'}))
 }
 const marker=node('span','psMarker')
 marker.style.background=color
 const tip=node('span','psChartTip')
 tip.hidden=true
 function highlight(i,active){
  const [x,y]=coords[i]
  marker.style.left=x/5+'%';marker.style.top=y+'px'
  tip.textContent=data[i].label+' · '+fmt(values[i])
  tip.style.left=Math.max(20,Math.min(80,x/5))+'%'
  tip.style.top=y+'px';tip.hidden=!active
 }
 box.append(marker,tip);highlight(data.length-1,false)
 if(compact&&data.length>1)marker.hidden=true
 if(!compact){
  plot.onpointermove=e=>{
   const r=plot.getBoundingClientRect()
   highlight(Math.round(Math.min(1,Math.max(0,(e.clientX-r.left)/r.width))*(data.length-1)),true)
  }
  plot.onpointerleave=()=>highlight(data.length-1,false)
 }
 container.append(box)
 return box
}
const tableState=new WeakMap()
const collator=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'})
function table(container,rows,columns,options={}){
 const {pageSize=8,empty='No records yet.',placeholder='Filter rows…'}=options
 const signature=columns.map(c=>c.key).join('|')
 let state=tableState.get(container)
 if(!state||state.signature!==signature||!container.contains(state.frame)){
  const frame=node('div','psTable'),tools=node('div','psTableTools'),filter=node('input')
  filter.type='search';filter.placeholder=placeholder;filter.setAttribute('aria-label',placeholder)
  const count=node('small'),viewport=node('div','psScroller'),grid=node('table')
  grid.setAttribute('aria-label',options.label||placeholder)
  tools.append(filter,count);viewport.append(grid)
  const footer=node('div','psPager'),back=node('button','','Previous'),next=node('button','','Next'),page=node('small')
  back.type=next.type='button'
  footer.append(back,page,next)
  frame.append(tools,viewport,footer)
  container.replaceChildren(frame)
  state={frame,signature,grid,tools,filter,count,footer,back,next,page,index:0,sort:null,direction:1}
  tableState.set(container,state)
 }
 const {grid,tools,filter,count,footer,back,next,page}=state
 const read=(row,col)=>col.value?col.value(row):row[col.key]
 function draw(){
  const term=filter.value.trim().toLowerCase()
  const matching=term?rows.filter(r=>columns.some(c=>String(read(r,c)??'').toLowerCase().includes(term))):[...rows]
  const sort=columns.find(c=>c.key===state.sort)
  if(sort)matching.sort((a,b)=>{
   const x=read(a,sort),y=read(b,sort)
   if(x==null||y==null)return Number(x==null)-Number(y==null)
   return state.direction*(typeof x==='number'&&typeof y==='number'?x-y:collator.compare(x,y))
  })
  options.onDisplay?.(matching)
  grid.replaceChildren()
  const header=grid.createTHead().insertRow(),body=grid.createTBody()
  for(const col of columns){
   const th=node('th')
   th.scope='col';header.append(th)
   if(col.sortable===false||!col.label){th.textContent=col.label||'';continue}
   const active=state.sort===col.key
   th.setAttribute('aria-sort',active?(state.direction===1?'ascending':'descending'):'none')
   const btn=node('button','',col.label)
   btn.type='button'
   btn.onclick=()=>{
    state.direction=active?-state.direction:1;state.sort=col.key;state.index=0
    draw();grid.tHead.rows[0].cells[columns.indexOf(col)].firstChild.focus({preventScroll:true})
   }
   th.append(btn)
  }
  const pages=Math.max(1,Math.ceil(matching.length/pageSize))
  state.index=Math.max(0,Math.min(state.index,pages-1))
  for(const row of matching.slice(state.index*pageSize,(state.index+1)*pageSize)){
   const tr=body.insertRow()
   for(const col of columns){
    const td=tr.insertCell()
    const item=col.render?col.render(row):read(row,col)
    td.append(item??'—')
   }
   if(options.expand){
    const detail=body.insertRow(),cell=detail.insertCell()
    cell.colSpan=columns.length;detail.hidden=true;detail.className='psExpanded'
    const btn=node('button','psExpand','›');btn.type='button'
    btn.setAttribute('aria-label','Toggle run details')
    tr.cells[0].prepend(btn)
    function toggle(open){
     detail.hidden=!open;btn.setAttribute('aria-expanded',String(open))
     if(open&&!cell.hasChildNodes())cell.append(options.expand(row))
     if(open)state.expanded.add(row.id);else state.expanded.delete(row.id)
    }
    state.expanded??=new Set()
    toggle(state.expanded.has(row.id))
    btn.onclick=()=>toggle(detail.hidden)
   }
  }
  if(!matching.length){
   const td=body.insertRow().insertCell()
   td.colSpan=columns.length;td.className='psEmpty'
   td.textContent=term?'No results match this filter.':empty
  }
  tools.hidden=options.search===false||(!rows.length&&!term)
  count.textContent=term?matching.length+' of '+rows.length:rows.length+' '+(rows.length===1?'record':'records')
  page.textContent=(state.index+1)+' / '+pages
  footer.hidden=pages<=1;back.disabled=!state.index;next.disabled=state.index>=pages-1
 }
 filter.oninput=()=>{state.index=0;draw()}
 back.onclick=()=>{state.index--;draw()};next.onclick=()=>{state.index++;draw()}
 draw()
}
window.Pure={pill,delta,drawer,chart,table}
})()
