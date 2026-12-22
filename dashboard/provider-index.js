'use strict'
window.PureProviderIndex = function({container,request,update},report){
 const key='provider_index', q=report.search||{}, providers=[['wikipedia','Wikipedia'],['ahrefs','Ahrefs'],['semrush','Semrush'],['screamingfrog','Screaming Frog SEO Spider']]
 function node(tag,text='',cls=''){
  const el=document.createElement(tag);el.className=cls;el.textContent=text;return el
 }
 function input(name,value='',type='text',extra={}){
  return Object.assign(node('input'),{name,value,type,...extra})
 }
 function select(name,items,value){
  const el=node('select');el.name=name
  for(const item of items)el.append(Array.isArray(item)?new Option(item[1],item[0]):new Option(item,item))
  if(value!=null)el.value=value
  return el
 }
 function entry(title,control){
  const label=node('label',title);label.append(control);return label
 }
 function group(cls,...items){const el=node('div','',cls);el.append(...items);return el}
 const row=(...items)=>group('ecRow',...items), bar=(...items)=>group('actions',...items)
 const note=text=>node('p',text,'ecNote')
 const form=node('form','','opForm'),fieldset=node('fieldset'),message=note(report.receipt||''),error=note('')
 form.autocomplete='off';message.setAttribute('role','status');error.setAttribute('role','alert')
 form.append(node('h2','Search provider observations'),fieldset,message,error)
 container.append(form)
 let busy=false
 const call=(path,body)=>request('/provider_index/'+path,body)
 async function run(action){
  if(busy)return
  busy=true;fieldset.disabled=true;message.textContent='Working…';error.textContent=''
  try{await action()}catch(err){message.textContent='';error.textContent=err.message}
  finally{busy=false;fieldset.disabled=false}
 }
 function button(text,action,cls=''){
  const el=node('button',text,cls);el.type=action?'button':'submit'
  if(action)el.onclick=()=>run(action)
  return el
 }
 const domain=input('domain',q.domain||'getpurelabs.com','text',{required:true,maxLength:253})
 const source=select('filter',[['','All providers'],...providers],q.provider)
 const term=input('text',q.text||'','search',{placeholder:'Host, path, anchor or keyword fragment',maxLength:250})
 const offset=q.offset||0
 async function search(page=0,receipt=''){
  const result=await call('search',{domain:domain.value.trim(),provider:source.value,text:term.value.trim(),offset:page})
  if(form.isConnected)update(key,{...result,receipt})
 }
 form.onsubmit=e=>{e.preventDefault();run(()=>search())}
 const prev=button('Previous 200',()=>search(Math.max(0,offset-200)))
 const next=button('Next 200',()=>search(offset+200))
 prev.disabled=!offset;next.disabled=(report.metrics?.observations||0)<=offset+200
 fieldset.append(row(entry('Target domain',domain),entry('Provider',source),entry('Search saved rows',term)),
  bar(button('Search locally',null,'primary'),prev,next,note('Results from row '+(offset+1))))
 const details=node('details'),mode=select('mode',[['file','File import'],['api','Single API request']])
 const provider=select('provider',providers,q.provider||'ahrefs')
 const dataset=select('dataset',[['backlinks','Backlinks'],['positions','Google organic positions']])
 const country=input('country','US','text',{maxLength:2})
 const device=select('device',[['desktop','Desktop'],['mobile','Mobile'],['provider','Provider default']])
 const edition=select('edition',['en','fr','de','es','it','nl','pt','ja','zh'])
 const market=row(entry('Country code',country),entry('Device',device)),language=row(entry('Wikipedia edition',edition))
 const day=input('observed','','date',{max:new Date().toISOString().slice(0,10)})
 const file=input('file','','file',{accept:'.csv,.tsv,text/csv,text/tab-separated-values'})
 const attestation=input('public_scan','','checkbox')
 const attestationLabel=entry('I used a public, authorized crawl without sign-in or private data.',attestation)
 const sample=note('')
 async function showReceipt(r){
  source.value=provider.value;term.value=''
  const units=r.actual==null?'':' · '+r.actual+' actual units'
  const text=r.outcome+' · '+r.records+' usable · '+r.changed+' changed · '+r.skipped+' excluded · '+r.duplicates+' duplicates'+units
  message.textContent=text
  await search(0,text)
 }
 const fields=()=>({domain:domain.value.trim(),provider:provider.value,dataset:dataset.value,
  country:country.value.trim().toUpperCase(),device:device.value,language:edition.value})
 const save=button('Import verified export',async()=>{
  const f=file.files[0]
  if(provider.value==='screamingfrog'&&!attestation.checked)throw Error('Confirm this export came from a public crawl before importing.')
  if(!f||f.size>2097152||!day.value)throw Error('Select one CSV or TSV up to 2 MiB and its observation date.')
  const data=new Uint8Array(await f.arrayBuffer())
  const utf=data[0]===255&&data[1]===254?'utf-16le':data[0]===254&&data[1]===255?'utf-16be':'utf-8'
  const text=new TextDecoder(utf,{fatal:true}).decode(data)
  await showReceipt(await call('import',{...fields(),text,observed:day.value,confirmed:true,public_scan:attestation.checked}))
 })
 const local=group('stack',sample,row(entry('Observation date',day),entry('Authorized export',file)),attestationLabel,bar(save))
 const limit=input('limit','100','number',{min:1,max:5000})
 const start=input('start','0','number',{min:0,max:9999999}),startLabel=entry('Semrush rows to skip',start)
 const period=input('period','','date'),periodLabel=entry('Reporting period (optional)',period)
 const budget=input('units','','number',{min:0,placeholder:'Units approved for this request'})
 const budgetLabel=entry('API units approved',budget)
 const info=note(''),license=note('')
 let pending=null
 const plan=button('Review request',async()=>{
  reset()
  const body={...fields(),limit:Number(limit.value),start:startLabel.hidden?0:Number(start.value),
              period:periodLabel.hidden?'':period.value}
  const result=await call('quote',body)
  const paid=result.estimated_units>0
  pending=result.enabled?{...body,units:result.estimated_units}:null
  message.textContent=paid?result.estimated_units+' estimated units · '+result.remaining+' remaining in the local UTC daily budget.':
   'One free HTTPS lookup on '+body.language+'.wikipedia.org for '+body.domain+'.'
  if(!result.enabled)error.textContent='No licensed key or insufficient daily budget. Use a local export.'
  budgetLabel.hidden=!pending||!paid;confirm.hidden=!pending
  if(pending)confirm.textContent=paid?'Use estimated '+result.estimated_units+' units once':'Check Wikipedia once'
 })
 const confirm=button('Confirm request',async()=>{
  if(!pending)throw Error('Review the request first.')
  if(!window.protonConfirmed?.())throw Error('Confirm Proton VPN in the dashboard before requesting data.')
  if(pending.units>0&&budget.value!==String(pending.units))throw Error('Enter the displayed estimate to authorize this one request.')
  const body={...pending,vpn:true,confirmed:true}
  reset()
  await showReceipt(await call('refresh',body))
 })
 const remote=group('stack',info,license,row(entry('Maximum rows',limit),startLabel,periodLabel),bar(plan,budgetLabel,confirm))
 function reset(){
  pending=null;budget.value='';budgetLabel.hidden=confirm.hidden=true
  message.textContent=error.textContent=''
 }
 function sync(){
  reset()
  const wiki=provider.value==='wikipedia',spider=provider.value==='screamingfrog'
  if(wiki){mode.value='api';dataset.value='backlinks'}
  if(spider){mode.value='file';dataset.value='backlinks'}
  const api=mode.value==='api'
  dataset.disabled=wiki||spider;mode.options[0].disabled=wiki;mode.options[1].disabled=spider
  local.hidden=api;remote.hidden=!api
  attestationLabel.hidden=!spider;attestation.checked=false
  const organic=dataset.value==='positions'
  startLabel.hidden=provider.value!=='semrush'
  periodLabel.hidden=!organic
  period.type=provider.value==='semrush'?'month':'date'
  period.max=day.max.slice(0,period.type==='month'?7:10)
  period.value='';start.value='0'
  market.hidden=!organic;language.hidden=!wiki;limit.max=wiki?'500':'5000'
  device.disabled=api&&provider.value==='ahrefs'
  device.options[2].disabled=api&&!device.disabled
  if(device.disabled)device.value='provider'
  else if(api&&device.value==='provider')device.value='desktop'
  sample.textContent=spider?'From the referring site’s crawl, use Bulk Export → Links → All Outlinks or All Inlinks. Include Type, Source and Destination (or From and To). The External summary alone cannot identify the referring page. Only external hyperlinks pointing to the selected domain are saved. Split files over 2 MiB or 50,000 rows and repeat headers.':
   organic?'Include Keyword, Position and URL or Keyword, Current position and Current URL. Use a single country, device and date.':
   'Include Source URL or Referring page URL, plus Target URL. Optional anchor, nofollow, UGC, sponsored and lost columns are supported.'
  info.textContent=wiki?'Free article links from one Wikipedia edition. A match needs independent verification.':
   'One licensed request. No retries or automatic spending. Your provider controls final billing. A failed attempt reserves the estimate.'
  const title=provider.value.toUpperCase()
  license.textContent=wiki||spider?'':'The Mac .env file supports '+title+'_API_KEY and PURESTUDIO_'+title+'_UNIT_LIMIT. Never paste keys into this page.'
 }
 details.append(node('summary','Add observations'),note('Uses the target domain above. Only public HTTPS rows are eligible. Imported records never change editorial counts.'),
   row(entry('Index',provider),entry('Source',mode),entry('Report',dataset)),market,language,local,remote)
 fieldset.append(details)
 for(const control of [domain,limit,country,edition,device,period,start])control.oninput=reset
 for(const control of [mode,provider,dataset])control.onchange=sync
 for(const control of [domain,file])control.addEventListener('change',()=>{attestation.checked=false})
 sync();message.textContent=report.receipt||''
}
