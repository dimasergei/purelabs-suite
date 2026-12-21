'use strict'
window.PurePositions=({box,request,refresh})=>{
 const el=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e}
 const form=el('form'),preview=el('div'),submit=el('button','Preview positions')
 const save=el('button','Import reviewed positions'),err=el('p'),status=el('p')
 submit.type='submit';save.type='button';save.className='primary';save.hidden=true
 err.setAttribute('role','alert');status.setAttribute('role','status')
 const row=()=>{const group=el('div');group.className='ecRow';form.append(group);return group}
 const create=(parent,name,title,kind,value='')=>{
  const label=el('label',title),input=el(Array.isArray(kind)?'select':'input')
  if(Array.isArray(kind)){for(const [v,t] of kind)input.add(new Option(t,v))}
  else input.type=kind
  input.name=name;input.required=true
  if(value)input.value=value
  label.append(input);parent.append(label);return input
 }
 form.append(el('p','Use one dated organic export per domain and market. Semrush needs Keyword, Position and URL. Ahrefs needs Keyword, Current position and Current URL. Only the best measured result per keyword is kept.'))
 const first=row()
 create(first,'source','Provider',[['semrush','Semrush'],['ahrefs','Ahrefs']])
 create(first,'domain','Domain','text','getpurelabs.com')
 create(first,'date','Observation date','date')
 const market=row()
 const country=create(market,'country','Country code','text')
 country.pattern='[a-zA-Z]{2}';country.maxLength=2;country.placeholder='US'
 create(market,'location','Location','text','National')
 create(market,'device','Device',[['','Select device'],['desktop','Desktop'],['mobile','Mobile']])
 const depth=create(market,'depth','Search depth','number')
 depth.min=1;depth.max=100
 const file=create(form,'upload','UTF-8 CSV or TSV · up to 2 MiB','file')
 file.accept='.csv,.tsv,.txt'
 const mapping=row()
 const volume=create(mapping,'volume_column','Search volume',[])
 const kd=create(mapping,'difficulty_column','Keyword difficulty',[])
 kd.required=volume.required=false;mapping.hidden=true
 const fill=(node,names)=>{
  const chosen=node.value
  node.replaceChildren(new Option('Skip column',''),...names.map(n=>new Option(n,n)))
  if(names.includes(chosen))node.value=chosen
 }
 let commit=null,generation=0,busy=false
 function reset(){
  generation++;commit=null;save.hidden=true
  preview.replaceChildren();err.textContent=status.textContent=''
 }
 function resetMappings(){mapping.hidden=true;kd.replaceChildren();volume.replaceChildren()}
 form.oninput=reset
 for(const el of [file,form.elements.source])el.onchange=()=>{resetMappings();reset()}
 const receipt=(out)=>{
  fill(volume,out.volume_columns);fill(kd,out.difficulty_columns)
  mapping.hidden=!out.optional_columns.length
  preview.append(el('p',out.notes.join(' ')))
  if(out.optional_columns.length)preview.append(el('p','Select any optional columns above and preview again to include them.'))
  const table=el('table'),wrapper=el('div')
  wrapper.className='ecScroll';table.className='ecPreview'
  const head=el('tr')
  for(const name of ['Keyword','Position','Page','Volume','Difficulty'])head.append(el('th',name))
  table.append(head)
  for(const r of out.preview){
   const line=el('tr')
   for(const value of [r.keyword,r.position,r.url,r.volume,r.difficulty])line.append(el('td',value??'—'))
   table.append(line)
  }
  wrapper.append(table);preview.append(wrapper)
 }
 form.onsubmit=async e=>{
  e.preventDefault()
  if(busy)return
  reset();const id=generation
  try{
   busy=submit.disabled=true
   const data=Object.fromEntries(new FormData(form)),f=data.upload
   if(!f.size||f.size>2*1024*1024)throw Error('Choose a nonempty export up to 2 MiB.')
   delete data.upload;data.depth=Number(data.depth)
   data.text=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())
   if(id!==generation)return
   const out=await request('/positions/export',data)
   if(id!==generation)return
   status.textContent=out.message;receipt(out)
   commit=data;save.hidden=false
  }catch(e){if(id===generation)err.textContent=e.message}
  finally{busy=submit.disabled=false}
 }
 save.onclick=async()=>{
  if(busy||!commit)return
  const id=generation
  try{
   busy=save.disabled=submit.disabled=true
   const out=await request('/positions/export',{...commit,confirm:true})
   if(id===generation){reset();resetMappings();form.reset();status.textContent=out.message}
   await refresh()
  }catch(e){if(id===generation)err.textContent=e.message}
  finally{busy=save.disabled=submit.disabled=false}
 }
 form.append(submit,err,status,preview,save)
 box.append(form)
 return {show(visible){
  if(!visible&&!box.hidden){reset();resetMappings();form.reset();box.open=false}
  box.hidden=!visible
 }}
}
