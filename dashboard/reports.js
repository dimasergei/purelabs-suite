'use strict'
// Each saved slot contains only tool IDs, their order and display preferences.
// Neither snapshots nor the editable heading are written to browser storage.
window.PureReports=({container,titles})=>{
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n}
 const button=(name,click,cls='')=>{const b=el('button',name,cls);b.type='button';b.onclick=click;return b}
 const select=(name,options)=>{
  const s=el('select');s.setAttribute('aria-label',name)
  for(const [id,title] of options)s.add(new Option(title,id))
  return s
 }
 const presets={
  'Executive overview':['tasks','priorities','pulse','coverage','explorer','analytics','rankings','ai','quality'],
  'Backlink review':['web_index','backlink_audit','explorer','coverage','history','links','activity'],
  'Search performance':['console','analytics','competitive','rankings','share','forecast'],
  'Market visibility':['maps','social','traffic','share','voice'],
  'Technical review':['release','graph','quality','comparison','extraction','logs'],
  'AI visibility':['prompts','ai','voice','perception','analytics']
 }
 const keys=Object.keys(titles).filter(k=>/^[a-z][a-z0-9_]{0,39}$/.test(k)&&
  !['reports','builder','overview','lookup','writing','drafts','writer','reportBuilder'].includes(k))
 // Optional samples use fixed columns only. Never serialize arbitrary records, drafts or prompts.
 const samples={
  explorer:['domains','publisher','backlinks','source_pages','linked_pages','restricted'],
  coverage:['destinations','url','independent','restricted','audit'],
  history:['daily','day','new','changed','lost','regained'],
  logs:['daily','day','requests','crawler_requests','errors'],
  ai:['trend','date','answers','citation_rate_pct'],
  comparison:['issues','url','issue','status'],
  graph:['pages','url','depth','inlinks','outlinks'],
  share:['hosts','host','positions','share_pct']
 }
 const style='.pureSheet{color:#181d2c;font:14px/1.5 system-ui,sans-serif;max-width:960px;margin:auto;overflow-wrap:anywhere}'+
 '.pureSheet header{border-top:4px solid #176dcf;padding:16px 0}.pureSheet h1{font-size:25px;line-height:1.25;margin:6px 0}'+
 '.pureSheet h2{font-size:17px;margin:0 0 6px}.pureSheet section{padding:16px 0;border-top:1px solid #dce2eb}'+
 '.pureSheet :is(small,dt){font-size:12px;color:#505e73}.pureSheet p{margin:5px 0;color:#424d61}'+
 '.pureSheet dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr));gap:9px;margin:12px 0}'+
 '.pureSheet dl div{padding:9px 10px;background:#f3f7fc;border-radius:5px;break-inside:avoid}.pureSheet dd{margin:2px 0 0;font-weight:650;font-size:18px}'+
 '.pureSheet table{width:100%;table-layout:fixed;border-collapse:collapse;margin:12px 0}.pureSheet :is(td,th){text-align:left;white-space:normal;padding:6px;font-size:12px;border-bottom:1px solid #e1e4ed}'+
 '.pureSheet th{background:#f2f4f8}.pureSheet tr{break-inside:avoid}.pureSheet footer{padding-top:12px;border-top:1px solid #dce2eb}'+
 '@media print{.pureSheet h2,.pureSheet p{break-after:avoid}.pureSheet section{break-inside:avoid}.pureSheet{print-color-adjust:exact}}'
 const appStyle=el('style',style+
  '#reportBuilder .rbOptions{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,196px),1fr));gap:3px 16px;margin:14px 0}'+
  '#reportBuilder .rbOptions label{margin:0;padding:4px 0;align-items:center}#reportBuilder .rbTools{margin-top:12px}'+
  '#reportBuilder .rbTools input{width:min(100%,310px)}#reportBuilder .rbOrder{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}'+
  '#reportBuilder .rbOrder button{font-size:12px;color:#055db2;padding:5px 8px;background:#f0f6ff}'+
  '@media print{#reportBuilder .rbControls,#intel:has(#reportBuilder:not([hidden]))>:is(header,p,.trail){display:none!important}'+
  '#intel #reportBuilder:not([hidden]),#reportBuilder .rbPage,#intel:has(#reportBuilder:not([hidden]))>.stack{display:block;break-inside:auto;border:0;padding:0}}')
 const controls=el('div','','panel rbControls'),head=el('div','','bar'),tools=el('div','','actions rbTools')
 const choose=select('Report preset',Object.keys(presets).map(k=>[k,k]))
 const slot=select('Local layout',[['1','Layout 1'],['2','Layout 2'],['3','Layout 3']])
 const detail=select('Report detail',[['summary','Summaries'],['key','Key metrics'],['full','All metrics']])
 detail.value='key'
 const rows=select('Evidence samples',[['0','No sample rows'],['3','3 sample rows'],['5','5 sample rows'],['10','10 sample rows']])
 const heading=el('input');heading.type='text';heading.maxLength=100;heading.autocomplete='off'
 heading.placeholder='Report title';heading.setAttribute('aria-label','Report title')
 const options=el('div','','rbOptions'),order=el('div','','rbOrder'),status=el('small')
 status.setAttribute('role','status')
 const page=el('div','','panel rbPage'),sheet=el('article','','pureSheet')
 const print=button('Print / PDF',()=>window.print()),download=button('Download HTML',exportHTML,'primary')
 const checks=new Map()
 let current={},selected=[],initialized=false
 const label=k=>k.replaceAll('_',' ').replace(/\bpct\b/g,'%').replace(/\b(ai|ctr|url|http)\b/g,s=>s.toUpperCase()).replace(/^./,s=>s.toUpperCase())
 const value=(v,k)=>v==null?'Unmeasured':typeof v==='number'?v.toLocaleString(undefined,{maximumFractionDigits:3})+
  (k.endsWith('_pct')||k==='ctr'?'%':''):typeof v==='boolean'?(v?'Yes':'No'):String(v)
 function sample(block,id,m){
  if(!Number(rows.value)||!Object.hasOwn(samples,id))return
  const [name,...fields]=samples[id],data=m[name]
  if(!Array.isArray(data)||!data.length)return
  const subset=data.slice(0,Number(rows.value)).filter(r=>r&&typeof r==='object')
  const columns=fields.filter(f=>subset.some(r=>r[f]!=null&&typeof r[f]!=='object'))
  if(columns.length<2)return
  const table=el('table'),row=table.createTHead().insertRow(),body=table.createTBody()
  for(const f of columns)row.append(el('th',label(f)))
  for(const r of subset){
   const tr=body.insertRow()
   for(const f of columns)tr.insertCell().textContent=typeof r[f]==='object'?'—':value(r[f],f)
  }
  block.append(el('small',label(name)+' · '+subset.length+' of '+data.length+' available rows'),table)
 }
 function preview(){
  sheet.replaceChildren()
  print.disabled=download.disabled=!selected.length
  if(!selected.length){sheet.append(el('p','Choose one or more reports to preview.'));return}
  const header=el('header')
  header.append(el('small','PureStudio   /   '+(current.site||'getpurelabs.com')),
   el('h1',heading.value.trim()||'Search performance report'),
   el('p','Prepared '+new Date().toLocaleDateString(undefined,{dateStyle:'long'})+' · '+selected.length+' sections'))
  const goal=current.campaign?.goal
  if(selected.includes('coverage')&&goal?.tracking&&Number.isFinite(goal.current)&&Number.isFinite(goal.target))
   header.append(el('strong',goal.current+' of '+goal.target+' new publishers credited by the campaign'))
  sheet.append(header)
  for(const id of selected){
   const m=current.modules?.[id],block=el('section')
   block.append(el('h2',titles[id]))
   if(!m||m.error)block.append(el('p','Report unavailable.'))
   else{
    if(typeof m.summary==='string')block.append(el('p',m.summary))
    const items=Object.entries(m.metrics||{}).filter(([,v])=>v==null||typeof v==='number'||typeof v==='boolean')
    if(detail.value!=='summary'&&items.length){
     const dl=el('dl')
     for(const [key,v] of items.slice(0,detail.value==='key'?4:items.length)){
      const pair=el('div');pair.append(el('dt',label(key)),el('dd',value(v,key)));dl.append(pair)
     }
     block.append(dl)
    }
    sample(block,id,m)
    const note=Array.isArray(m.notes)?m.notes.find(n=>typeof n==='string'):m.note
    if(typeof note==='string')block.append(el('small',note))
   }
   sheet.append(block)
  }
  const footer=el('footer')
  footer.append(el('small','Local snapshot. Reporting periods and sample coverage vary by source. Review the underlying evidence before sharing.'))
  sheet.append(footer)
 }
 function exportHTML(){
  const doc=document.implementation.createHTMLDocument('PureStudio report')
  const meta=doc.createElement('meta');meta.setAttribute('charset','utf-8')
  const policy=doc.createElement('meta');policy.httpEquiv='Content-Security-Policy'
  policy.content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
  const viewport=doc.createElement('meta');viewport.name='viewport';viewport.content='width=device-width,initial-scale=1'
  doc.head.prepend(meta,policy,viewport);doc.head.append(el('style',style+'body{padding:2vw}'))
  doc.body.append(sheet.cloneNode(true))
  const url=URL.createObjectURL(new Blob(['<!doctype html>',doc.documentElement.outerHTML],{type:'text/html;charset=utf-8'}))
  const a=el('a');a.download='purestudio-report.html';a.href=url
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000)
 }
 function apply(ids){
  selected=[...new Set(ids.filter(id=>checks.has(id)))]
  for(const [id,box] of checks)box.checked=selected.includes(id)
  order.replaceChildren()
  selected.forEach((id,i)=>{
   const b=button((i+1)+' · '+titles[id]+(i?' ↑':''),()=>{
    if(!i)return
    const copy=selected.slice();copy.splice(i,1);copy.splice(i-1,0,id);apply(copy)
    order.children[i-1]?.focus()
   })
   b.disabled=i===0
   if(i)b.title='Move '+titles[id]+' earlier'
   order.append(b)
  })
  status.textContent='';preview()
 }
 function layout(action){
  const key='purestudio.report.layout.v1.'+slot.value
  try{
   if(action==='Save'){
    if(!selected.length){status.textContent='Choose sections to save.';return}
    localStorage.setItem(key,JSON.stringify({ids:selected,detail:detail.value,rows:rows.value}))
   }else if(action==='Load'){
    const saved=JSON.parse(localStorage.getItem(key))
    if(!Array.isArray(saved?.ids)||!saved.ids.some(id=>checks.has(id))){status.textContent='No usable layout here.';return}
    detail.value=['summary','key','full'].includes(saved.detail)?saved.detail:'key'
    rows.value=['0','3','5','10'].includes(saved.rows)?saved.rows:'0'
    apply(saved.ids)
   }else localStorage.removeItem(key)
   status.textContent='Layout '+slot.value+' '+({Save:'saved',Load:'loaded',Clear:'cleared'})[action]+'.'
  }catch{status.textContent='Browser storage unavailable. You can still preview and export.'}
 }
 for(const id of keys){
  const box=el('input'),name=el('label','','check');box.type='checkbox'
  box.onchange=()=>apply(box.checked?[...selected,id]:selected.filter(k=>k!==id))
  name.append(box,document.createTextNode(titles[id]));options.append(name);checks.set(id,box)
 }
 const actions=el('div','','actions')
 actions.append(choose,button('Apply preset',()=>apply(presets[choose.value])),button('All',()=>apply(keys)),button('None',()=>apply([])))
 head.append(el('h2','Build a report'),actions)
 tools.append(heading,detail,rows)
 const layouts=el('div','','actions')
 layouts.append(slot,...['Save','Load','Clear'].map(a=>button(a,()=>layout(a))))
 const bottom=el('div','','bar'),exports=el('div','','actions')
 exports.append(print,download);bottom.append(layouts,exports)
 controls.append(head,tools,options,el('small','Select a section below to move it earlier. Layouts save only section order and display options in this browser.'),order,bottom,status)
 heading.oninput=detail.onchange=rows.onchange=preview
 page.append(sheet);container.replaceChildren(appStyle,controls,page)
 return {render(snapshot){
  current=snapshot||{}
  if(!initialized){
   initialized=true
   const start=presets[choose.value].filter(k=>checks.has(k))
   apply(start.length?start:keys.slice(0,4))
  }else preview()
 }}
}
