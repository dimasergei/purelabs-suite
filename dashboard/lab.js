'use strict'
window.PureLab=function(m,{editor,node,row,bar,note,entry,input,select,button,notice,request,update}){
 const key='lab'
 const {fields,submit,run}=editor(key,'Performance and accessibility',
  'Compare Lighthouse measurements for the same page and test profile. Analyze saved crawls separately for markup and content overlap.')
 const history=m.history||[], audits=m.audits||[]
 const metrics=[['performance','Performance'],['accessibility','Accessibility'],['lcp_ms','Largest contentful paint'],
  ['cls','Cumulative layout shift'],['tbt_ms','Total blocking time'],['fcp_ms','First contentful paint'],
  ['speed_index_ms','Speed index'],['best_practices','Best practices'],['seo','SEO']]
 function chart(){
  const groups=new Map()
  for(const record of history){
   const id=record.url+' · '+record.profile
   if(!groups.has(id))groups.set(id,[])
   groups.get(id).push(record)
  }
  const profiles=Array.from(groups.keys())
  const profile=select('lab_profile',profiles.map((id,i)=>[i,id.replace('https://getpurelabs.com','')]))
  const measure=select('lab_measure',metrics)
  const figure=node('figure'),title=node('div'),drawing=node('div'),caption=node('figcaption')
  figure.style.cssText='margin:0;background:var(--wash);padding:16px;border-radius:12px;min-width:0'
  caption.style.cssText='font-size:12px;color:var(--muted);margin-top:8px;overflow-wrap:anywhere'
  figure.setAttribute('aria-live','polite')
  figure.append(title,drawing,caption)
  function render(){
   const source=groups.get(profiles[Number(profile.value)])
   const k=measure.value,name=measure.selectedOptions[0].textContent
   const points=source.slice(0,24).reverse()
   const score=['performance','accessibility','best_practices','seo'].includes(k)
   const suffix=score?' / 100':k.endsWith('_ms')?' ms':''
   const format=value=>value==null?'Unmeasured':value.toLocaleString(undefined,{maximumFractionDigits:4})+suffix
   const last=points.at(-1),previous=points.at(-2)
   const value=node('strong',format(last[k]))
   value.style.cssText='font-size:25px;letter-spacing:-.03em;font-variant-numeric:tabular-nums'
   const stamp=r=>r.measured_at.slice(0,16).replace('T',' ')+' UTC'
   title.replaceChildren(value,note(name+' · '+stamp(last)))
   drawing.replaceChildren()
   const measured=points.filter(r=>r[k]!=null)
   if(!measured.length){
    caption.textContent='No saved measurements for this metric and profile.'
    return
   }
   const max=score?100:Math.max(.001,...measured.map(r=>r[k]))
   const plot=node('div')
   plot.style.cssText='display:flex;align-items:end;justify-content:center;gap:clamp(2px,1vw,10px);height:112px;border-bottom:1px solid var(--line);background:repeating-linear-gradient(to top,transparent 0,transparent 27px,var(--line) 28px)'
   plot.setAttribute('role','img')
   plot.setAttribute('aria-label',name+' · '+points.map(r=>stamp(r)+' '+format(r[k])).join(' · '))
   for(const r of points){
    const item=node('span')
    item.style.cssText='width:100%;max-width:45px;border-radius:5px 5px 0 0'
    item.title=stamp(r)+' · '+format(r[k])
    item.style.height=r[k]==null?'0':Math.max(1,100*r[k]/max)+'%'
    item.style.background=r===last?'#0758a8':'#5486b5'
    plot.append(item)
   }
   const dates=bar(node('small',points[0].measured_at.slice(0,10)),node('small',last.measured_at.slice(0,10)))
   dates.style.justifyContent='space-between'
   drawing.append(plot)
   if(points.length>1)drawing.append(dates)
   caption.textContent=previous?
    'Previous run '+format(previous[k])+' · '+points.length+' runs in date order · Scale from 0 to '+(score?'100':format(max))+'.':
    'Import a second report for this profile to compare results.'
  }
  profile.onchange=()=>{
   const records=groups.get(profiles[Number(profile.value)])
   for(const option of measure.options)option.disabled=!records.some(r=>r[option.value]!=null)
   if(measure.selectedOptions[0]?.disabled)measure.value=[...measure.options].find(o=>!o.disabled).value
   render()
  }
  measure.onchange=render
  fields.append(row(entry('Page and test profile',profile),entry('Metric',measure)),figure)
  profile.onchange()
 }
 if(history.length)chart()
 const file=input('lab_report','','file',{accept:'.json,application/json'})
 const upload=node('details')
 upload.open=!history.length
 upload.append(node('summary','Import a Lighthouse report'),
  note('Choose a JSON export for a public getpurelabs.com page, up to 16 MiB. The local server keeps scores, timings, failed check IDs and counts. Screenshots and page excerpts are discarded.'),
  bar(entry('Lighthouse JSON',file),button('Import report',null,'primary')))
 fields.append(upload)
 const cli=node('details')
 cli.append(node('summary','Run Lighthouse from Terminal'),
  note('With Chrome and Lighthouse already installed, open the suite folder in Terminal. Confirm Proton VPN is active before starting a live mobile homepage test.'),
  node('code','./venv/bin/python -m site_auditor.lab_runner --vpn'),
  note('Add --device desktop for a desktop test or --days 7 for seven daily runs. Leave Terminal open and the VPN connected. Refresh this report after each test.'))
 fields.append(cli)
 submit(async()=>{
  const f=file.files[0]
  if(!f||!f.size||f.size>16*1024*1024)throw Error('Choose a Lighthouse JSON file up to 16 MiB.')
  const response=await fetch('/api/intelligence/lab/import',{method:'POST',body:f,
   headers:{'Content-Type':'application/json'},cache:'no-store',redirect:'error'})
  const result=await response.json()
  if(!response.ok)throw Error(result.detail||'Could not save the report.')
  notice.set(key,result.receipt)
  update(key,result)
 })
 const section=node('section')
 section.style.cssText='border-top:1px solid var(--line);padding-top:15px'
 section.append(node('h3','Crawl diagnostics'),
  note('Review JSON-LD, accessible names and similar titles, descriptions and headings. Analysis reads saved pages only.'))
 if(audits.length){
  const chosen=select('lab_audit',audits.map(r=>[r.id,'Audit '+r.id+' · '+r.created+' UTC · '+r.checked+' pages']),m.coverage?.[0]?.audit)
  const analyze=button('Analyze saved crawl',()=>run(async()=>{
   const result=await request('/lab/analyze',{audit_id:Number(chosen.value)})
   notice.set(key,result.summary)
   update(key,result)
  }))
  section.append(bar(entry('Completed audit',chosen),analyze))
  if(m.coverage?.length){
   const coverage=m.coverage[0],summary=node('ul','','opSections')
   for(const [label,count] of [['Pages checked',coverage.pages],['Structured data findings',m.metrics.schema_findings],
     ['Accessibility findings',m.metrics.markup_findings],['Similar page pairs',m.metrics.similar_pairs]]){
    const item=node('li')
    item.append(node('span',label),node('strong',count==null?'—':count.toLocaleString()))
    summary.append(item)
   }
   section.append(note('Results for audit '+coverage.audit+' · Review individual URLs in the tables below.'),summary)
   const matches=m.metrics.matched_search_pages
   section.append(note(matches?matches+' pages matched local search reports. Open Search visibility to compare the dates and evidence.':
    'No exact URL matches in the saved Google and Bing reports.'))
   if(m.metrics.matched_landing_pages) section.append(note(m.metrics.matched_landing_pages+' distinct audited URLs have GA4 landing page measurements. Check the date on each row.'))
   const google=node('a','Google reports'),bing=node('a','Bing AI citations'),analytics=node('a','GA4 landing pages')
   analytics.href='#analytics'
   google.href='#paired_google'
   bing.href='#ai'
   section.append(bar(google,analytics,bing))
   if(coverage.partial_schema||coverage.malformed||coverage.reached_page_limit)
    section.append(note('Some records were incomplete. See Coverage for the limits reached.'))
  }
 }else{
  const link=node('a','Open Site Audit','opLink')
  link.href='/audit'
  section.append(note('Complete a Pure homepage audit to enable analysis.'),link)
 }
 fields.append(section)
}
