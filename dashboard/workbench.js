'use strict'
window.PureWorkbench = function(key,m,h){
 const {editor,node,entry,row,bar,note,button,input,select,request,notice,update,refresh,activate}=h
 const c=m.config
 if(!c){h.container.append(note('Refresh after checking the local service and workspace.'));return}
 const choice=(name,text,checked,value='')=>{
  const box=input(name,value,'checkbox',{checked}),label=node('label','','refChoice')
  label.append(box,node('span',text))
  return label
 }
 const from=(form,n)=>Array.from(form.querySelectorAll('input:checked')).filter(b=>b.name===n).map(b=>b.value)
 const call=async (action,body,msg)=>{
  const result=await request('/'+key+'/'+action,body)
  if(msg)notice.set(key,msg)
  update(key,result)
 }
 if(key==='inbox'){
  const {fields,run,submit}=editor(key,'Report delivery','Choose where new branded reports appear. The dashboard checks for new copies every minute.')
  const folder=choice('folder','Save private HTML copies in data/report-outbox',c.folder)
  const notify=choice('notify','Request a macOS notification for each report',c.notify)
  fields.append(folder,notify,bar(button('Save delivery settings',null,'primary'),
   button('Edit schedule and branding',()=>activate('delivery'))))
  submit(()=>call('configure',{folder:!!from(fields,'folder').length,notify:!!from(fields,'notify').length},'Delivery settings saved.'))
  const deliveries=m.deliveries||[]
  if(!deliveries.length){fields.append(note('Use Report schedule to create your first report.'));return}
  const list=select('report',deliveries.map(r=>[r.id,(r.unread?'● ':'')+r.created+' · '+r.title]))
  const a=node('a','Download HTML')
  const seen=button('Mark as read',()=>run(()=>call('read',{id:list.value},'Report marked as read.')))
  list.onchange=()=>{a.href='/api/intelligence/delivery/'+encodeURIComponent(list.value)
   seen.disabled=!deliveries.find(r=>r.id===list.value)?.unread}
  list.onchange()
  fields.append(entry('Report',list),bar(a,seen))
 }else if(key==='portfolio_watch'){
  const {fields,submit,run}=editor(key,'Source history','Merge saved observations from the web graph, public crawls, provider exports, the reference index and approved page checks. This step stays offline.')
  const enable=choice('enabled','Update every 15 minutes while the dashboard is running',c.enabled)
  const q=m.search||{},page=q.page||1
  const query=input('query',q.query,'search',{maxLength:200,placeholder:'Publisher, source or destination'})
  const kind=select('kind',['All','Direct','WordPress','Domain only','Unknown'],q.kind)
  const search=p=>call('search',{query:query.value.trim(),kind:kind.value,page:p})
  const prev=button('Previous 200',()=>run(()=>search(page-1))),next=button('Next 200',()=>run(()=>search(page+1)))
  prev.disabled=page<=1;next.disabled=page*200>=m.total
  query.oninput=kind.onchange=()=>{prev.disabled=next.disabled=true}
  fields.append(enable,bar(button('Save frequency',()=>run(()=>call('configure',{enabled:!!from(fields,'enabled').length},'Schedule saved.'))),
   button('Update index now',()=>run(()=>call('configure',{capture:true},'Saved this batch. Review the run history for queued batches.')),'primary')),
   row(entry('Source filter',query),entry('Destination',kind)),
   bar(button('Filter sources',null),prev,next),note(m.total.toLocaleString()+' observations · page '+page+' of '+Math.max(1,Math.ceil(m.total/200))))
  if(m.runs?.[0]?.backlog)fields.append(note('More records available. Automatic mode checks every minute while catching up.'))
  submit(()=>search(1))
 }else{
  const {fields,run,submit,fail}=editor(key,'Compare local models','Run the same five questions across up to four installed Ollama models. Each version is pinned when saved. Only missing responses run again today.')
  const models=node('div','','ecRow'),locales=node('details'),clock=input('clock',c.clock,'time',{required:true})
  const daily=choice('enabled','Run daily on this Mac',c.enabled),label=node('summary')
  const selection=()=>({models:from(models,'model'),locales:from(locales,'locale'),clock:clock.value,enabled:!!from(fields,'enabled').length})
  const diff=()=>{const d=selection();return d.enabled!==c.enabled||d.clock!==c.clock||['locales','models'].some(k=>[...d[k]].sort().join(',')!==[...c[k]].sort().join(','))}
  const count=()=>{const s=selection();label.textContent=s.locales.length+' markets · '+s.models.length*5*s.locales.length+' questions'}
  function show(items){
   models.replaceChildren(...items.map(x=>choice('model',x.model+(x.size_mb?' · '+x.size_mb.toLocaleString()+' MB':''),c.models.includes(x.model),x.model)))
   count()
  }
  locales.append(label,row(...Object.entries(m.options).map(([k,v])=>choice('locale',v+' ('+k+')',c.locales.includes(k),k))))
  show(c.models.map(model=>({model})))
  const find=button('Load installed models',()=>run(async()=>{
    const r=await request('/model_panel/list',{})
    if(!r.models.length)return fail('No eligible local models found in Ollama.')
    show(r.models)
  }))
  const start=button('Run missing questions',()=>run(async()=>{
    if(diff())return fail('Save the model comparison settings first.')
    await call('start',{confirmed:true},'Panel checked. Completed questions are skipped.')
  }))
  start.disabled=m.active||!c.models.length
  const pause=button('Pause schedule and run',()=>run(()=>call('start',{pause:true},'Paused. The current request may finish.')))
  pause.disabled=!m.active&&!c.enabled
  fields.append(bar(find,button('OpenRouter and public evidence',()=>activate('market_answers'))),models,locales,
   row(entry('Toronto time',clock),daily),bar(button('Save comparison',null,'primary'),start,pause))
  fields.addEventListener('change',count)
  if(m.active){
   fields.append(note('Running on this Mac. Refresh to see new answers.'))
   setTimeout(()=>{if(fields.isConnected&&!fields.contains(document.activeElement)&&!diff())void refresh({sourceView:key})},15000)
  }
  submit(()=>call('configure',selection(),'Comparison settings saved.'))
  const rows=(m.comparison||[]).filter(x=>x.direct_rate_pct!=null)
  if(rows.length){
   fields.append(node('h3','Generated Pure URLs · share of complete answers'))
   for(const r of rows.slice(0,128)){
    const p=node('progress');p.max=100;p.value=r.direct_rate_pct
    const description=r.model+' · '+r.locale+' · '+r.segment+' · '+r.direct+'/'+r.complete
    p.setAttribute('aria-label',description);fields.append(row(note(description),p))
   }
  }
 }
}

// A comparison lives only as long as this table, never in a shared browser profile.
window.PureDetailColumn=function({rows,keys,label,cell,table,format}){
 let baseline=null
 const make=(tag,text='')=>{const el=document.createElement(tag);el.textContent=text;return el}
 function inspect(record){
  const d=make('dialog');d.className='psInspector';d.setAttribute('aria-label','Row details')
  const close=make('button','Close'),pin=make('button',baseline?'Clear comparison':'Compare with another row')
  close.onclick=()=>d.close()
  pin.onclick=()=>{baseline=baseline?null:record;d.close()}
  const head=make('header');head.append(make('h2',label(table)),close)
  const grid=make('table'),tr=grid.createTHead().insertRow(),body=grid.createTBody()
  for(const key of (baseline?['Field','Pinned','Selected','Change']:['Field','Selected']))tr.append(make('th',key))
  const draw=key=>{
   const r=body.insertRow(),value=record[key]
   r.append(make('th',label(key)))
   const add=v=>{const el=r.insertCell();el.append(v==null?'—':cell(key,v))}
   if(baseline)add(baseline[key])
   add(value)
   if(baseline){
    const b=baseline[key],numeric=typeof b==='number'&&typeof value==='number'
    const diff=numeric?value-b:null
    const t=r.insertCell()
    t.textContent=numeric?(diff>0?'+':'')+format(diff,key).replace('%',' pp'):(JSON.stringify(value)===JSON.stringify(b)?'Same':'Changed')
   }
  }
  keys.forEach(draw)
  const area=make('div');area.append(grid)
  d.addEventListener('click',e=>{if(e.target.closest('.domainAction'))d.close()})
  d.append(head,area)
  if(rows.length>1)d.append(pin)
  d.onclose=()=>d.remove()
  document.body.append(d);d.showModal()
 }
 return {key:'__details',label:'Details',sortable:false,value:()=>'',render:r=>{
  const b=make('button','View');b.type='button';b.className='domainAction';b.onclick=()=>inspect(r);return b}}
}
