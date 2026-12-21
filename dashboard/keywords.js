'use strict';
// Local exploration calls the dashboard only. Saved lists never enter a request unless
// the user explicitly moves selected terms into the form and runs a new search.
window.PureKeywords=({container,request,update})=>{
 const make=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n}
 const control=(type,props={})=>Object.assign(make('input'),{type,...props})
 const button=(text,onclick,cls='')=>Object.assign(make('button',text,cls),{type:'button',onclick})
 const select=options=>{
  const n=make('select')
  for(const [key,value] of options)n.add(new Option(value,key))
  return n
 }
 const field=(label,input,cls='')=>{
  const n=make('label',label,cls)
  n.append(input)
  return n
 }
 const details=(title,...contents)=>{
  const n=make('details')
  n.append(make('summary',title),...contents)
  return n
 }
 const message=role=>{const p=make('p');p.setAttribute('role',role);return p}
 const style=make('style',`
 #keywordEditor .kwLine{display:flex;flex-wrap:wrap;align-items:end;gap:10px}
 #keywordEditor :is(label,button,fieldset){margin:0;min-width:0}
 #keywordEditor label{display:grid;gap:5px;font-size:13px;font-weight:500}
 #keywordEditor .kwGrow{flex:1 1 220px}
 #keywordEditor .kwLine label:not(.kwGrow,.kwCheck){flex:0 1 135px}
 #keywordEditor label.kwCheck{display:flex;align-items:center;gap:7px;min-height:34px}
 #keywordEditor input[type=checkbox]{margin:0;width:16px;height:16px}
 #keywordEditor :is(select,input:not([type=checkbox]),textarea){width:100%}
 #keywordEditor fieldset{padding:0;border:0}
 #keywordEditor details{margin:12px 0 0;padding:10px 0 0;border:0;border-top:1px solid var(--line);border-radius:0;background:transparent}
 #keywordEditor summary{color:var(--blue);font-weight:550;cursor:pointer;font-size:13px}
 #keywordEditor details[open] summary{margin-bottom:10px}
 #keywordEditor .kwLists{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(245px,100%),1fr));gap:16px}
 #keywordEditor .kwLists>div{display:flex;flex-direction:column;gap:9px;min-width:0}
 #keywordEditor select[multiple]{height:146px}
 #keywordEditor .kwLists button{font-size:13px;padding:7px 9px;white-space:normal}
 #keywordEditor button:disabled{cursor:default;opacity:.5}
 #keywordEditor .kwDelete{color:#a32b20}
 #keywordEditor :focus-visible{outline:2px solid #0068d5;outline-offset:2px}
 #keywordEditor .kwConfirm{padding:10px;background:var(--wash);border-radius:6px}
 #keywordEditor [hidden]{display:none!important}
 @media print{#keywordEditor{display:none}}
 `)
 container.id='keywordEditor'
 const form=make('form'), fields=make('fieldset'), row=make('div','','kwLine'), more=make('div','','editorGrid')
 form.autocomplete='off'
 const seeds=control('text',{maxLength:500,placeholder:'e.g. research records, data quality'})
 const mode=select([['all','All matches'],['broad','Broad'],['phrase','Phrase'],['exact','Exact'],['related','Related']])
 const country=control('text',{maxLength:2,pattern:'[A-Za-z]{2}',placeholder:'All · US, CA',title:'Two-letter country code or blank'})
 const questions=control('checkbox')
 const check=field('Questions only',questions,'kwCheck')
 check.prepend(questions)
 const submit=make('button','Explore','primary'), reset=button('Clear',()=>{form.reset();form.requestSubmit()})
 submit.type='submit'
 row.append(field('Seed keywords · up to 5',seeds,'kwGrow'),field('Match type',mode),field('Country',country),check,submit,reset)
 const intent=select([['','Any intent'],...['Informational','Navigational','Commercial','Transactional','Unclassified'].map(k=>[k.toLowerCase(),k])])
 const include=control('text',{maxLength:500,placeholder:'All phrases'})
 const exclude=control('text',{maxLength:500,placeholder:'Any phrase'})
 const volume=control('number',{min:0,max:100000000000,step:1,placeholder:'Any volume'})
 const difficulty=control('number',{min:0,max:100,step:'any',placeholder:'0–100'})
 more.append(field('Intent',intent),field('Include',include),field('Exclude',exclude),
             field('Min. volume',volume),field('Max. difficulty',difficulty))
 const info=message('status'), fault=message('alert')
 fields.append(row,details('Advanced filters',more,make('p','Separate phrases with commas. Volume and difficulty filters require measured values.')))
 form.append(fields,info,fault)
 let current=null
 form.onsubmit=async event=>{
  event.preventDefault()
  if(fields.disabled)return
  const query={seed:seeds.value.trim(),mode:mode.value,questions:questions.checked,country:country.value.trim().toUpperCase(),
   intent:intent.value,include:include.value.trim(),exclude:exclude.value.trim(),
   min_volume:volume.value===''?null:volume.valueAsNumber,max_difficulty:difficulty.value===''?null:difficulty.valueAsNumber}
  fault.textContent=''
  for(const key of ['seed','include','exclude']){
   if(!query[key])continue
   const parts=query[key].split(',')
   if(parts.length>5||parts.some(v=>!v.trim())){
    fault.textContent='Enter up to five nonempty phrases per field, separated by commas.'
    ;({seed:seeds,include,exclude})[key].focus()
    return
   }
  }
  const previous=current
  fields.disabled=true;form.setAttribute('aria-busy','true');info.textContent='Searching local reports…'
  try{
   const result=await request('/magic',query)
   if(current!==previous){info.textContent='Reports changed. Run this search again.';return}
   if(!Array.isArray(result?.ideas)||result.error)throw Error()
   await update(result)
   if(current!==result)render(result)
   info.textContent=(result.metrics?.keywords??result.ideas.length).toLocaleString()+' matching keywords.'
  }catch{
   info.textContent=''
   fault.textContent='Could not apply these filters. Check the phrases and try again. Previous results remain visible.'
  }finally{
   fields.disabled=false;form.removeAttribute('aria-busy')
  }
 }
 const key='purestudio.keywords.v1.getpurelabs.com'
 const notice=message('status'),error=message('alert')
 const picker=select([]),name=control('text',{maxLength:64,placeholder:'e.g. Reproducibility'})
 const filter=control('search',{placeholder:'Filter returned ideas',maxLength:250})
 const matches=select([]),saved=select([])
 matches.multiple=saved.multiple=true
 const matchBox=field('Choose ideas',matches),savedBox=field('Saved keywords',saved)
 const custom=make('textarea')
 custom.placeholder='One keyword per line';custom.rows=3;custom.maxLength=100000
 const left=make('div'),right=make('div'),grid=make('div','','kwLists')
 const actions=make('div','','kwLine'),tools=make('div','','kwLine')
 const confirm=make('div','','kwConfirm')
 const cancel=button('Cancel',()=>{confirm.hidden=true;removeList.focus()})
 const destroy=button('Delete permanently',()=>change('delete'),'kwDelete')
 confirm.append(make('p','Delete this list from this browser?'),cancel,destroy);confirm.hidden=true
 const mark=button('Select all shown',()=>{for(const o of matches.options)o.selected=true;states()})
 const add=button('Add to list',()=>change('add'),'primary')
 const use=button('Use as seeds',()=>{
  const values=selected(saved),value=values.join(', ')
  if(!values.length||values.length>5||value.length>500||values.some(k=>k.includes(','))){
   error.textContent='Choose up to five keywords without commas, under 500 characters combined.';return
  }
  seeds.value=value;seeds.focus();error.textContent=''
  info.textContent='Seeds copied. Choose Explore to apply them.'
 })
 const remove=button('Remove selected',()=>change('remove'))
 const removeList=button('Delete list',()=>{confirm.hidden=false;cancel.focus()},'kwDelete')
 const download=button('Export list CSV',()=>{
  const list=active()
  if(!list)return
  try{
   const csv=['keyword',...list.terms.map(t=>'"'+t.replaceAll('"','""')+'"')].join('\r\n')
   const blob=new Blob(['\uFEFF'+csv],{type:'text/csv;charset=utf-8'})
   const link=make('a')
   link.download='pure-keywords.csv';link.href=URL.createObjectURL(blob)
   document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),1000)
  }catch{error.textContent='This browser could not export the list.'}
 })
 actions.append(mark,add);tools.append(use,remove,download,removeList)
 left.append(field('Filter ideas',filter),matchBox,field('Add your own keywords',custom),actions)
 const nameBox=field('New list name',name)
 right.append(field('Save to',picker),nameBox,savedBox,tools,confirm)
 grid.append(left,right)
 const lists=details('Keyword lists',make('p','Adding keywords saves only the list name and terms in this browser on this origin. Anyone using this profile can read them. Clearing site data removes them. Use public terms only.'),
   grid,make('small','Select multiple terms with Shift or Ctrl / ⌘. Save up to 50 lists and 10,000 keywords total.'),notice,error)
 container.replaceChildren(style,form,lists)
 const selected=box=>Array.from(box.selectedOptions,o=>o.value)
 const tidy=s=>s.normalize('NFKC').trim().replace(/\s+/g,' ')
 const safe=(s,n)=>typeof s==='string'&&s.length<=n&&s===tidy(s)&&!!s&&
  !/^[=+@-]|[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff@<>]|:\/\/|(?:api[_ -]?key|token|secret|password)\s*[:=]|\b(?:sk-|ghp_|github_pat_|bearer\s+)\w{10,}|\b[a-z0-9_-]{32,}\b|(?:\d[\s.()-]*){10,}/i.test(s)
 const unique=terms=>Array.from(new Set(terms.map(t=>tidy(t).toLowerCase())))
 let entries=[],raw=null,available=false,ideas=[]
 const active=()=>entries[picker.selectedIndex-1]
 function states(){
  const exists=!!active(),count=saved.selectedOptions.length
  const creating=!exists
  nameBox.hidden=!creating
  add.disabled=!available||(!matches.selectedOptions.length&&!custom.value.trim())
  mark.disabled=!matches.options.length
  remove.disabled=!count;use.disabled=!count||count>5
  download.disabled=!exists;removeList.disabled=!exists
  saved.disabled=!exists
 }
 function choose(){
  confirm.hidden=true
  const words=active()?.terms||[]
  savedBox.firstChild.textContent='Saved keywords · '+words.length.toLocaleString()
  saved.replaceChildren(...words.map(t=>new Option(t,t)))
  states()
 }
 function showLists(target){
  picker.replaceChildren(new Option('Create new list',''),...entries.map(e=>new Option(e.name,e.name)))
  picker.value=target||''
  if(picker.selectedIndex<0)picker.selectedIndex=0
  choose()
 }
 function read(){
  const prior=picker.value
  try{
   raw=window.localStorage.getItem(key)
   if(raw!==null&&raw.length>3000000)throw Error()
   const data=raw===null?[]:JSON.parse(raw)
   if(!Array.isArray(data)||data.length>50||!data.every(e=>e&&safe(e.name,64)&&Array.isArray(e.terms)&&
      e.terms.length&&e.terms.every(t=>safe(t,250)))||data.reduce((n,e)=>n+e.terms.length,0)>10000)throw Error()
   entries=data;available=true;error.textContent=''
  }catch{
   entries=[];available=false
   error.textContent='Saved lists are unavailable. Check browser storage permissions or the saved data. Local search still works.'
  }
  showLists(prior)
 }
 function change(action){
  if(!available)return
  error.textContent=notice.textContent=''
  const before=active(),next=entries.slice(),index=picker.selectedIndex-1
  let target=before?.name||'',detail=''
  if(action==='add'){
   target=before?.name||tidy(name.value)
   if(!safe(target,64)){error.textContent='Enter a short, public list name.';name.focus();return}
   if(!before&&entries.some(e=>e.name.toLowerCase()===target.toLowerCase())){
    error.textContent='That name already exists. Choose the list in Save to.';picker.focus();return
   }
   const batch=unique([...selected(matches),...custom.value.split(/\r?\n/).filter(t=>t.trim())])
   if(!batch.length||!batch.every(t=>safe(t,250))){
    error.textContent='Use public terms up to 250 characters. Remove private details, links and formulas.';return
   }
   const terms=unique([...(before?.terms??[]),...batch])
   const added=terms.length-(before?.terms.length||0)
   if(before)next[index]={name:target,terms}
   else next.push({name:target,terms})
   detail=added?added.toLocaleString()+' added. Duplicates skipped.':'All terms were already saved.'
  }else if(action==='remove'&&before){
   const removal=new Set(selected(saved))
   const terms=before.terms.filter(t=>!removal.has(t))
   if(!terms.length){confirm.hidden=false;cancel.focus();return}
   next[index]={name:target,terms};detail=removal.size+' removed.'
  }else if(action==='delete'&&before){
   next.splice(index,1);target='';detail='List deleted.'
  }else return
  const payload=JSON.stringify(next)
  if(next.length>50||next.reduce((n,e)=>n+e.terms.length,0)>10000||payload.length>3000000){
   error.textContent='List limit reached. Remove terms or lists before adding more.';return
  }
  try{
   if(window.localStorage.getItem(key)!==raw){
    read();error.textContent='Lists changed in another tab. Check the selection and try again.';return
   }
   if(next.length)window.localStorage.setItem(key,payload)
   else window.localStorage.removeItem(key)
  }catch{error.textContent='Could not update browser storage. Check permissions or available space.';return}
  entries=next;raw=entries.length?payload:null
  if(action==='add'){custom.value='';name.value='';matches.selectedIndex=-1}
  showLists(target);notice.textContent=detail
  if(action==='delete')picker.focus()
 }
 function fill(){
  const query=filter.value.trim().toLowerCase()
  const terms=ideas.filter(t=>t.includes(query))
  matchBox.firstChild.textContent='Choose ideas · '+terms.length.toLocaleString()+' of '+ideas.length.toLocaleString()+' returned'
  matches.replaceChildren(...terms.map(t=>new Option(t,t)));states()
 }
 picker.onchange=()=>{notice.textContent='';choose()}
 matches.onchange=saved.onchange=custom.oninput=states
 filter.oninput=fill
 lists.ontoggle=()=>{if(lists.open){read();fill()}}
 function render(data){
  const module=data?.modules?.magic??data
  if(current===module)return
  current=module
  ideas=unique((Array.isArray(module?.ideas)?module.ideas:[]).slice(0,1000)
   .map(r=>r?.keyword).filter(t=>typeof t==='string')).filter(t=>safe(t,250))
  if(lists.open)fill()
 }
 return {render}
}
