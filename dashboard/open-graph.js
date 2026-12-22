'use strict'
// Estimate only the current pass. Phases use different units and may run at very different rates.
function graphPassMeter(){
 let samples=[],stage
 return (job,now=performance.now())=>{
  const bytes=job.received!=null,units=Number(bytes?job.received:job.rows||0)
  const total=bytes&&Number.isSafeInteger(job.total_bytes)&&job.total_bytes>0?job.total_bytes:null
  const percent=total?100*units/total:Number(job.percent||0)
  const last=samples.at(-1)
  if(!job.active||stage!==job.stage||!last||last.bytes!==bytes||now-last.now>20000||
     total!==last.total||units<last.units||percent<last.percent)samples=[]
  stage=job.stage
  if(!job.active)return job.finished_at?'Finished '+new Date(1000*job.finished_at).toLocaleString():''
  samples.push({now,units,percent,bytes,total})
  while(samples.length>1&&now-samples[0].now>60000)samples.shift()
  const first=samples[0],seconds=(now-first.now)/1000
  const parts=[bytes&&!total?'File size unknown':(total&&units<total?Math.min(99.9,percent):percent).toFixed(1)+'% of this pass']
  if(seconds>=9){
   if(samples.every(x=>x.units===units))parts.push('No progress for '+Math.floor(seconds)+'s')
   else if(samples.slice(-4).some(x=>x.units!==units)){
    const rate=(units-first.units)/seconds
    parts.push(bytes?(rate/1048576).toFixed(2)+' MiB/s':Math.round(rate).toLocaleString()+' rows/s')
    const change=percent-first.percent
    // Percent is rounded for display. A byte pass may spend many samples on one tenth.
    const left=bytes?(total&&total>units?(total-units)/rate:0):
     (change>=0.2&&percent<100?(100-percent)*seconds/change:0)
    if(left>0&&Number.isFinite(left)){
     const minutes=Math.ceil(left/60),hours=Math.floor(minutes/60),rest=minutes%60
     const duration=[hours?hours+' h':'',rest?rest+' min':''].filter(Boolean).join(' ')
     parts.push('About '+duration+' left in this pass')
    }
   }
  }
  return parts.join(' · ')
 }
}
window.PureOpenGraph=function(m,{editor,node,entry,row,bar,note,button,input,select,request,notice,update}){
 const key='open_graph',call=(path,body={})=>request('/'+key+'/'+path,body)
 const {fields,run,submit}=editor(key,'Compare referring domains','Open an online report or compare saved evidence. Both work without a bulk download.')
 const q=m.search||{},runs=m.runs||[],active=m.domains||[],release='cc-main-2026-sep-oct-nov'
 const status=note(''),scan=node('details'),timer=node('progress')
 const speed=note(''),meter=graphPassMeter()
 timer.setAttribute('aria-label','Current Common Crawl pass')
 status.setAttribute('role','status');timer.max=100
 const link=node('a','Common Crawl release and domain graph downloads')
 link.href='https://www.commoncrawl.org/blog/host--and-domain-level-web-graphs-september-october-and-november-2026'
 link.target='_blank';link.rel='noopener noreferrer'
 const available=m.releases||[],releases=select('release',available.length?available.map(r=>[r.release,r.release+' · '+(r.bytes/1073741824).toFixed(2)+' GiB']):[['','No local file pair detected']])
 const target=input('domain',m.quick_links?.[0]?.domain||active[0]?.domain||'getpurelabs.com','text',{maxLength:253})
 const peers=input('peers',(m.quick_links||active).slice(1).map(r=>r.domain).join(', '),'text',{maxLength:1300,placeholder:'example.org, example.net'})
 let current=m.job||{}
 const auth=input('confirmed','','checkbox'),keyed=(job)=>{
  current=job
  const saved=Number(job.saved_bytes||0),retry=Number(job.retry_at||0)*1000
  const paused=retry>Date.now()
  discard.hidden=job.active||(!saved&&!job.resume_error)
  if(!job.active)discard.disabled=false
  status.textContent=[job.stage,job.resume_error?'Check or discard the saved transfer.':'',saved?(saved/1048576).toFixed(1)+' MiB saved for verification':'',paused?'Retry after '+new Date(retry).toLocaleString():'',job.active?(job.received!=null?(job.received/1048576).toFixed(0)+' MiB':Number(job.rows||0).toLocaleString()+' rows processed in this pass'):'',job.error||''].filter(Boolean).join(' · ')
  timer.hidden=!job.active
  if(job.received==null)timer.value=job.percent||0
  else if(job.total_bytes)timer.value=100*job.received/job.total_bytes
  else timer.removeAttribute('value')
  speed.textContent=meter(job)
  speed.hidden=!speed.textContent
  stop.hidden=!job.active;if(!job.active)stop.disabled=false;start.disabled=job.active||!available.length
  download.textContent=saved?'Resume download and scan':'Download and scan once'
  download.disabled=job.active||job.resume_error||paused||available.some(r=>r.release===release)
 }
 const poll=async job=>{
  if(!status.isConnected)return
  keyed(job)
  if(job.active)setTimeout(async()=>{
   if(!status.isConnected)return
   try{await poll(await call('status'))}catch(e){status.textContent=e.message+' · Refresh to check progress.'}
  },3000)
  else if(job.run_id){
   const data=await call('search',{run_id:job.run_id})
   if(status.isConnected)update(key,data)
  }
 }
 const start=button('Scan local graph',()=>run(async()=>{
  if(!auth.checked)throw Error('Confirm the authorized files before scanning.')
  const job=await call('start',{domain:target.value.trim(),release:releases.value,confirmed:true,
   peers:peers.value.split(',').map(v=>v.trim()).filter(Boolean)})
  auth.checked=false;await poll(job)
 }),'primary')
 const consent=input('authorize_8gb','','checkbox')
 const download=button('Download and scan once',()=>run(async()=>{
  if(!consent.checked)throw Error('Confirm the large download first.')
  if(!window.protonConfirmed?.())throw Error('Confirm Proton VPN in the dashboard.')
  const job=await call('download',{domain:target.value.trim(),release,confirmed:true,authorize_8gb:true,vpn:true,
   peers:peers.value.split(',').map(v=>v.trim()).filter(Boolean)})
  consent.checked=false;await poll(job)
 }))
 const stop=button('Cancel job',()=>run(async()=>{await call('cancel',{confirmed:true});stop.disabled=true}))
 const discard=button('Discard saved transfer',()=>run(async()=>{
  if(!window.confirm('Discard saved download bytes? Completed graph files and reports will be kept.'))return
  keyed(await call('discard',{confirmed:true}))
 }))
 const refresh=button('Check local files',()=>run(async()=>update(key,await call('search',m.run_id?{run_id:m.run_id}:{}))))
 const online=(label,url)=>{
  const a=node('a',label,'opLink')
  a.href=url;a.target='_blank';a.rel='noopener noreferrer'
  return a
 }
 const quick=async()=>{
  const data=await call('search',{kind:'quick',domain:target.value.trim(),
   peers:peers.value.split(',').map(v=>v.trim()).filter(Boolean)})
  if(status.isConnected)update(key,{...m,job:current,...data})
 }
 fields.append(bar(online('Google links for Pure ↗','https://search.google.com/search-console/links?resource_id=https%3A%2F%2Fgetpurelabs.com%2F'),
  online('Ahrefs free backlink checker ↗','https://ahrefs.com/backlink-checker')),
  note('Google shows a sample for the verified property. Enter any public domain in the free checker. Results stay on those sites.'),
  row(entry('Exact domain',target),entry('Up to 5 peers, comma separated',peers)),
  bar(button('Compare saved links',()=>run(quick),'primary'),online('Import an export','#references')),
  note('Reads Reference index, Backlink Gap and finished graph summaries. No network requests to providers or new scan.'))
 if(m.quick_links?.length){
  for(const r of m.quick_links){
   const values=[['Reference index',r.reference_domains],['Backlink Gap',r.gap_domains],['Historical graph',r.graph_domains]]
    .filter(([,n])=>n!=null).map(([label,n])=>label+' '+n.toLocaleString())
   fields.append(note(r.domain+' · '+(values.length?values.join(' · '):r.coverage)))
  }
  fields.append(note(m.quick_summary))
 }
 scan.open=false
 scan.append(node('summary','Optional full Common Crawl scan · about 8 GB'),link,
  note('Allow 10 GiB for the Sep–Nov 2026 download, including saved bytes. Keep the Mac awake and Proton VPN active. The scan may take hours. After an interruption, confirm again to verify and resume saved bytes. A changed file or missing server validator can require a fresh download. The scan itself restarts.'),
  entry('I authorize a one-time Common Crawl download of about 8 GB (7.6 GiB) and a local scan.',consent),bar(download,discard),
  node('h3','Use existing files'),note('Keep the two original compressed files in data/common-crawl/ inside purelabs-suite.'),
  node('code',release+'-domain-vertices.txt.gz'),node('br'),node('code',release+'-domain-edges.txt.gz'),
  note('Click Check local files after copying. Scanning can take hours. Keep the Mac awake and allow extra disk space. Cancel discards pending results and leaves earlier runs intact.'),
  row(entry('Local release',releases),refresh),
  entry('I have the complete, authorized files for this release.',auth),bar(start))
 fields.append(status,timer,speed,bar(stop),scan)
 const rank=m.prospect_page||{}, panel=node('details')
 panel.open=!!rank.page
 const lookup=select('prospect_scan',[['','Backlink Gap imports only'],...runs
  .filter(r=>r.domain==='getpurelabs.com')
  .map(r=>[r.run_id,r.release+' · '+r.scanned_at.slice(0,19)+' UTC'])],
  rank.run_id??(active[0]?.domain==='getpurelabs.com'?m.run_id:''))
 const rankPage=page=>run(async()=>{
  const {publisher_prospects,...prospect_page}=await call('search',{kind:'prospects',run_id:lookup.value,page})
  if(status.isConnected)update(key,{...m,job:current,quick_links:[],quick_sources:[],publisher_prospects,prospect_page})
 })
 panel.append(node('summary','Rank publisher prospects'),
  note('Review sites that reference at least two competitors. Combine saved Backlink Gap imports with one historical Pure scan. No sites are contacted.'),
  row(entry('Evidence',lookup),button('Rank publishers',()=>rankPage(1),'primary')))
 if(rank.page){
  if(rank.focus_measured===false)panel.append(note('Pure was absent from this graph. These sites overlap competitors. Coverage of Pure is unknown.'))
  const prev=button('Previous publishers',()=>rankPage(rank.page-1)), next=button('More publishers',()=>rankPage(rank.page+1))
  prev.disabled=rank.page<=1;next.disabled=rank.page>=rank.pages
  lookup.oninput=()=>{prev.disabled=true;next.disabled=true}
  panel.append(note(rank.total.toLocaleString()+' publishers for review · Page '+rank.page+' of '+rank.pages+
    ' · '+(rank.release||'Imports only')),bar(prev,next),
    note('Ordered by distinct competitors, then agreement between sources and unflagged import coverage. Up to ten peer examples per publisher. Verify the actual page and editorial terms before acting. No backlink credit.'))
 }
 fields.append(panel)
 if(runs.length){
  const history=select('run',runs.map(r=>[r.run_id,r.domain+' · '+r.release+' · '+r.scanned_at.slice(0,19)+' UTC']),m.run_id)
  const query=input('query',q.query||'','search',{maxLength:253,placeholder:'Referring domain fragment'})
  const kind=select('kind',[['all','All and peer gaps'],['shared','Shared'],['exclusive','Focus only']],q.kind)
  const show=async page=>{
   const next=await call('search',{run_id:history.value,query:query.value.trim(),kind:kind.value,page})
   if(status.isConnected)update(key,next)
  }
  const page=q.page||1,prev=button('Previous 200',()=>run(()=>show(page-1))),next=button('Next 200',()=>run(()=>show(page+1)))
  prev.disabled=page===1;next.disabled=page>=(m.pages||1)
  for(const control of [history,query,kind])control.oninput=()=>{prev.disabled=true;next.disabled=true}
  fields.append(row(entry('Saved scan',history),entry('Show',kind),entry('Find a domain',query)),
   bar(button('View comparison',null,'primary'),prev,next,note('Page '+page+' of '+(m.pages||1))))
  submit(()=>show(1))
 }else submit(quick)
 keyed(m.job||{})
 if(m.job?.active)poll(m.job)
}
