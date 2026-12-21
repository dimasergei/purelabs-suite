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
   notice.set(key,message);await refresh()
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
  const source=select('source',[['CSV','Search Console CSV'],['Google','Saved Google sync']],last.source||periods[0]?.source||'CSV')
  const detail=note(''),pages=select('candidate',[]),test=area('test',last.test),control=area('control',last.control)
  const urls=el=>el.value.split(/\r?\n/).map(v=>v.trim()).filter(Boolean)
  const add=el=>{
   const next=pages.value
   if(!next)return fail('Select a URL first.')
   if([...urls(test),...urls(control)].includes(next))return fail('This page is already assigned.')
   el.value=[...urls(el),next].join('\n')
   el.focus()
  }
  source.onchange=()=>{
   const p=periods.find(v=>v.source===source.value)
   detail.textContent=p?[p.previous_period,p.current_period,p.eligible_pages+' eligible pages'].join(' · '):
    'No matching Pages comparison saved. Import two adjacent periods or use existing Google data.'
   options(pages,[['','Choose a page from the earlier period'],...candidates.filter(c=>c.source===source.value).map(c=>[c.url,c.previous_impressions+' impressions · '+c.url])])
  }
  source.onchange()
  fields.append(row(entry('Saved data',source),entry('Baseline pages',pages)),detail,
   bar(button('Add to test',()=>add(test)),button('Add to control',()=>add(control))),
   row(entry('Test pages',test),entry('Control pages',control)),
   bar(button('Compare groups',null,'primary'),button('Clear analysis',()=>update('experiments',null)),
    button('Open Search Console',()=>activate('console'))))
  submit(async()=>{
   const body={source:source.value,test:urls(test),control:urls(control)}
   const result=await request('/experiments',body)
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
 const renderers={web_index:index,prompts,tasks,experiments,delivery}
 return {render(key,report){
  container.hidden=!Object.hasOwn(renderers,key)
  container.dataset.view=key;container.replaceChildren()
  if(!container.hidden)renderers[key](report)
 }}
}
