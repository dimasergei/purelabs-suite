'use strict';
// Keep the draft in the editor only. A new review runs on explicit submit.
window.PureWriting=({container,request,update})=>{
 const el=(tag,text='',name='')=>{
  const n=document.createElement(tag)
  n.textContent=text
  if(name)n.className=name
  return n
 }
 const style=el('style',`
 #writingEditor form{display:grid;gap:13px}
 #writingEditor .writingGrid{display:grid;grid-template-columns:minmax(0,1fr) minmax(140px,22%);gap:12px}
 #writingEditor .writingPair{grid-template-columns:repeat(2,minmax(0,1fr))}
 #intel #writingEditor label{display:grid;gap:5px;margin:0;align-content:start}
 #writingEditor label span{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:4px}
 #intel #writingEditor :is(input,select,textarea){width:100%;font-weight:400}
 #intel #writingEditor textarea{line-height:1.55;resize:vertical}
 #intel #writingEditor #writingText{padding:12px;font-size:15px;min-height:140px}
 #intel #writingEditor button{margin:0}
 #writingEditor small{font-weight:400;color:var(--muted);font-size:12px}
 #writingEditor .writingCount{font-variant-numeric:tabular-nums}
 #writingEditor .writingControls{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
 #writingEditor .writingControls small{margin-left:auto;max-width:100%}
 #writingEditor :is(input,select,textarea,button):focus-visible{outline:2px solid var(--blue);outline-offset:2px}
 #writingEditor :is([role=status],[role=alert]):empty{display:none}
 @media(max-width:680px){#writingEditor .writingGrid{grid-template-columns:minmax(0,1fr)}
 #writingEditor .writingControls small{width:100%;margin-left:0}}
 @media print{#writingEditor{display:none!important}}
 `)
 const form=el('form')
 form.autocomplete='off'
 form.spellcheck=false
 form.setAttribute('aria-label','Review a draft')
 const field=(name,label,kind,limit,placeholder)=>{
  const wrapper=el('label'),caption=el('span',label),input=el(kind)
  input.id='writing'+name
  input.autocomplete='off'
  input.spellcheck=false
  if(limit)input.maxLength=limit
  if(placeholder)input.placeholder=placeholder
  wrapper.htmlFor=input.id
  wrapper.append(caption,input)
  return {wrapper,caption,input}
 }
 const title=field('Title','Page title','input',200,'What should readers learn?')
 const audience=field('Audience','Audience','select')
 for(const [key,label] of [['general','General readers'],['students','Students'],['technical','Technical readers']]){
  audience.input.add(new Option(label,key))
 }
 const keywords=field('Keywords','Target phrases','textarea',1600,'Primary phrase first, then up to 14 related phrases')
 const description=field('Description','Meta description','textarea',400,'Summarize what the page helps readers do.')
 keywords.caption.append(el('small','Comma or line separated'))
 keywords.input.rows=description.input.rows=2
 const draft=field('Text','Draft','textarea',50000,'Paste plain text or Markdown. Use # for a heading and [label](URL) for a link.')
 draft.input.required=true
 draft.input.rows=8
 const counters=[title,description,draft].map(({caption,input})=>{
  const counter=el('small','','writingCount')
  caption.append(counter)
  return ()=>{
   const length=input.value.length.toLocaleString()+' / '+input.maxLength.toLocaleString()
   if(input!==draft.input){counter.textContent=length;return}
   const n=(input.value.match(/[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)*/gu)||[]).length
   counter.textContent=n.toLocaleString()+(n===1?' word':' words')+' approx. · '+length
  }
 })
 const top=el('div','','writingGrid'),meta=el('div','','writingGrid writingPair')
 top.append(title.wrapper,audience.wrapper)
 meta.append(keywords.wrapper,description.wrapper)
 const actions=el('div','','writingControls')
 const submit=el('button','Analyze draft','primary'),clear=el('button','Clear draft')
 submit.type='submit'
 clear.type='button'
 submit.setAttribute('aria-keyshortcuts','Control+Enter Meta+Enter')
 submit.title='Analyze with Ctrl+Enter or ⌘+Enter'
 const help=el('small','Local review only. Drafts are unsaved. Up to 2,500 lines.')
 help.id='writingHelp'
 draft.input.setAttribute('aria-describedby',help.id)
 actions.append(submit,clear,help)
 const status=el('div'),error=el('div')
 status.setAttribute('role','status')
 error.setAttribute('role','alert')
 form.append(top,meta,draft.wrapper,actions,status,error)
 container.replaceChildren(style,form)
 let generation=0,reviewed=false,pending=false
 function sync(){
  for(const count of counters)count()
  submit.disabled=pending||!draft.input.value.trim()
  submit.textContent=pending?'Analyzing…':'Analyze draft'
  form.setAttribute('aria-busy',String(pending))
 }
 function changed(){
  generation++
  pending=false
  status.textContent=error.textContent=''
  sync()
  if(reviewed){reviewed=false;update({})}
 }
 form.addEventListener('input',changed)
 form.addEventListener('keydown',event=>{
  if((event.ctrlKey||event.metaKey)&&event.key==='Enter'&&!event.isComposing){
   event.preventDefault()
   if(!submit.disabled)form.requestSubmit()
  }
 })
 clear.onclick=()=>{
  form.reset()
  changed()
  draft.input.focus()
 }
 form.onsubmit=async event=>{
  event.preventDefault()
  if(pending||!draft.input.value.trim())return
  const id=++generation
  pending=true
  status.textContent=error.textContent=''
  sync()
  try{
   const result=await request('/writing',{
    text:draft.input.value,title:title.input.value,description:description.input.value,
    keywords:keywords.input.value,audience:audience.input.value
   })
   if(id!==generation)return
   reviewed=true
   update(result)
   status.textContent=result.summary||'Review complete.'
  }catch(err){
   if(id===generation)error.textContent=err?.message||'The draft could not be reviewed.'
  }finally{
   if(id===generation){pending=false;sync()}
  }
 }
 // Also clear restored fields when the browser puts the page in its back/forward cache.
 window.addEventListener('pagehide',()=>{form.reset();changed()})
 sync()
 return {render(data){
  reviewed=Boolean(data?.metrics?.words)
  if(!reviewed)status.textContent=''
  sync()
 }}
}
