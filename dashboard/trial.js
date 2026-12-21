'use strict'
// Read user-selected snapshots in this tab. Never send report data to a server.
window.PureSnapshots=({container})=>{
 const header='observed,provider,project,scope,report,metric,value,unit,url'
 const fields=header.split(','), maxRows=20000
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;return n}
 const button=(text,action,cls='')=>{const b=el('button',text,cls);b.type='button';b.onclick=action;return b}
 const picker=name=>{const s=el('select');s.setAttribute('aria-label',name);return s}
 const box=el('div','','psSnapshots')
 const style=el('style',
  '.psSnapshots{margin-top:10px;font-size:13px;font-variant-numeric:tabular-nums;min-width:0;overflow-wrap:anywhere}'+
  '.psSnapshots .snTools{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px}'+
  '.psSnapshots .snTools>*{max-width:100%}.psSnapshots .snTools button{font-size:13px;padding:7px 11px}'+
  '.psSnapshots .snTools select{max-width:min(100%,215px)!important}.psSnapshots .snTools input[type=search]{width:auto;flex:1 1 160px}'+
  '.psSnapshots .snGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,140px),1fr));border:1px solid #dbe1ec;border-radius:7px;margin-top:15px}'+
  '.psSnapshots .snGrid>div{padding:13px 16px}.psSnapshots .snGrid strong{display:block;color:#075db5;font-size:23px;letter-spacing:-.6px}'+
  '.psSnapshots .snScroll{overflow:auto;max-height:440px;border:1px solid #dce2ec;border-radius:7px;margin-top:12px}'+
  '.psSnapshots table{border-collapse:separate;border-spacing:0;min-width:100%;font-size:12px}'+
  '.psSnapshots :is(td,th){padding:10px 12px;min-width:92px;max-width:250px;text-align:left;white-space:normal;border-bottom:1px solid #e8ebf1}'+
  '.psSnapshots th{position:sticky;top:0;background:#f3f6fb;font-weight:600;z-index:1}'+
  '.psSnapshots tbody tr:last-child td{border-bottom:none}.psSnapshots tbody tr:is(:hover,.snActive){background:#f0f7ff}'+
  '#intel .psSnapshots .snMetric{border:0;padding:0;color:#0065bf;white-space:normal;overflow-wrap:anywhere;background:transparent;text-align:left;font-size:13px}'+
  '.psSnapshots .snMetric:hover{text-decoration:underline}.psSnapshots .snNumber{text-align:right;white-space:nowrap}'+
  '.psSnapshots .snPlot{border-left:3px solid #1073dc;background:#f6f9fd;margin-top:14px;padding:10px 14px;display:flex;gap:15px;align-items:center;flex-wrap:wrap}'+
  '.psSnapshots .snPlot>div{flex:1 1 180px}.psSnapshots .snPlot small{display:block}.psSnapshots .snPlot svg{width:min(300px,100%);height:70px}'+
  '.psSnapshots [hidden]{display:none!important}.psSnapshots [role=alert]{color:#ad291a}.psSnapshots code{white-space:normal;word-break:break-word}')
 const tools=el('div','','snTools'),file=el('input'),message=el('p'),error=el('p')
 file.type='file';file.accept='.csv,text/csv';file.multiple=true;file.hidden=true
 message.setAttribute('role','status');error.setAttribute('role','alert')
 const choose=button('Open CSV',()=>file.click(),'primary'),clear=button('Clear data',reset)
 const download=button('Export filtered CSV',exportRows)
 tools.append(file,choose,download,clear)
 const how=el('details');how.append(el('summary','CSV format'),el('code',header),
  el('p','Use YYYY-MM-DD, a nonnegative decimal and unit count, %, position or score. Scope identifies the market. Leave URL blank or use a public report address on www.semrush.com. Select one or more files up to 4 MiB combined and 20,000 unique rows in memory. Files merge by series and date. Clear data before replacing conflicting readings.'))
 const area=el('div'),filters=el('div','','snTools'),grid=el('div','','snGrid'),plot=el('div','','snPlot')
 const search=el('input');search.type='search';search.placeholder='Filter metrics';search.setAttribute('aria-label','Filter metrics');search.autocomplete='off'
 const selects=new Map()
 for(const [key,title] of [['provider','Providers'],['project','Projects'],['scope','Markets'],['report','Categories'],['observed','Dates']]){
  const s=picker(title)
  s.onchange=filter;selects.set(key,s);filters.append(s)
 }
 const mode=picker('Observations')
 mode.add(new Option('All observations','all'));mode.add(new Option('Latest per metric','latest'));mode.onchange=filter
 filters.append(search,mode,button('Reset filters',()=>{for(const s of selects.values())s.value='';mode.value='all';search.value='';filter()}))
 search.oninput=filter
 const viewport=el('div','','snScroll'),table=el('table'),thead=table.createTHead().insertRow(),tbody=table.createTBody()
 for(const label of ['Metric','Value','Change','Prior value','Observed','Previous date','Provider','Project','Market','Category','Report']){
  const cell=el('th',label);cell.scope='col';thead.append(cell)
 }
 viewport.append(table)
 const previous=button('Previous',()=>{page--;draw()}),next=button('Next',()=>{page++;draw()})
 const progress=el('small'),nav=el('div','','snTools')
 nav.append(previous,progress,next)
 area.append(filters,grid,plot,el('p','Change compares the preceding date in the loaded series, even outside the date filter. Percentages use percentage points. Select a metric to see its history.'),viewport,nav)
 box.append(style,el('p','Compare saved provider reports locally. Data stays in this tab until you clear or reload it. Imported values remain separate from verified campaign results.'),tools,message,error,how,area)
 container.append(box)
 let records=[],visible=[],series=new Map(),page=0,selected='',version=0
 const size=20
 function reset(){
  version++;records=[];visible=[];series.clear();selected='';page=0
  search.value='';mode.value='all';file.value='';choose.disabled=false
  for(const s of selects.values())s.replaceChildren()
  for(const n of [grid,plot,tbody,message,error,progress])n.replaceChildren()
  clear.disabled=download.disabled=area.hidden=true
 }
 // RFC-style quoted cells and escaped quotes. Embedded control characters are rejected.
 function split(line){
  const row=[];let i=0
  while(i<=line.length){
   let value=''
   if(line[i]==='"'){
    i++
    while(true){
     if(i===line.length)throw Error('Close all quoted fields.')
     if(line[i++]!=='"'){value+=line[i-1];continue}
     if(line[i]!=='"')break
     value+='"';i++
    }
    if(i<line.length&&line[i]!==',')throw Error('Unexpected text after a quoted field.')
   }else{
    const end=line.indexOf(',',i),until=end<0?line.length:end
    value=line.slice(i,until);i=until
    if(value.includes('"'))throw Error('Quote each field containing a double quote.')
   }
   row.push(value.trim());i++
   if(row.length>fields.length)break
  }
  return row
 }
 function validURL(raw){
  if(!raw)return true
  if(!/^https:\/\/www\.semrush\.com\/[\x21-\x7e]*$/.test(raw)||raw.length>1024||
    /[\\<>"']|%(?![a-f\d]{2})/i.test(raw))return false
  try{
   const u=new URL(raw)
   return u.origin==='https://www.semrush.com'&&!u.username&&!u.password&&
    !/(?:^|[/?&#_.=-])(?:login|signin|logout|password|oauth|token|auth|session|secret|key|redirect|callback|api|access_token|email)(?:$|[/?&#_.=-])|[\x00-\x1f]/i.test(decodeURIComponent(raw))
  }catch{return false}
 }
 function read(text,map){
  const lines=text.replace(/^\ufeff/,'').split(/\r\n|[\n\r]/)
  if(lines[0]!==header)throw Error('Use the exact column header in CSV format.')
  let count=0
  for(let i=1;i<lines.length;i++){
   if(!lines[i].trim())continue
   const bad=why=>{throw Error('Line '+(i+1)+' · '+why)}
   if(lines[i].length>3200||/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\ufffd]/.test(lines[i]))bad('Invalid row.')
   const values=split(lines[i])
   if(values.length!==fields.length)bad('Expected nine values.')
   const [observed,provider,project,scope,report,metric,raw,unit,url]=values
   const date=new Date(observed+'T00:00:00Z')
   if(!/^\d{4}-\d{2}-\d{2}$/.test(observed)||!Number.isFinite(+date)||date.toISOString().slice(0,10)!==observed)bad('Invalid date.')
   if(values.slice(1,6).some(v=>!v||v.length>250||/^[=+@-]/.test(v.normalize('NFKC').trim())))bad('Check provider, project, market, category and metric names.')
   if(!['count','%','position','score'].includes(unit)||!/^\d{1,15}(?:\.\d{1,10})?$/.test(raw))bad('Check the unit or decimal value.')
   if(!validURL(url))bad('Use an HTTPS www.semrush.com report URL or leave the final field empty.')
   const key=JSON.stringify([provider,project,scope,report,metric,unit])
   const id=key+observed,old=map.get(id)
   if(old&&(old.value!==Number(raw)||old.url!==url))bad('Conflicting observations for one series and date.')
   map.set(id,{observed,provider,project,scope,report,metric,value:Number(raw),raw,unit,url,key,id})
   if(map.size>maxRows)bad('Maximum of 20,000 observations. Clear data to start over.')
   count++
  }
  if(!count)throw Error('No observations in this file.')
 }
 file.onchange=async()=>{
  const files=Array.from(file.files);file.value=''
  if(!files.length)return
  const ticket=++version;choose.disabled=true;error.textContent=''
  try{
   if(files.length>40||files.reduce((n,f)=>n+f.size,0)>4194304)throw Error('Choose up to 40 CSVs totaling at most 4 MiB.')
   const map=new Map(records.map(r=>[r.id,r]))
   for(const f of files){
    const text=await f.text().catch(()=>{throw Error('Unable to read this file.')})
    if(ticket!==version)return
    read(text,map)
   }
   records=[...map.values()].sort((a,b)=>b.observed.localeCompare(a.observed)||a.key.localeCompare(b.key))
   series=new Map()
   for(const r of records){
    if(!series.has(r.key))series.set(r.key,[])
    series.get(r.key).push(r)
   }
   for(const group of series.values())group.forEach((r,i)=>{r.prior=group[i+1]})
   for(const [key,s] of selects){
    const options=[...new Set(records.map(r=>r[key]))].sort()
    if(key==='observed')options.reverse()
    s.replaceChildren(new Option('All '+s.getAttribute('aria-label').toLowerCase(),''),...options.map(v=>new Option(v,v)))
   }
   search.value='';mode.value='all';selected='';clear.disabled=area.hidden=false
   message.textContent=records.length.toLocaleString()+' observations · '+series.size.toLocaleString()+' series · '+records.at(-1).observed+' to '+records[0].observed
   filter()
  }catch(e){if(ticket===version)error.textContent=e.message||'Unable to load this snapshot.'}
  finally{if(ticket===version)choose.disabled=false}
 }
 const number=v=>v.toLocaleString(undefined,{maximumFractionDigits:10})
 const value=r=>number(r.value)+(r.unit==='%'?'%':r.unit==='count'?'':' '+r.unit)
 function filter(){
  const query=search.value.trim().toLowerCase(),seen=new Set()
  const active=[...selects].filter(([,s])=>s.value)
  visible=records.filter(r=>{
   if(!r.metric.toLowerCase().includes(query)||active.some(([k,s])=>r[k]!==s.value))return false
   if(mode.value==='latest'&&seen.has(r.key))return false
   seen.add(r.key);return true
  })
  const paired=visible.filter(r=>r.prior)
  grid.replaceChildren()
  for(const [title,count] of [['Observations',visible.length],['Metric series',seen.size],['Comparable',paired.length],['Changed',paired.filter(r=>r.value!==r.prior.value).length]]){
   const block=el('div');block.append(el('small',title),el('strong',number(count)));grid.append(block)
  }
  selected=visible[0]?.id||'';page=0;download.disabled=!visible.length;draw()
 }
 function trend(r){
  const points=series.get(r.key).slice().reverse(),first=points[0],last=points.at(-1)
  const title=el('div')
  title.append(el('strong',r.metric),el('small',[r.provider,r.project,r.scope,r.report].join(' · ')))
  const info=el('div')
  info.append(el('strong',points.length>1?value(first)+' → '+value(last):value(last)),el('small',first.observed+' – '+last.observed+' · '+points.length+' readings'))
  plot.replaceChildren(title,info)
  if(points.length<2)return
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('viewBox','0 0 300 70');svg.setAttribute('aria-label','Value over all observed dates');svg.setAttribute('role','img')
  const line=document.createElementNS(svg.namespaceURI,'polyline'),values=points.map(p=>p.value)
  const lo=Math.min(...values),hi=Math.max(...values),start=Date.parse(first.observed),end=Date.parse(last.observed)
  line.setAttribute('points',points.map(p=>[4+292*(Date.parse(p.observed)-start)/(end-start),lo===hi?35:64-58*(p.value-lo)/(hi-lo)].join(',')).join(' '))
  line.setAttribute('stroke','#0d78dc');line.setAttribute('stroke-width','2.5');line.setAttribute('fill','none')
  svg.append(line);plot.append(svg)
 }
 function draw(){
  tbody.replaceChildren();plot.hidden=viewport.hidden=!visible.length
  const start=page*size,list=visible.slice(start,start+size)
  if(!list.some(r=>r.id===selected))selected=list[0]?.id||''
  for(const r of list){
   const tr=tbody.insertRow(),metric=button(r.metric,()=>{selected=r.id;draw();tbody.rows[list.indexOf(r)].querySelector('button').focus()},'snMetric')
   if(r.id===selected){tr.className='snActive';trend(r)}
   metric.setAttribute('aria-pressed',String(r.id===selected))
   tr.insertCell().append(metric)
   const delta=r.prior?r.value-r.prior.value:null
   const change=delta==null?'—':(delta>0?'+':'')+number(delta)+(r.unit==='%'?' pp':'')
   for(const text of [value(r),change,r.prior?value(r.prior):'—']){
    const cell=tr.insertCell();cell.className='snNumber';cell.textContent=text
   }
   for(const text of [r.observed,r.prior?.observed||'—',r.provider,r.project,r.scope,r.report])tr.insertCell().textContent=text
   const cell=tr.insertCell()
   if(r.url){
    const a=el('a','Semrush ↗');a.href=r.url;a.target='_blank';a.rel='noopener noreferrer';a.referrerPolicy='no-referrer';cell.append(a)
   }else cell.textContent='—'
  }
  previous.disabled=!page;next.disabled=start+list.length>=visible.length
  progress.textContent=visible.length?(start+1)+'–'+(start+list.length)+' of '+visible.length:'No matching observations.'
 }
 function exportRows(){
  if(!visible.length)return
  const quote=v=>'"'+v.replaceAll('"','""')+'"'
  const csv=[header,...visible.map(r=>fields.map(f=>quote(f==='value'?r.raw:r[f])).join(','))].join('\r\n')
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
  const a=el('a');a.href=url;a.download='provider-observations.csv'
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000)
 }
 reset()
}
