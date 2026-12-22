'use strict'
window.PureArchiveIndex=function(m,{editor,node,entry,row,bar,note,button,input,select,request,notice,update}){
 const key='archive_index', saved=m.search||{}, offset=saved.offset||0
 const {fields,submit,run,fail}=editor(key,'Historical URL discovery',
  'Search saved captures or query one public archive. Only index metadata is read. This tool never loads a captured page.')
 const domain=input('domain',saved.domain||'getpurelabs.com','text',{required:true,maxLength:253})
 async function page(start){
  update(key,await request('/archive_index/search',{domain:domain.value.trim(),offset:start}))
 }
 const prev=button('Previous 200',()=>run(()=>page(Math.max(0,offset-200))))
 const next=button('Next 200',()=>run(()=>page(offset+200)))
 prev.disabled=offset===0;next.disabled=offset+200>=(m.metrics?.captures||0)
 fields.append(row(entry('Exact host',domain)),bar(button('Search locally',null,'primary'),prev,next,note('From row '+(offset+1))))
 submit(()=>page(0))
 const details=node('details'),provider=select('provider',[['cc','Common Crawl'],['wayback','Wayback availability']])
 const target=input('target','https://'+domain.value+'/','text',{maxLength:400,spellcheck:false})
 const scope=select('scope',[['prefix','Folder ending in /'],['exact','Exact URL']])
 const collection=input('collection','CC-MAIN-2026-51','text',{maxLength:15})
 const day=input('day','','date',{max:new Date().toISOString().slice(0,10)})
 const cc=row(entry('Scope',scope),entry('Collection ID',collection))
 const wb=row(entry('Nearest date · optional',day))
 const help=note(''), file=input('file','','file',{accept:'.jsonl,.json,.ndjson,.txt'})
 provider.onchange=()=>{
  cc.hidden=provider.value!=='cc';wb.hidden=!cc.hidden
  help.textContent=cc.hidden?'Wayback checks the exact URL. Import a complete availability JSON response.':
   'Common Crawl returns up to 200 results. Import up to 2,000 JSON lines with url, timestamp, status and mime. Only HTML captures with status 200 qualify.'
 }
 provider.onchange()
 async function collect(online){
  const body={provider:provider.value,target:target.value.trim(),confirmed:true}
  if(body.provider==='cc')Object.assign(body,{scope:scope.value,collection:collection.value.trim()})
  else body.day=day.value
  if(online){
   if(!window.protonConfirmed?.())return fail('Confirm Proton VPN before a lookup.')
   body.vpn=true
  }else{
   const f=file.files[0]
   if(!f||f.size>2097152)return fail('Choose a JSON file up to 2 MiB.')
   body.text=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())
  }
  const report=await request('/archive_index/'+(online?'lookup':'import'),body)
  notice.set(key,report.receipt);update(key,report)
 }
 const link=node('a','Common Crawl collection IDs ↗')
 link.href='https://index.commoncrawl.org/collinfo.json';link.target='_blank';link.rel='noopener noreferrer'
 details.append(node('summary','Look up or import public captures'),
  note('Use a public URL without credentials, queries or fragments. One free lookup sends this URL to the selected archive. Manual lookups are limited to one every 30 seconds.'),
  row(entry('Archive',provider),entry('Public URL',target)),cc,wb,help,link,
  bar(button('Look up once',()=>run(()=>collect(true)),'primary')),
  row(entry('Saved index response · UTF-8',file)),bar(button('Import locally',()=>run(()=>collect(false)))))
 fields.append(details)
}
