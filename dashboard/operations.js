'use strict'
/* Local workbench controls. User, crawl and import strings always remain text. */
window.PureOperations=function({container,request,refresh,titles,activate,showEvidence,update}){
 const node=(tag,text='',cls='')=>{
  const e=document.createElement(tag); e.textContent=text; e.className=cls; return e
 }
 const group=(cls,...children)=>{const n=node('div','',cls);n.append(...children);return n}
 const row=(...children)=>group('ecRow',...children)
 const bar=(...children)=>group('actions',...children)
 const note=text=>node('p',text,'ecNote')
 const button=(label,handler,cls='')=>{
  const b=node('button',label,cls); b.type=handler?'button':'submit'
  if(handler)b.onclick=handler
  return b
 }
 const entry=(label,control)=>{const n=node('label',label);n.append(control);return n}
 const input=(name,value='',type='text',attrs={})=>Object.assign(node('input'),{name,type,value},attrs)
 const options=(field,list)=>{
  field.replaceChildren(...list.map(k=>Array.isArray(k)?new Option(k[1],k[0]):new Option(k,k)))
 }
 const select=(name,list,initial)=>{
  const n=node('select');n.name=name;options(n,list)
  if(initial!=null)n.value=initial
  return n
 }
 const area=(key,list)=>Object.assign(node('textarea'),{name:key,rows:5,placeholder:'One full HTTPS page URL per line',required:true,value:(list||[]).join('\n')})
 const notice=new Map(),active=new Set()
 let taskId='',trackId=''
 function editor(key,title,help){
  const form=node('form','','opForm'),status=note(notice.get(key)||''),error=note('')
  status.setAttribute('role','status');error.setAttribute('role','alert')
  notice.delete(key)
  const fields=node('fieldset')
  fields.disabled=active.has(key)
  form.autocomplete='off'
  form.append(node('h2',title),note(help),fields,status,error)
  container.append(form)
  const fail=msg=>{status.textContent='';error.textContent=msg}
  async function run(action){
   if(active.has(key))return
   active.add(key); fields.disabled=true; error.textContent='';status.textContent='Working…'
   try{
    await action()
    if(form.isConnected)status.textContent=notice.get(key)||''
   }catch(e){fail(e.message)}
   finally{
    active.delete(key);fields.disabled=false
    if(container.dataset.view===key){const f=container.querySelector('fieldset');if(f)f.disabled=false}
   }
  }
  function submit(fn){form.onsubmit=e=>{e.preventDefault();run(fn)}}
  const save=async(body,message)=>{
   await request('/'+key,body)
   notice.set(key,message);await refresh({sourceView:key})
  }
  return {fields,submit,run,save,fail}
 }
 function index(m){
  const {fields,submit}=editor('web_index','Search saved crawls',
   'Search outbound links or match text in headings, titles and descriptions. Verify candidates on the live source before crediting a publisher.')
  const q=m.search||{}
  const mode=select('mode',[['domain','Domain + subdomains'],['host','Exact host'],['prefix','URL prefix'],['exact','Exact page']],q.mode)
  const dest=input('target',q.target||'getpurelabs.com','text',{required:true,maxLength:400})
  const phrase=input('phrase',q.phrase,'search',{placeholder:'Pure Labs',maxLength:100})
  const source=input('source',q.source,'text',{placeholder:'Any source host',maxLength:253})
  const days=input('days',q.days||30,'number',{min:1,max:3650,required:true})
  const date=input('as_of',q.as_of,'date')
  const hint=note('')
  mode.onchange=()=>{
   const full=['prefix','exact'].includes(mode.value)
   hint.textContent=full?'Enter a public HTTPS address with a path.':'Enter a domain without a protocol or path.'
   if(full&&dest.value==='getpurelabs.com')dest.value='https://getpurelabs.com/research-documentation'
   else if(!full&&dest.value==='https://getpurelabs.com/research-documentation')dest.value='getpurelabs.com'
  }
  mode.onchange()
  fields.append(row(entry('Match',mode),entry('Link destination',dest),entry('Metadata phrase',phrase)),
   hint,row(entry('Source host',source),entry('Days in range',days),entry('Through date · UTC',date)),
   bar(button('Search web index',null,'primary'),button('Restore default',()=>update('web_index',null))))
  submit(async()=>{
   const body={target:dest.value.trim(),mode:mode.value,phrase:phrase.value.trim(),source:source.value.trim(),days:Number(days.value),as_of:date.value}
   const result=await request('/web_index',body)
   notice.set('web_index',result.summary);update('web_index',{...result,search:body})
  })
 }
 function prompts(m){
  const {fields,submit,run,save,fail}=editor('prompts','Track a set of questions',
   'Choose how often to review public answers. Due dates are reminders. Metrics use only answers with recorded evidence.')
  const trackers=m.trackers||[], presets=m.suggested_prompts||[]
  const list=select('tracker',[['','New question'],...trackers.map(t=>[String(t.id),[t.status,t.provider,t.location,t.language,t.prompt].filter(Boolean).join(' · ')])])
  if(trackers.some(t=>String(t.id)===trackId))list.value=trackId
  const provider=select('provider',['ChatGPT','Gemini','Claude','Copilot','Perplexity','Google AI Mode'])
  const cohort=input('cohort','Documentation','text',{required:true,maxLength:80})
  const days=input('cadence_days',7,'number',{required:true,min:1,max:90})
  const loc=input('location','','text',{placeholder:'Optional market'})
  const lang=input('language','','text',{placeholder:'en or en-CA'})
  const prompt=input('prompt','','text',{placeholder:'Enter a public question',required:true,minLength:5,maxLength:400})
  const choose=select('suggestion',[['','Choose a reference question'],...presets.map((p,i)=>[String(i),p])])
  choose.onchange=()=>{if(choose.value!=='')prompt.value=presets[Number(choose.value)]}
  const settings=()=>({provider:provider.value,cohort:cohort.value.trim(),cadence_days:Number(days.value),
   location:loc.value.trim(),language:lang.value.trim()})
  const current=()=>trackers.find(t=>String(t.id)===list.value)
  const toggle=button('Pause',()=>run(async()=>{
   const t=current()
   if(t)await save({id:t.id,enabled:!t.enabled},t.enabled?'Tracker paused.':'Tracker resumed.')
  }))
  const observe=button('Record evidence',()=>{
   const t=current()
   if(!t)return
   if(t.location){activate('perception');return}
   const get=id=>document.getElementById(id)
   if(get('answer').value||get('citations').value||get('confirmed').checked||get('mentioned').checked||
      (get('prompt').value&&get('prompt').value!==t.prompt))return fail('Finish or clear the open AI citation entry first.')
   activate('ai');get('aiEntry').open=true;get('provider').value=t.provider;get('prompt').value=t.prompt
   get('answer').focus()
  })
  const detail=note('')
  list.onchange=()=>{
   const t=current()
   trackId=list.value;prompt.value=t?.prompt||'';choose.value=''
   cohort.value=t?.cohort||'Documentation';days.value=t?.cadence_days||7
   loc.value=t?.location||'';lang.value=t?.language||'';provider.value=t?.provider||'ChatGPT'
   toggle.hidden=observe.hidden=!t
   toggle.textContent=t?.enabled?'Pause tracker':'Resume tracker'
   observe.textContent=t?.location?'Open localized answers':'Record public answer'
   detail.textContent=t?[t.cohort,t.status,t.due_on?'Due '+t.due_on:'',t.last_observed_at?'Last reviewed '+t.last_observed_at:''].filter(Boolean).join(' · '):''
  }
  list.onchange()
  const starter=button('Add all '+presets.length+' reference questions',()=>run(async()=>{
   await save({...settings(),starter:true},'Reference questions added. Existing trackers kept their settings.')
  }))
  starter.hidden=!presets.length
  fields.append(entry('Tracked question',list),bar(toggle,observe),detail,
   row(entry('Platform',provider),entry('Question group',cohort),entry('Review every (days)',days)),
   row(entry('Location',loc),entry('Language code',lang)),note('Use both locale fields for the AI Brand Performance panel. Google AI Mode requires a locale.'),
   entry('Reference questions',choose),entry('Exact question',prompt),
   note('Changing the question, platform or locale creates a separate tracker.'),
   bar(button('Save tracker',null,'primary'),starter))
  submit(async()=>{await save({...settings(),prompt:prompt.value.trim()},'Tracker saved.')})
 }
 function tasks(m){
  const {fields,submit,run,save}=editor('tasks','Assign and review findings',
   'Each task keeps the finding and its revisions. Owner labels are local. Closing a task requires a review and a note.')
  const items=m.items||[]
  if(!items.length){fields.append(note('No findings in the current reports.'),button('Review page priorities',()=>activate('priorities')));return}
  const list=select('task',items.map(t=>[t.id,[t.state,t.priority,t.title,t.url].filter(Boolean).join(' · ')]))
  if(items.some(t=>t.id===taskId))list.value=taskId
  const selected=()=>items.find(t=>t.id===list.value)
  const state=select('state',[]),owner=input('owner','','text',{maxLength:60,required:true}),due=input('due','','date')
  const reason=input('note','','text',{maxLength:240,placeholder:'What changed or how you verified it'})
  const detail=note(''),src=note('')
  const open=button('Open evidence',()=>{const t=selected();showEvidence(t.report,t.url)})
  const trail=button('Show history',()=>run(async()=>{
   const t=selected()
   const result=await request('/tasks/history',{id:t.id})
   update('tasks',{...m,task_history:result.history})
  }))
  state.onchange=()=>{reason.required=['done','dismissed'].includes(state.value)}
  list.onchange=()=>{
   const t=selected();taskId=t.id
   detail.textContent=[t.title,t.url].filter(Boolean).join(' · ')
   src.textContent=[titles[t.report]||t.report,t.signal,t.state,'Revision '+t.version].join(' · ')
   owner.value=t.owner||'';due.value=t.due||'';reason.value=''
   options(state,t.next_states.split('|'));state.onchange();trail.hidden=!t.version
   open.disabled=!Object.hasOwn(titles,t.report)
  }
  list.onchange()
  fields.append(entry('Finding',list),detail,src,bar(open,trail),row(entry('Owner',owner),entry('Due date',due),entry('Next status',state)),
   entry('Review note',reason),bar(button('Save task',null,'primary')))
  submit(async()=>{
   const t=selected()
   await save({id:t.id,evidence_key:t.evidence_key,version:t.version,state:state.value,
    owner:owner.value.trim(),due:due.value,note:reason.value.trim()},'Saved revision '+(t.version+1)+'.')
  })
 }
 function experiments(m){
  const {fields,submit,fail}=editor('experiments','Compare changed and unchanged pages',
   'Use groups chosen before the change. The report compares how each group moved across adjacent equal periods. It cannot prove what caused a change.')
  const last=m.selection||{},periods=m.periods||[],candidates=m.candidates||[]
  const source=select('source',[['CSV','Search Console CSV'],['Google','Saved Google sync'],['Daily','Daily observations CSV']],last.source||periods[0]?.source||'CSV')
  const detail=note(''),pages=select('candidate',[]),test=area('test',last.test),control=area('control',last.control)
  const urls=el=>el.value.split(/\r?\n/).map(v=>v.trim()).filter(Boolean)
  const add=el=>{
   const next=pages.value
   if(!next)return fail('Select a URL first.')
   if([...urls(test),...urls(control)].includes(next))return fail('This page is already assigned.')
   el.value=[...urls(el),next].join('\n')
   el.focus()
  }
  const change=input('change_date',last.change_date||'','date')
  const weeks=input('weeks',String(last.weeks||12),'number',{min:'4',max:'52',step:'1'})
  const file=input('study','','file',{accept:'.csv,.txt'})
  const upload=group('opStudy',note('Import Date, Page, Clicks, Impressions for every selected URL and day on both sides. Include real zeros. The change date starts the second period. Twelve weeks per side allow an uncertainty check. Saving a valid study replaces the previous daily study.'),
   row(entry('Daily CSV',file),entry('First changed day',change),entry('Weeks on each side',weeks)))
  source.onchange=()=>{
   const daily=source.value==='Daily'
   upload.hidden=!daily
   for(const field of [change,weeks,file])field.disabled=!daily
   pages.disabled=daily
   if(daily){detail.textContent='Enter the test and control URLs from the file.';return}
   const p=periods.find(v=>v.source===source.value)
   detail.textContent=p?[p.previous_period,p.current_period,p.eligible_pages+' eligible pages'].join(' · '):
    'No matching Pages comparison saved. Import two adjacent periods or use existing Google data.'
   options(pages,[['','Choose a page from the earlier period'],...candidates.filter(c=>c.source===source.value).map(c=>[c.url,c.previous_impressions+' impressions · '+c.url])])
  }
  source.onchange()
  fields.append(row(entry('Saved data',source),entry('Baseline pages',pages)),detail,upload,
   bar(button('Add to test',()=>add(test)),button('Add to control',()=>add(control))),
   row(entry('Test pages',test),entry('Control pages',control)),
   bar(button('Compare groups',null,'primary'),button('Clear analysis',()=>update('experiments',null)),
    button('Open Search Console',()=>activate('console'))))
  submit(async()=>{
   const body={source:source.value,test:urls(test),control:urls(control)}
   if(source.value==='Daily'){
    if(!file.files[0]||file.files[0].size>2097152||!change.value)return fail('Select a daily CSV up to 2 MiB and a change date.')
    body.change_date=change.value;body.weeks=Number(weeks.value);body.text=await file.files[0].text()
   }
   const result=await request('/experiments',body)
   delete body.text
   notice.set('experiments',result.summary)
   update('experiments',{...result,candidates,periods,selection:body})
  })
 }
 function delivery(m){
  if(!m.config)return
  const {fields,submit,run,save}=editor('delivery','Schedule a private report',
   'Generate a branded HTML file from saved metrics on this Mac. It stays local until you choose to share it. Scheduling requires PureStudio to be running.')
  const c=m.config,keys=[...c.reports],available=m.available||[]
  const title=input('title',c.title,'text',{required:true,maxLength:90})
  const brand=input('brand',c.brand,'text',{required:true,maxLength:60})
  const accent=input('accent',c.accent,'color')
  const frequency=select('frequency',[['off','Off'],['daily','Daily'],['weekly','Weekly'],['monthly','Monthly']],c.enabled?c.frequency:'off')
  const time=input('time',c.time,'time',{required:true})
  const weekday=select('weekday',['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].map((day,i)=>[String(i),day]),c.weekday)
  const monthday=input('monthday',c.monthday,'number',{min:1,max:31,required:true})
  const week=entry('Day of week',weekday),month=entry('Day of month',monthday),clock=entry('Toronto time',time)
  frequency.onchange=()=>{
   week.hidden=frequency.value!=='weekly';month.hidden=frequency.value!=='monthly';clock.hidden=frequency.value==='off'
   if(month.hidden&&!monthday.checkValidity())monthday.value=c.monthday
   if(clock.hidden&&!time.value)time.value=c.time
  }
  frequency.onchange()
  const source=select('section',[]),list=node('ol','','opSections')
  const add=button('Add section',()=>{if(source.value&&keys.length<16){keys.push(source.value);paint()}})
  function paint(){
   const choices=available.filter(k=>!keys.includes(k)).map(k=>[k,titles[k]||k]).sort((a,b)=>a[1].localeCompare(b[1]))
   options(source,choices)
   add.disabled=!choices.length||keys.length>=16
   list.replaceChildren(...keys.map((key,i)=>{
    const title=titles[key]||key,item=node('li')
    const move=button('↑',()=>{if(i){keys.splice(i,1);keys.splice(i-1,0,key);paint()}})
    const remove=button('×',()=>{keys.splice(i,1);paint()})
    move.disabled=i===0;remove.disabled=keys.length===1
    move.setAttribute('aria-label','Move '+title+' up');remove.setAttribute('aria-label','Remove '+title)
    item.append(node('span',(i+1)+'. '+title),move,remove)
    return item
   }))
  }
  paint()
  const settings=()=>({enabled:frequency.value!=='off',frequency:frequency.value==='off'?c.frequency:frequency.value,
   brand:brand.value.trim(),title:title.value.trim(),accent:accent.value,time:time.value,weekday:Number(weekday.value),
   monthday:Number(monthday.value),reports:keys})
  fields.append(row(entry('Report title',title),entry('Brand',brand),entry('Accent',accent)),
   row(entry('Schedule',frequency),week,month,clock),
   note(m.state.next_at?'Next scheduled slot · '+m.state.next_at+' (Toronto)':'No automatic report scheduled.'),
   node('h3','Sections'),list,bar(entry('Available reports',source),add),
   bar(button('Save settings',null,'primary'),button('Save and generate',()=>{
    if(!fields.form.reportValidity())return
    run(async()=>{
     await request('/delivery',settings())
     try{await request('/delivery/generate',{confirmed:true})}
     catch(e){throw Error('Settings saved. Generation failed. '+e.message)}
     notice.set('delivery','Saved a private HTML report.');await refresh()
    })
   })))
  submit(()=>save(settings(),'Report settings saved.'))
  if(m.inventory?.length){
   const archive=select('archive',m.inventory.map(r=>[r.id,r.created+' · '+r.title+' · '+r.mode]))
   const link=node('a','Download HTML','opLink')
   link.download='Search-Report.html'
   archive.onchange=()=>{link.href='/api/intelligence/delivery/'+encodeURIComponent(archive.value)}
   archive.onchange()
   fields.append(bar(entry('Saved reports',archive),link))
  }
 }
 function references(m){
  const {fields,submit,run,fail}=editor('references','Explore an external link export',
   'Import a file you own from Search Console, Bing, Ahrefs or Semrush. The index separates source-only rows from exact pairs and keeps each domain separate. No sites are contacted during import.')
  const last=m.filters||{}
  const domain= input('domain',last.domain||'getpurelabs.com')
  const file=input('export','','file',{accept:'.csv,.tsv,.txt'})
  const pasted=Object.assign(node('textarea'),{name:'paste',rows:4,maxLength:1048576,placeholder:'Source URL,Target URL'})
  pasted.setAttribute('spellcheck','false')
  const providers=[['gsc','Search Console'],['bing','Bing Webmaster Tools'],['semrush','Semrush'],['ahrefs','Ahrefs'],['generic','Generic CSV']]
  const provider=select('provider',[['auto','Detect format'],...providers])
  const kind=select('origin',[['','All formats'],...providers],last.provider)
  const mode=select('scope',[['domain','Domain and subdomains'],['host','Exact host'],['prefix','URL prefix'],['exact','Exact URL'],['unknown','Destination unknown']],last.mode)
  const target=input('target',last.target||''),source=input('source',last.source||''),phrase=input('phrase',last.phrase||'','search')
  const since=input('since',last.since||'','date'),until=input('until',last.until||'','date')
  target.placeholder='Defaults to property';source.placeholder='publisher.org'
  mode.onchange=()=>{target.disabled=mode.value==='unknown';target.placeholder=['exact','prefix'].includes(mode.value)?'https://getpurelabs.com/guide':'Defaults to property'}
  mode.onchange()
  const importer=node('details')
  importer.open=!m.metrics?.imports
  const page=(last.offset||0)/100+1
  const find=async body=>{
   const report=await request('/references/search',body)
   update('references',{...report,filters:body})
  }
  const ingest=async()=>{
   if(pasted.value.trim()&&file.files.length)return fail('Choose either a file or pasted rows.')
   const data=file.files[0]||(pasted.value.trim()?new Blob([pasted.value.trim()],{type:'application/octet-stream'}):null)
   if(!data||!data.size||data.size>268435456)return fail('Choose a non-empty export up to 256 MiB.')
   const property=domain.value.trim()
   const query=new URLSearchParams({domain:property,provider:provider.value})
   const res=await fetch('/api/intelligence/references/import?'+query,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:data,cache:'no-store',redirect:'error'})
   const result=await res.json()
   if(!res.ok)throw Error(typeof result.detail==='string'?result.detail:'Check the export and try again.')
   notice.set('references',result.new.toLocaleString()+' new records · '+result.skipped+' skipped · '+result.duplicates+' duplicates · '+result.unknown_targets+' missing destinations')
   file.value='';pasted.value=''
   await find({domain:property})
  }
  importer.append(node('summary','Import an export'),note('CSV or TSV · Up to 256 MiB and one million rows per file. Choose a property before importing.'),
   row(entry('File',file),entry('Format',provider)),entry('Or paste CSV with column headers',pasted),bar(button('Import into index',()=>run(ingest),'primary')))
  fields.append(entry('Property',domain),importer,
   row(entry('Match',mode),entry('Destination',target),entry('Source host',source)),
   row(entry('Source or anchor phrase',phrase),entry('Provider',kind),entry('Observed from',since),entry('Through',until)),
   bar(button('Search references',null,'primary'),button('Reset filters',()=>run(()=>find({domain:domain.value.trim()}))),button('Open verification',()=>activate('verification'))))
  submit(()=>find({domain:domain.value.trim(),provider:kind.value,mode:mode.value,target:target.disabled?'':target.value.trim(),
   source:source.value.trim(),phrase:phrase.value.trim(),since:since.value,until:until.value,offset:0,limit:100}))
  const total=m.metrics?.records||0
  if(total>100||page>1){
   const previous=button('Previous 100',()=>run(()=>find({...last,offset:100*(page-2)})))
   const next=button('Next 100',()=>run(()=>find({...last,offset:page*100})))
   previous.disabled=page<=1;next.disabled=page*100>=total
   fields.append(bar(previous,note('Batch '+page+' of '+Math.ceil(total/100)),next))
  }
  const candidates=(m.references||[]).filter(r=>r.kind==='external'&&r.status!=='Reported lost'&&
    (!r.target||/^https:\/\/(www\.)?getpurelabs\.com\//.test(r.target))&&Number.isSafeInteger(r.id))
  if(!candidates.length||last.domain&&last.domain!=='getpurelabs.com')return
  const box=node('details'),list=node('div','','refList'),picked=new Set(),count=note('0 of 50 selected')
  list.setAttribute('role','group');list.setAttribute('aria-label','Reference sources in this batch')
  box.append(node('summary','Verify selected public sources'),note('Choose up to 50 sources from this batch. Each selection allows one public check by the active five-minute VPN plan. Selections expire in seven days. Results require editorial review.'))
  for(const record of candidates){
   const choice=input('source_id',String(record.id),'checkbox')
   const label=node('label','','refChoice'),line=node('span')
   line.append(node('strong',record.source),node('small',record.target||'No destination in the export'))
   label.append(choice,line);list.append(label)
   choice.onchange=()=>{
    if(choice.checked&&picked.size>=50){choice.checked=false;return fail('Check up to 50 sources per selection.')}
    if(choice.checked)picked.add(record.id);else picked.delete(record.id)
    count.textContent=picked.size+' of 50 selected'
   }
  }
  const queue=button('Queue selected sources',()=>run(async()=>{
   if(!picked.size)return fail('Choose at least one source.')
   if(window.protonConfirmed?.()!==true)return fail('Confirm Proton VPN in the sidebar first.')
   const data=await request('/verification',{ids:[...picked],confirm:true,vpn:true})
   notice.set('references',data.queued+' queued · '+data.skipped+' duplicate or deferred')
   await find(last)
  }),'primary')
  box.append(list,bar(count,queue));fields.append(box)
 }
 let poll=null
 function local_answers(m){
  const {fields,submit,run,fail}=editor('local_answers','Sample an installed Ollama model',
   'Runs the listed questions on this Mac. No downloads or paid queries. Local responses stay separate from public AI visibility and editorial links. Inference uses local memory and power.')
  const current=m.config?.model||''
  const model=select('model',[['','Choose a local model'],...(current?[[current,current]]:[])],current)
  const enabled=input('daily','','checkbox',{checked:m.config?.enabled===true})
  const load=button('Find installed models',()=>run(async()=>{
   const r=await request('/local_answers/models',{})
   if(!r.models.length)return fail('No compatible local models were found. Check Ollama on this Mac.')
   options(model,[['','Choose a local model'],...r.models.map(o=>[o.model,o.model+' · '+o.size_mb.toLocaleString()+' MB'])])
   model.value=r.models.some(x=>x.model===current)?current:''
  }))
  const once=button('Run saved model now',()=>run(async()=>{
   if(model.value!==current||enabled.checked!==m.config?.enabled)return fail('Save the selection before running.')
   const result=await request('/local_answers/start',{confirmed:true})
   update('local_answers',result)
  }))
  once.disabled=!current||!m.state?.can_start||m.state?.running===true
  const daily=node('label','','refChoice');daily.append(enabled,node('span','Run once per Toronto day while PureStudio is active'))
  fields.append(row(entry('Local model',model)),daily,bar(load,button('Save selection',null,'primary'),once))
  if(m.state?.running){
   fields.append(note('Test in progress. Results will refresh automatically.'))
   poll=setTimeout(()=>{if(container.dataset.view==='local_answers')void refresh()},9000)
  }
  submit(async()=>{
   if(enabled.checked&&!model.value)return fail('Choose an installed model first.')
   const result=await request('/local_answers/configure',{model:model.value,enabled:enabled.checked})
   notice.set('local_answers',enabled.checked?'Daily local test enabled.':'Daily local test off.')
   update('local_answers',result)
  })
 }
 function searchPanel(m){
  if(!m.sample_providers?.length||!m.suggested_prompts?.length)return
  const box=node('details')
  const provider=select('sampleProvider',m.sample_providers)
  const day=input('day',m.sample_day,'date',{min:'2020-01-01',max:m.sample_day,required:true})
  const form=node('form','','opForm'),fields=node('fieldset')
  const consent=input('confirmed','','checkbox',{required:true})
  const status=note('');status.setAttribute('role','status')
  box.open=!!m.search_panels?.length
  box.append(node('summary','Signed-in AI search samples'))
  fields.append(note('Count distinct URLs in each complete source list. Use only getpurelabs.com and www.getpurelabs.com for Pure. Leave unanswered questions blank. This table stays separate from public citations.'),
    row(entry('Platform',provider),entry('Toronto date',day)))
  const lines=m.suggested_prompts.map(question=>{
   const count=n=>input(n,'','number',{min:0,max:200,step:1})
   const total=count('sources'),pure=count('direct')
   fields.append(node('strong',question),row(entry('Sources listed',total),entry('Pure sources',pure)))
   return {question,total,pure}
  })
  fields.append(entry('I reviewed the source lists for these answers.',consent),
   bar(button('Save search samples',null,'primary')),status)
  form.onsubmit=async e=>{
   e.preventDefault()
   const rows=[]
   for(const {question,total,pure} of lines){
    if(!total.value&&!pure.value)continue
    if(!total.value||!pure.value||+pure.value>+total.value){
     status.textContent='Enter both counts for each answer. Pure sources cannot exceed all sources.';return
    }
    rows.push({question,day:day.value,provider:provider.value,sources:+total.value,direct:+pure.value})
   }
   if(!rows.length){status.textContent='Enter counts for at least one reviewed answer.';return}
   fields.disabled=true
   try{
    const data=await request('/ai/search-samples',{confirmed:consent.checked,rows})
    notice.set('ai',data.added+' signed-in observations saved · '+data.unchanged+' already recorded')
    await refresh({sourceView:'ai'})
   }catch(err){status.textContent=err.message}
   finally{fields.disabled=false}
  }
  form.append(fields);box.append(form);container.append(box)
 }
 function bing(m){
  searchPanel(m)
  const {fields,submit,fail}=editor('ai','Bing AI Performance',m.bing_summary||'No Microsoft data imported.')
  const box=node('details'),start=input('start','','date',{required:true}),end=input('end','','date',{required:true})
  const file=input('bing','','file',{accept:'.csv,.txt'})
  const paste=Object.assign(node('textarea'),{name:'bingCsv',rows:4,maxLength:1048576,placeholder:'Date,Citations',spellcheck:false})
  const href=node('a','Open Bing AI Performance ↗','opLink')
  href.href='https://www.bing.com/webmasters/aiperformance?siteUrl=https://getpurelabs.com'
  href.target='_blank';href.rel='noopener noreferrer'
  box.append(node('summary','Import Bing AI citations'),note('Use complete dates for getpurelabs.com. Export only Date and Citations, or Page and Citations with an optional Date. Use YYYY-MM-DD. Reimporting the same window and format replaces that sample.'),
   row(entry('Start',start),entry('End',end)),entry('CSV up to 2 MiB',file),entry('Or paste CSV with headers',paste),
   bar(button('Save Bing report',null,'primary'),href))
  fields.append(box)
  submit(async()=>{
   if(!box.open)return
   const data=file.files[0]
   if((!!data===!!paste.value.trim())||data?.size>2097152)return fail('Use one CSV up to 2 MiB or paste the rows with headers.')
   const r=await request('/ai/bing',{start:start.value,end:end.value,text:data?await data.text():paste.value.trim()})
   notice.set('ai',r.summary);await refresh({sourceView:'ai'})
  })
 }
 function inspectionHistory(){
  const key='paired_google'
  const {fields,submit}=editor(key,'Google URL Inspection history',
   'Run /suite inspection in paired Admin Studio and save the checks to this Mac, or import the inspection JSON. These records describe the version Google last indexed.')
  const file=input('inspection','','file',{accept:'.json,application/json',required:true})
  fields.append(row(entry('Inspection JSON',file),button('Import checks',null,'primary')))
  submit(async()=>{
   const selected=file.files[0]
   if(!selected||selected.size>1048576)throw Error('Choose an inspection export up to 1 MiB.')
   const result=await request('/inspections/import',{inspections:await selected.text()})
   notice.set(key,result.message)
   await refresh({sourceView:key})
  })
 }
 const helpers={editor,node,entry,row,bar,note,button,input,options,select,request,activate,notice,update,refresh,container}
 const renderers={
  lab:m=>window.PureLab(m,helpers),
  paired_google:inspectionHistory,
  inbox:m=>window.PureWorkbench('inbox',m,helpers),
  portfolio_watch:m=>window.PureWorkbench('portfolio_watch',m,helpers),
  model_panel:m=>window.PureWorkbench('model_panel',m,helpers),
  open_graph:m=>window.PureOpenGraph(m,helpers),
  public_rank:m=>window.PurePublicRank(m,helpers),
  archive_index:m=>window.PureArchiveIndex(m,helpers),
  provider_index:m=>window.PureProviderIndex({container,request,update,refresh},m),
  market_answers:m=>window.PureMarketAnswers(m,helpers),
  ai:bing,references,local_answers,web_index:index,prompts,tasks,experiments,delivery}
 return {render(key,report){
  clearTimeout(poll)
  container.hidden=!Object.hasOwn(renderers,key)
  container.dataset.view=key;container.replaceChildren()
  if(!container.hidden)renderers[key](report)
 }}
}
