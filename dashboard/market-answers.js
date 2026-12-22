'use strict'
// Only fixed questions are submitted to inference, never form text or public CSVs.
window.PureMarketAnswers=function(m,{editor,node,entry,row,bar,note,button,input,options,select,request,activate,notice,update,refresh,container}){
 const key='market_answers'
 const {fields,submit,run,fail}=editor(key,'Monitor AI answers by market',
  'Test five questions per market. Country and language guide the answer. A prompt cannot reproduce a local search session. Reviewed public citations have their own table.')
 if(!m.config||!m.state)return fail('Market settings unavailable. Refresh after checking local storage.')
 const c=m.config, state=m.state
 const current=c.model||''
 const model=select('model',[['','No local model'],...(current?[[current,current]]:[])],current)
 const clock=input('clock',c.clock,'time',{required:true})
 const daily=input('enabled','','checkbox',{checked:c.enabled})
 const watch=input('watch','','checkbox',{checked:c.watch})
 const choice=(field,text)=>{const label=node('label','','refChoice');label.append(field,node('span',text));return label}
 const markets=node('details'), count=node('summary')
 const places=Object.entries(m.options).map(([code,title])=>({
  code,title,field:input('locale',code,'checkbox',{checked:c.locales.includes(code)})}))
 const chosen=()=>places.filter(p=>p.field.checked).map(p=>p.code)
 const describe=()=>{const selected=chosen();count.textContent='Markets · '+(selected.join(', ')||'Choose a market')+' · '+selected.length*5+' questions'}
 for(const {field} of places)field.onchange=describe
 markets.append(count,note('Choose up to eight markets. All scheduled models use the saved markets and time.'),
  row(...places.map(p=>choice(p.field,p.title+' ('+p.code+')'))))
 describe()
 function done(report,message){notice.set(key,message);update(key,report)}
 const load=button('Find installed models',()=>run(async()=>{
  const answer=await request('/local_answers/models',{})
  if(!answer.models.length)return fail('Start Ollama and check the installed models.')
  options(model,[['','No local model'],...answer.models.map(x=>[x.model,x.model+' · '+x.size_mb.toLocaleString()+' MB'])])
  model.value=answer.models.some(x=>x.model===current)?current:''
 }))
 const settings=()=>({model:model.value,clock:clock.value,locales:chosen(),enabled:daily.checked,watch:watch.checked})
 const changed=()=>current!==model.value||c.clock!==clock.value||c.enabled!==daily.checked||c.watch!==watch.checked||
  [...c.locales].sort().join(',')!==chosen().sort().join(',')
 const runLocal=button('Run local panel',()=>run(async()=>{
  if(changed())return fail('Save your market selection first.')
  done(await request('/market_answers/start',{confirmed:true}),'Local market test requested.')
 }))
 runLocal.disabled=!state.can_start||state.running
 const observed=node('details')
 observed.open=c.watch
 observed.append(node('summary','Reviewed answers and Bing AI Performance'),
  note('AI Brand Performance supplies this table. Each recorded observation needs a public answer URL and all of its sources.'),
  choice(watch,'Watch both local export files for updates while PureStudio is running'),
  note('Use data/ai-markets-reviewed.csv for reviewed AI Brand Performance rows. For Bing, save a getpurelabs.com AI Performance export as data/bing-ai-performance.csv. Include Date,Citations or Date,Page,Citations with complete past UTC days in YYYY-MM-DD format.'),
  note('Use UTF-8 CSV up to 2 MiB each. Replace complete files. A corrected Bing window replaces its prior counts for the same format. Site and page samples stay separate. Neither file verifies its source or establishes an earned link.'),
  bar(button('Open AI Brand Performance',()=>activate('perception')),button('Bing import and history',()=>activate('ai'))))
 if(m.feed&&c.watch)observed.append(note('Reviewed answers · '+m.feed.status+' · '+m.feed.checked))
 if(m.bing_feed&&c.watch)observed.append(note('Bing · '+m.bing_feed.status+' · '+m.bing_feed.checked))
 const site=m.bing_windows?.find(r=>r.kind==='daily')
 if(site)observed.append(note('Bing site citations · '+site.citations+' · '+site.start+' to '+site.end+' UTC'+
    (site.site_change==null?'':' · '+(site.site_change>0?'+':'')+site.site_change+' vs. previous window')))
 fields.append(markets,row(entry('Toronto time',clock),entry('Local Ollama model',model)),
  choice(daily,'Run the local test each day while PureStudio is active'),observed,
  bar(button('Save schedule',null,'primary'),load,runLocal))
 submit(async()=>{
  const body=settings()
  if(body.locales.length<1||body.locales.length>8)return fail('Choose one to eight markets.')
  if(body.enabled&&!body.model)return fail('Choose an installed model for daily local tests.')
  const result=await request('/market_answers/configure',body)
  done(result,'Saved market and import settings.')
 })
 const aggregate=node('details')
 const schema='date,country,language,platform,category,brand,mentions,favorable_pct'
 const paste=Object.assign(node('textarea'),{name:'semrushCsv',rows:5,maxLength:131072,placeholder:schema,spellcheck:false})
 const reviewed=input('categoryReviewed','','checkbox')
 const saveCategories=button('Save category data',()=>run(async()=>{
  if(changed())return fail('Save your market changes first.')
  if(!paste.value.trim()||!reviewed.checked)return fail('Paste your CSV and confirm the reviewed categories.')
  const report=await request('/market_answers/semrush',{text:paste.value.trim(),confirmed:true})
  done(report,'Saved '+report.category_receipt+' Semrush category '+(report.category_receipt===1?'row.':'rows.'))
 }))
 const heading=node('code',schema);heading.style.overflowWrap='anywhere'
 aggregate.append(node('summary','Semrush Perception categories'),
  note('Private aggregate data only. No individual AI answers, citations or earned links are recorded. Use the observation date in YYYY-MM-DD format. Leave unknown values blank. Favorable uses percentage points.'),
  note('Paste this header plus up to 500 rows. A matching date, country, language, platform, category and brand replaces the previous metrics.'),
  heading,entry('Semrush category CSV',paste),choice(reviewed,'I reviewed these aggregate values in Semrush Perception.'),
  bar(saveCategories))
 if(m.metrics?.semrush_rows)aggregate.append(note(m.metrics.semrush_rows+' local rows · See Semrush categories in the report tables.'))
 fields.append(aggregate)
 const remote=node('details'),provider=m.provider, budget=input('budget',provider.daily,'number',{min:0,max:40,step:1})
 const saved=(provider.models||[provider.model||'openrouter/free']).join('\n')
 const route=Object.assign(node('textarea'),{name:'route',value:saved,rows:4,maxLength:560,
  placeholder:'provider/model:free',spellcheck:false})
 const consent=input('confirmed','','checkbox')
 for(const field of [budget,route,clock,...places.map(p=>p.field)])field.addEventListener('input',()=>{consent.checked=false})
 remote.open=provider.daily>0
 const save=button('Apply free request limit',()=>run(async()=>{
  if(changed())return fail('Save changes to the shared market settings first.')
  if(!budget.value||!budget.checkValidity()||!Number.isInteger(Number(budget.value)))return fail('Use 0 to 40 requests per day.')
  const models=route.value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
  if(!models.length||models.length>4||new Set(models).size!==models.length)return fail('Choose one to four distinct free routes.')
  if(!consent.checked)return fail('Confirm the free provider schedule and each saved route.')
  const selected=models.length===1?{model:models[0]}:{models}
  done(await request('/market_answers/free',{daily:Number(budget.value),confirmed:true,...selected}),
   Number(budget.value)?'Free API schedule enabled.':'Free API schedule off.')
 }))
 const stop=button('Stop API schedule',()=>run(async()=>{
  done(await request('/market_answers/free',{daily:0,confirmed:true}),'Free API schedule off.')
 }))
 stop.hidden=!provider.daily
 remote.append(node('summary','OpenRouter · '+(provider.daily?provider.used+' of '+provider.daily+' free requests today':'Off')),
  note('Requires PURE_MARKET_OPENROUTER_KEY in the Mac .env file. Use openrouter/free alone for automatic selection, or enter up to four distinct provider/model:free routes, one per line. The first starts today. The next starts at Toronto midnight. All routes share one daily limit and zero price caps.'),
  note('Requests start at the saved Toronto time, one per minute. A failure stops requests for the day. API samples never count as reviewed public citations.'),
  row(entry('Free model routes',route),entry('Daily free request limit',budget)),
  choice(consent,'I approve each listed route and allow sending fixed public questions and saved locales to OpenRouter and the selected free providers.'),
  bar(save,stop))
 if(provider.daily&&provider.models?.length>1)remote.append(note('Today · '+provider.model+' · Tomorrow · '+provider.next_model))
 if(provider.daily&&!provider.model)remote.append(note('No valid saved route. Stop the schedule or save an approved list.'))
 if(provider.daily&&!provider.key_ready)remote.append(note('Waiting for the dedicated provider key.'))
 fields.append(remote)
 if(state.running){
  fields.append(note('Local test running. Refresh to check results.'))
  setTimeout(()=>{
   if(container.dataset.view===key&&fields.isConnected&&!fields.disabled&&!changed()&&!consent.checked&&!reviewed.checked&&!paste.value&&
      budget.value===String(provider.daily)&&route.value===saved&&!fields.contains(document.activeElement))void refresh({sourceView:key})
  },15000)
 }else if(state.next_day)fields.append(note('Next local panel · '+state.next_day+' at '+c.clock+' Toronto time'))
}
