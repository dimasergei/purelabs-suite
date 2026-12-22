'use strict';
// All searches, comparisons and exports run against the current local snapshot.
window.researchWorkbench=({groups,titles,activate,request,refresh,format,label,openTable,drawTable,showResults})=>{
 const $=id=>document.getElementById(id)
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n}
 const btn=(text,action,cls='')=>{const b=el('button',text,cls);b.type='button';b.onclick=action;return b}
 const list=v=>Array.isArray(v)?v:[]
 const plain=v=>v==null?'':typeof v==='object'?JSON.stringify(v):String(v)
 const lower=v=>plain(v).trim().toLowerCase()
 const select=(description,items)=>{
  const control=el('select')
  control.setAttribute('aria-label',description)
  for(const [key,value] of items)control.add(new Option(value,key))
  return control
 }
 const choose=(control,options)=>{
  const old=control.value
  control.replaceChildren(...options.map(([v,k])=>new Option(k,v)))
  if(options.some(([v])=>String(v)===old))control.value=old
  control.hidden=!options.length
 }
 const sidebar=document.querySelector('body>aside')
 sidebar.id='navigation'
 const workspace=sidebar.querySelector('nav')
 $('logo').append(sidebar.querySelector('a.brand'))
 $('workspaceBar').append(workspace,$('jump'))
 workspace.setAttribute('aria-label','Workspaces')
 $('jump').title='Find a workspace'
 const nav=$('views')
 sidebar.querySelector('h2').remove()
 sidebar.prepend(nav)
 const go=(id,title)=>{
  const b=btn(title,()=>activate(id))
  b.dataset.view=id
  return b
 }
 nav.append(go('overview','Domain Overview'))
 for(const [name,items] of Object.entries(groups)){
  const d=el('details')
  d.open=true
  d.append(el('summary',name))
  for(const [id,title] of Object.entries(items))d.append(go(id,title))
  nav.append(d)
 }
 const tools=el('div','','moreTools')
 for(const [href,text] of [['/intelligence/portable','Portable report'],['/audit','Site Audit'],['/growth#seo','Keyword research'],['/outreach','Outreach CRM'],['/autopilot#citations','Link campaigns'],['#connect','Admin Studio']]){
  const a=el('a',text+' ↗');a.href=href;tools.append(a)
 }
 nav.append(go('reports','My Reports'),tools)
 const finder=el('input','','quickNav')
 finder.type='search';finder.setAttribute('aria-label','Find a report');finder.placeholder='Find a report…'
 nav.prepend(finder)
 const resetNav=()=>{
  const query=lower(finder.value)
  for(const item of nav.querySelectorAll('[data-view]')){
   const section=item.parentElement.querySelector('summary')
   item.hidden=!!query&&!lower(item.textContent+' '+(section?.textContent||'')).includes(query)
  }
  for(const group of nav.querySelectorAll('details')){
   group.hidden=!group.querySelector('[data-view]:not([hidden])')
   if(query&&!group.hidden)group.open=true
  }
 }
 finder.oninput=resetNav
 finder.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();nav.querySelector('[data-view]:not([hidden])')?.click()}}
 nav.addEventListener('click',e=>{if(e.target.closest('[data-view]')){finder.value='';resetNav()}})
 function menu(open){
  sidebar.classList.toggle('visible',open)
  $('menu').setAttribute('aria-expanded',String(open))
  $('shade').hidden=!open
 }
 $('menu').onclick=()=>menu(!sidebar.classList.contains('visible'))
 $('shade').onclick=()=>menu(false)
 tools.onclick=()=>menu(false)
 window.addEventListener('keydown',e=>{
  if(e.key==='Escape')menu(false)
  if(e.key==='/'&&!e.metaKey&&!e.ctrlKey&&!e.altKey&&!e.target.matches('input, textarea, select, [contenteditable]')){
   e.preventDefault();$('lookup').focus()
  }
 })
 const allTitles={overview:'Domain Overview',lookup:'Search results',reports:'My Reports',...titles}
 const navigate=id=>{
  menu(false)
  for(const b of nav.querySelectorAll('[data-view]')){
   const active=b.dataset.view===id
   b.setAttribute('aria-pressed',String(active))
   if(active&&b.parentNode.tagName==='DETAILS')b.parentNode.open=true
  }
  const title=allTitles[id]||'Domain Overview'
  $('crumb').textContent=$('reportTitle').textContent=title
  document.title=title+' · PureStudio'
  $('scope').textContent=id==='portfolio'?'Local websites':id==='lookup'?'Search across saved reports':'Local observations'
  if(id!=='lookup')$('lookup').value=''
 }
 let data,term='',matches={},loadedRules='',dirty=false
 const modules=()=>data.modules
 const rows=(id,k)=>list(modules()[id]?.[k])
 let lookupSerial=0
 async function search(){
  const serial=++lookupSerial
  const text=lower(term).replace(/^https?:\/\/(www\.)?/,'').replace(/^www\./,'').replace(/\/$/,'')
  const results={},panel=$('lookupPanel')
  panel.replaceChildren(el('h2',term))
  let total=0
  if(text)for(const [id,m] of Object.entries(modules())){
   if(!Object.hasOwn(titles,id))continue
   for(const [k,table] of Object.entries(m)){
    if(!Array.isArray(table)||!table.length||typeof table[0]!=='object'||!table[0])continue
    const subset=table.filter(r=>r&&typeof r==='object'&&Object.values(r).some(v=>lower(v).includes(text)))
    if(!subset.length)continue
    total+=subset.length
    results[titles[id]+' · '+label(k,id)]=subset
   }
  }
  matches=results
  panel.append(el('p',total?format(total)+' matching rows in '+Object.keys(matches).length+' saved tables. The same source may appear in multiple reports.':'No match in the loaded reports. Import measured positions or audit a public site to add local evidence.'))
  const actions=el('div','','actions')
  actions.append(btn('Compare domains',()=>activate('competitive')),btn('Backlink Gap',()=>activate('links')))
  const a=el('a','Site Audit ↗');a.href='/audit';actions.append(a)
  panel.append(actions)
  if(!/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(text)||text.length>253)return
  a.href='/audit#host='+encodeURIComponent(text);a.textContent='Prepare site audit ↗'
  const status=el('p','Reading domain evidence…')
  panel.insertBefore(status,actions)
  try{
   const report=await request('/domain',{domain:text})
   if(serial!==lookupSerial)return
   const stats=el('dl','','domainMetrics'),specific={}
   const labels={organic_keywords:'Organic keywords',organic_sample:'Organic sample',paid_keywords:'Paid keywords',paid_sample:'Paid sample',imported_domains:'Imported sources',imported_pairs:'Imported pairs',audited_pages:'Pages crawled'}
   for(const [k,v] of Object.entries(report.metrics)){
    const row=el('div')
    row.append(el('dt',labels[k]||label(k)),el('dd',v==null?'—':format(v)))
    stats.append(row)
   }
   for(const [key,items] of Object.entries(report)){
    if(key!=='notes'&&list(items).length)specific[report.domain+' · '+label(key)]=items
   }
   const measured=Object.values(report.metrics).some(x=>x!=null)
   panel.querySelector('h2').textContent='Domain Overview · '+report.domain
   panel.firstChild.after(stats)
   status.textContent=(measured?'Keyword totals use distinct visible terms in each market’s latest sample. Imported links are unverified. Missing evidence is shown as a dash.':'No measured domain profile here yet. Search results below may still contain mentions.')+' '+list(report.notes).filter(v=>v.includes('could not be read')).join(' ')
   matches={...specific,...matches}
   showResults()
  }catch(err){if(serial===lookupSerial)status.textContent=err.message}
 }
 $('lookupForm').onsubmit=e=>{
  e.preventDefault()
  term=$('lookup').value.trim()
  if(term){$('table').replaceChildren();resetFilters();activate('lookup')}
 }
 function suggestions(){
  const domains=new Set([data.site])
  for(const [id,k] of [['portfolio','properties'],['competitive','competitors'],['links','competitors'],['rankings','competitors'],['explorer','domains'],['rankings','rankings']]){
   for(const row of rows(id,k)){
    const item=row.domain||row.host||row.publisher||row.keyword
    if(typeof item==='string'&&item.length<=120)domains.add(item)
    if(domains.size>=150)break
   }
  }
  $('suggest').replaceChildren(...[...domains].slice(0,150).map(v=>new Option(v,v)))
 }
 // KPIs expose the unit of measurement. No zeros stand in for an absent sample.
 function overview(){
  const m=id=>modules()[id]?.metrics||{}
  const kpis=$('kpis')
  kpis.replaceChildren()
  const metrics=[
   ['Organic keywords','rankings',m('rankings').queries||null,'Tracked terms'],
   ['Top 10 positions','rankings',m('rankings').measured?m('rankings').top_ten:null,'Measured series'],
   ['Referring domains','explorer',m('explorer').referring_domains,'Unrestricted'],
   ['Backlinks','explorer',m('explorer').backlinks,'External pairs'],
   ['AI citation share','voice',m('voice').balanced_share_pct,'Source weight','_pct'],
   ['Audited pages','graph',m('graph').pages,'Public pages']
  ]
  for(const [name,id,v,caption,unit] of metrics){
   const b=btn('',()=>activate(id),'metric')
   b.append(el('span',name),el('strong',v==null?'—':format(v,unit)),el('small',v==null?'Unmeasured':caption))
   kpis.append(b)
  }
  const markets=rows('keywords','position_distribution'),control=$('rankMarket')
  choose(control,markets.map((r,i)=>[i,[r.engine,r.country,r.device,'Top '+r.depth].join(' · ')]))
  control.onchange=()=>{
   const r=markets[Number(control.value)],plot=$('positionPlot')
   if(!r){
    plot.replaceChildren(el('p','Save a tracked keyword in Growth to measure positions by market.'),btn('View rankings',()=>activate('rankings')))
    return
   }
   bars(plot,[['Top 3',r.top_3],['4–10',r.rank_4_10],['11–20',r.rank_11_20],['21–100',r.rank_21_100],['Outside',r.outside_depth],['Unknown',r.unmeasured]].filter(([,n])=>n!=null),r.trackers+' tracked series',()=>openTable('keywords','rankings'))
  }
  control.onchange()
  $('graphDimension').onchange=()=>{
   const field=$('graphDimension').value,depth=field==='depth',plot=$('sitePlot')
   const pages=rows('graph','pages'),numbers=pages.map(p=>p[field]).filter(Number.isFinite)
   if(!numbers.length){
    plot.replaceChildren(el('p','Complete a public site audit to see how pages are connected.'),btn('View structure',()=>activate('graph')))
    return
   }
   const ranges=depth?[[0,0],[1,1],[2,2],[3,3],[4,Infinity]]:[[0,0],[1,5],[6,20],[21,100],[101,Infinity]]
   bars(plot,ranges.map(([lo,hi])=>[hi===Infinity?lo+'+':lo===hi?String(lo):lo+'–'+hi,numbers.filter(n=>n>=lo&&n<=hi).length]),format(numbers.length)+' pages with known '+(depth?'depth':'counts'),()=>openTable('graph','pages'))
  }
  $('graphDimension').onchange()
 }
 function bars(plot,points,caption,action){
  const peak=Math.max(...points.map(p=>p[1]),1)
  const chart=el('div','','columns')
  for(const [name,n] of points){
   const item=el('div','','column'),bar=el('div','','vbar')
   bar.style.height=String(n/peak*100)+'px'
   item.append(el('strong',format(n)),bar,el('span',name));chart.append(item)
  }
  const bottom=el('div','','bar foot')
  bottom.append(el('small',caption),btn('View report →',action,'textAction'))
  plot.replaceChildren(chart,bottom)
 }
 function domains(){
  const series=rows('competitive','series'),picker=$('comparisonMarket'),targets=$('comparisonDomains'),plot=$('comparisonChart')
  const market=r=>[r.source,r.channel,r.engine,r.country,r.location,r.device,'Top '+r.depth].join(' · ')
  choose(picker,[...new Set(series.map(market))].map(v=>[v,v]))
  picker.onchange=()=>{
   targets.replaceChildren()
   const set=series.filter(r=>picker.value===market(r))
   if(!set.length){
    plot.replaceChildren(el('p','Add at least one complete domain panel. Use the same keywords, domains and search settings on each date to compare changes.'),btn('Import CSV',()=>{$('csvEntry').open=true;$('csvSource').focus()}))
    return
   }
   const hosts=[...new Set(set.map(r=>r.domain))],dates=[...new Set(set.map(r=>r.date))].sort().reverse()
   const date=select('Observation date',dates.map(d=>[d,d]))
   const mode=select('Position measure',[['ranked','Visible'],['top10','Top 10'],['top3','Top 3']])
   const props=el('div','','actions'),picks=el('div','','actions domains')
   const add=select('Add another domain',[['','Add domain…'],...hosts.map(h=>[h,h])])
   const active=new Set(hosts.slice(0,5))
   props.append(date,mode,add)
   targets.append(props,picks)
   function draw(){
    plot.replaceChildren();picks.replaceChildren()
    add.value=''
    add.disabled=active.size>=5||hosts.length===active.size
    for(const o of add.options)o.disabled=active.has(o.value)
    for(const host of active){
     picks.append(btn(host+' ×',()=>{active.delete(host);draw()},'chip'))
     const row=set.find(r=>r.domain===host&&r.date===date.value)
     const line=el('div','','hostLine')
     const bar=el('div','','hbar'),fill=el('div')
     fill.style.width=(row&&row.queries?100*row[mode.value]/row.queries:0)+'%'
     bar.append(fill)
     line.append(el('strong',host),bar,el('span',row?row[mode.value]+' / '+row.queries:'No sample'))
     const dated=set.filter(r=>r.domain===host&&r.date<=date.value).sort((a,b)=>a.date.localeCompare(b.date))
     const trend=el('div','','spark')
     if(dated.length>1)Pure.chart(trend,dated.map(r=>({label:r.date,value:r[mode.value]})),{height:35,compact:true,min:0,label:host})
     else trend.textContent=dated.length?'One date':'—'
     line.append(trend);plot.append(line)
    }
    plot.append(el('small','Observed positions / measured keywords. Compare up to five domains. Each line uses the available dates through the selected day.'))
   }
   add.onchange=()=>{if(add.value&&active.size<5)active.add(add.value);draw()}
   date.onchange=mode.onchange=draw
   draw()
  }
  picker.onchange()
 }
 function network(){
  const panel=$('network')
  panel.replaceChildren(el('h2','Citation paths'))
  const tiers=list(data.campaign?.tiers)
  const line=el('div','','tierLine')
  for(const tier of tiers){
   const cell=el('div')
   cell.append(el('small',tier.tier===1?'Direct domains':'Level '+tier.tier+' domains'),el('strong',format(tier.regular)),el('small',tier.restricted+' restricted · '+tier.directory+' directory · '+tier.owned+' owned'))
   line.append(cell)
  }
  panel.append(line,el('p','Only new direct educational citations that pass the attribution checks advance the campaign goal.'))
  const edges=list(data.campaign?.links),eligible=edges.filter(r=>r.kind==='regular'&&!r.restricted&&!r.directory)
  if(!eligible.length)return
  const paths=select('Trace links to Pure',eligible.map((r,i)=>[i,'Level '+r.tier+' · '+r.source]))
  const detail=el('div','','pathList')
  panel.append(paths,detail)
  paths.onchange=()=>{
   detail.replaceChildren()
   let r=eligible[Number(paths.value)]
   const seen=new Set()
   for(let i=0;r&&i<3;i++){
    const pair=el('div')
    if(seen.has(r.source))break
    seen.add(r.source)
    pair.append(el('strong',r.source),el('div','↳ '+r.target),el('small',(r.anchor||'No anchor recorded')+' · '+r.checked));detail.append(pair)
    if(r.tier===1)break
    r=eligible.find(p=>p.source===r.target&&p.tier===r.tier-1)
    if(!r)detail.append(el('p','Parent evidence unavailable in this preview.'))
   }
  }
  paths.onchange()
 }
 // Filter and export use the same ordered rows, including the shared table's text filter.
 let signature='',constraints=[],pageSize=25,displayed=[]
 const savedFilters=new Map()
 const resetFilters=()=>{signature='';constraints=[]}
 function filterRows(full,view,table){
  const key=JSON.stringify([view,table]),fields=[...new Set(full.flatMap(r=>Object.keys(r)))]
  const filters=$('filters'),tags=$('activeFilters')
  if(key!==signature){constraints=[];signature=key;$('table').replaceChildren()}
  constraints=constraints.filter(c=>fields.includes(c.field))
  const column=select('Filter column',fields.map(k=>[k,label(k)]))
  const op=select('Filter condition',[['contains','Contains'],['exclude','Excludes'],['exact','Equals'],['min','At least'],['max','At most'],['missing','Empty'],['filled','Has value']])
  const value=el('input')
  value.type='text';value.placeholder='Filter value';value.maxLength=260
  value.setAttribute('aria-label','Filter value')
  const n=select('Rows per page',[10,25,50,100].map(i=>[i,i+' rows']))
  n.value=pageSize;n.onchange=()=>{pageSize=Number(n.value);drawTable()}
  op.onchange=()=>{value.disabled=['missing','filled'].includes(op.value);value.setCustomValidity('')}
  const apply=()=>{
   const v=lower(value.value)
   if(!value.disabled&&(!v||(['min','max'].includes(op.value)&&!Number.isFinite(Number(v))))){
    value.setCustomValidity('Enter a valid filter value.');value.reportValidity();return
   }
   const rule={field:column.value,op:op.value,v:value.disabled?'':v,text:op.selectedOptions[0].text}
   if(!constraints.some(r=>r.field===rule.field&&r.op===rule.op&&r.v===rule.v))constraints.push(rule)
   drawTable()
  }
  value.oninput=()=>value.setCustomValidity('')
  value.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();apply()}}
  filters.replaceChildren(column,op,value,btn('Add filter',apply),n)
  if(constraints.length)filters.append(btn('Save filters for this tab',()=>{savedFilters.set(key,constraints.slice());drawTable()}))
  if(savedFilters.has(key))filters.append(btn('Restore filters',()=>{constraints=savedFilters.get(key).slice();drawTable()}),
   btn('Forget filters',()=>{savedFilters.delete(key);drawTable()}))
  tags.replaceChildren(...constraints.map((r,i)=>btn(label(r.field)+' · '+r.text+' '+r.v+' ×',()=>{constraints.splice(i,1);drawTable()},'chip')))
  if(constraints.length)tags.append(btn('Clear filters',()=>{constraints=[];drawTable()},'textAction'))
  return !constraints.length?full:full.filter(row=>constraints.every(({field,op,v})=>{
   const raw=row[field],s=lower(raw)
   if(op==='exact')return s===v
   if(op==='exclude')return !s.includes(v)
   if(op==='missing')return !s
   if(op==='filled')return !!s
   if(op==='min'||op==='max')return s!==''&&Number.isFinite(Number(s))&&(op==='min'?Number(s)>=Number(v):Number(s)<=Number(v))
   return s.includes(v)
  }))
 }
 function addRule(rule={}){
  const box=$('ruleRows')
  const row=el('div','','ruleRow')
  const field=(name,value,limit)=>{
   const input=el('input');input.required=true;input.placeholder=name;input.value=value||''
   input.setAttribute('aria-label',name);input.maxLength=limit;return input
  }
  const name=field('Check name',rule.name,50),expression=field('Selector or text',rule.expression,160)
  const kind=select('Rule type',[['css','CSS selector'],['include','Must include'],['exclude','Must exclude']])
  const attrs=select('Attribute',[['','Text'],...['alt','title','lang','role','aria-label','datetime','itemprop','rel'].map(v=>[v,v])])
  kind.value=rule.kind||'css';attrs.value=rule.attribute||''
  kind.onchange=()=>{attrs.disabled=kind.value!=='css';if(attrs.disabled)attrs.value='';expression.placeholder=attrs.disabled?'Text to find':'e.g. main h1'}
  kind.onchange()
  row.append(name,kind,expression,attrs,btn('Remove',()=>{dirty=true;row.remove();$('addRule').disabled=false}))
  row.readRule=()=>({name:name.value.trim(),kind:kind.value,expression:expression.value.trim(),attribute:attrs.value})
  box.append(row);$('addRule').disabled=box.childElementCount>=12
 }
 $('ruleForm').oninput=()=>{dirty=true}
 $('addRule').onclick=()=>{dirty=true;addRule()}
 $('ruleForm').onsubmit=async e=>{
  e.preventDefault()
  const rules=[...$('ruleRows').children].map(row=>row.readRule())
  if(!rules.length&&!confirm('Disable custom checks for future audits?'))return
  const button=e.currentTarget.querySelector('button[type=submit]')
  button.disabled=true
  try{
   const response=await request('/extraction',{rules})
   $('ruleStatus').textContent=response.summary
   dirty=false;loadedRules='';await refresh()
  }catch(err){$('ruleStatus').textContent=err.message}
  finally{button.disabled=false}
 }
 $('eventType').onchange=()=>{$('dueField').hidden=$('eventType').value!=='author due'}
 $('decision').onsubmit=async e=>{
  e.preventDefault()
  const form=e.currentTarget,button=form.querySelector('button[type=submit]')
  const event={publisher:$('publisherHost').value,organization:$('parentHost').value,state:$('eventType').value,
    due:$('dueField').hidden?'':$('deadline').value,confirmed:$('excludeForever').checked}
  button.disabled=true
  try{
   const r=await request('/register',event)
   $('eventStatus').textContent=r.message
   form.reset();$('eventType').onchange()
   await refresh()
  }catch(err){$('eventStatus').textContent=err.message}
  finally{button.disabled=false}
 }
 $('print').onclick=()=>window.print()
 window.addEventListener('beforeprint',()=>{
  const info=$('printScope')
  info.textContent=$('data').hidden?'':$('reports').selectedOptions[0]?.text+' · Showing this page of '+displayed.length+' matching rows'
 })
 const render=(snapshot,id)=>{
  if(snapshot!==data){data=snapshot;suggestions()}
  $('lookupPanel').hidden=id!=='lookup'
  $('insights').hidden=id!=='overview'
  $('comparisonTool').hidden=id!=='competitive'
  $('network').hidden=id!=='explorer'
  $('ruleEditor').hidden=id!=='extraction'
  $('registerEditor').hidden=id!=='register'
  if(id==='overview')overview()
  if(id==='lookup')search()
  else lookupSerial++
  if(id==='competitive')domains()
  if(id==='explorer')network()
  if(id==='extraction'){
   const rules=rows('extraction','rules')
   if(!dirty&&JSON.stringify(rules)!==loadedRules){
    loadedRules=JSON.stringify(rules)
    $('ruleRows').replaceChildren();$('addRule').disabled=false
    rules.forEach(addRule)
   }
  }
 }
 function focusRow(view,table,field,url){
  signature=JSON.stringify([view,table])
  constraints=[{field,op:'exact',v:lower(url),text:'Equals'}]
 }
 return {render,navigate,focusRow,term:()=>term,results:()=>matches,filterRows,
  pageSize:()=>pageSize,rememberRows:rows=>{displayed=rows},displayed:()=>displayed}
}
