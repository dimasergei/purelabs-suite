'use strict'
window.PurePublicRank=function(m,{editor,node,entry,row,bar,note,button,input,select,request,notice,update}){
 const key='public_rank',main='getpurelabs.com',majestic='Majestic Million'
 const {fields,submit,run,fail}=editor(key,'Global domain rankings',
  'Compare '+main+' and up to nine other public domains. These lists measure popularity or graph centrality. They do not measure traffic, authority scores or verified editorial links.')
 const peers=input('domains',(m.targets||[]).filter(h=>h!==main).join(', '),'text',{placeholder:'example.com, example.org',maxLength:2450,spellcheck:false})
 const source=select('source',[majestic,['CC WebGraph','CC WebGraph · experimental']])
 const consent=input('confirmed','','checkbox'), description=node('span')
 const choice=(box,label)=>{const item=node('label','','refChoice');item.append(box,label);return item}
 const consentLabel=choice(consent,description)
 source.onchange=()=>{
  consent.checked=false
  description.textContent=source.value===majestic?
   'Download the full public Majestic CSV and match these names locally. Up to two downloads in 24 hours.':
   'Send the listed domain names to CustomDatasets for public Common Crawl graph metrics. Only recognized, dated records will be saved.'
 }
 source.onchange()
 peers.oninput=()=>{consent.checked=false}
 function hosts(){
  const values=[...new Set([main,...peers.value.toLowerCase().split(/[\s,]+/).filter(Boolean)])]
  if(values.length>10||values.some(h=>!/^[a-z0-9.-]+\.[a-z]{2,63}$/.test(h)))throw Error('Use up to nine public domain names without URL paths.')
  return values
 }
 const done=result=>{notice.set(key,result.checks?.[0]?.outcome||'Rankings saved.');update(key,result)}
 fields.append(row(entry('Compare with',peers),entry('Public source',source)),consentLabel,bar(button('Refresh rankings',null,'primary')))
 submit(async()=>{
  if(!window.protonConfirmed?.())return fail('Confirm Proton VPN in the sidebar first.')
  if(!consent.checked)return fail('Confirm this public request first.')
  done(await request('/public_rank/refresh',{source:source.value,domains:hosts(),vpn:true,confirmed:true}))
 })
 const graph='CC host graph'
 const details=node('details'),kind=select('kind',[majestic,'Tranco',[graph,'Common Crawl · host counts']])
 const file=input('list','','file',{accept:'.zip,.csv'}),day=input('day','','date',{max:new Date().toISOString().slice(0,10)})
 const authorized=input('authorized','','checkbox')
 const dateEntry=entry('List date',day),guide=note('')
 kind.onchange=()=>{
  const counts=kind.value===graph
  authorized.checked=false
  dateEntry.hidden=day.disabled=counts
  guide.textContent=counts?
   'Use the Common Crawl host annotation export with columns surt_host_name, crawl, hcrank10, webgraph_outdegree, webgraph_indegree in that order. Each crawl ID supplies the period. Only selected hosts are saved. Leading www is folded into the host. Blank count pairs are skipped. ':
   'Choose the original Majestic Million CSV with headers, or a permitted Tranco rank,domain CSV without headers. Start at rank one. A partial list cannot establish absence.'
  if(counts)guide.append(link('Export instructions','https://github.com/commoncrawl/cc-index-annotations#quick-start'))
 }
 kind.onchange()
 file.onchange=()=>{authorized.checked=false}
 const importList=button('Import local list',()=>run(async()=>{
  const f=file.files[0],counts=kind.value===graph
  if(!f||f.size>160*1024*1024||!authorized.checked)return fail('Choose a file up to 160 MiB and confirm permission.')
  if(!counts&&(!day.value||!day.validity.valid))return fail('Choose the snapshot date.')
  const headers={'Content-Type':'application/octet-stream','X-Rank-Hosts':hosts().join(','),
   'X-Rank-Source':kind.value,'X-Authorized':'yes'}
  if(!counts)headers['X-Rank-Date']=day.value
  const res=await fetch('/api/intelligence/public_rank/import',{method:'POST',headers,body:f,cache:'no-store',redirect:'error'})
  const result=await res.json()
  if(!res.ok)throw Error(result.detail||'Could not import this ranking.')
  done(result)
 }))
 details.append(node('summary','Import a ranking list or host counts from disk'),
  note('Choose one CSV or a ZIP containing one CSV. Maximum 160 MiB compressed and expanded.'),
  row(entry('File source',kind),dateEntry,entry('CSV or ZIP',file)),guide,
  choice(authorized,node('span','I have permission to use this list for this purpose. Tranco may require separate permission for commercial use.')),bar(importList))
 const credit=note('Selected ranks and counts from ')
 function link(label,href){const a=node('a',label);a.href=href;a.target='_blank';a.rel='noopener noreferrer';return a}
 credit.append(link('Majestic Million © Majestic','https://majestic.com/reports/majestic-million/'),' · ',
  link('CC BY 3.0','https://creativecommons.org/licenses/by/3.0/'),' · ',
  link('CustomDatasets WebGraph','https://customdatasets.com/webgraph/api/'),' · ',link('Tranco','https://tranco-list.eu/'))
 fields.append(details,credit)
}
