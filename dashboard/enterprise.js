'use strict'
// Local report controls. Imported values are always rendered as text.
window.PureEnterprise=({container,focus,request,refresh,format,label,activate,update})=>{
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n}
 const add=(...items)=>container.append(...items)
 const button=(text,fn,cls='')=>{const b=el('button',text,cls);b.type='button';b.onclick=fn;return b}
 const input=(value,type='text')=>{const i=el('input');i.type=type;i.value=value;i.required=true;return i}
 const select=(values,current)=>{
  const box=el('select')
  for(const [v,name] of values)box.add(new Option(name,String(v)))
  if(current!=null&&values.some(([v])=>String(v)===String(current)))box.value=current
  return box
 }
 const field=(name,c)=>{const l=el('label',name);l.append(c);return l}
 const row=(...items)=>{const r=el('div','','ecRow');r.append(...items);return r}
 const caption=s=>el('p',s,'ecNote')
 const controls=(title,submit,run,...parts)=>{
  const form=el('form'),b=el('button',submit,'primary'),err=el('p')
  err.setAttribute('role','alert')
  form.append(...parts,b,err)
  form.onsubmit=async event=>{
   event.preventDefault()
   if(b.disabled)return
   err.textContent='';b.disabled=true
   try{await run()}catch(e){err.textContent=e.message}finally{b.disabled=false}
  }
  add(el('h2',title),form)
 }
 const notice=el('p','','actionNote')
 notice.setAttribute('role','status')
 let last='',busy=false
 function header(mods){
  const top=mods.priorities?.queue?.[0],pulse=mods.pulse
  const text=el('div')
  text.append(el('h2',top?.action||'Page priorities'),caption(top?.url||'Assess saved crawl and performance data by URL.'))
  const actions=el('div','','actions')
  const alerts=pulse?.metrics?.alerts
  actions.append(button('Page priorities',()=>activate('priorities')),button(alerts?alerts+' alerts':'Alerts & history',()=>activate('pulse')))
  const bar=el('div','','bar')
  bar.append(text,actions);focus.replaceChildren(bar);focus.hidden=false
 }
 function priorities(m){
  const cards=el('div','','ecList')
  for(const r of m.queue.slice(0,4)){
   const a=el('a',r.url)
   if(/^https:\/\/(?:www\.)?getpurelabs\.com\//.test(r.url)){a.href=r.url;a.target='_blank';a.rel='noopener noreferrer'}
   const target=el('div')
   target.append(el('strong',r.action),a,caption(r.next_step))
   const line=el('div','','ecItem')
   line.append(el('span',String(r.score),'ecScore'),target)
   cards.append(line)
  }
  if(cards.childElementCount)add(el('h2','Top actions by review score'),cards)
  else add(el('h2','Page evidence'),caption('Start with an eligible educational page in a saved crawl or Search Console pages export.'),button('Search Console',()=>activate('console')))
 }
 function maps(m){
  const choices=m.queries.filter(q=>q.grid_id!=null)
  if(!choices.length){add(el('h2','Map grid'),caption('Import observations below to see local positions. Unmeasured cells stay blank.'));return}
  const pick=select(choices.map(q=>[q.grid_id,[q.market,q.query,q.domain,q.source,q.date,'Top '+q.depth].join(' · ')]))
  const panel=el('div')
  function draw(){
   const q=choices[pick.selectedIndex], cells=new Map(m.grid.filter(c=>c.grid_id===q.grid_id).map(c=>[c.row+','+c.col,c]))
   const grid=el('div','','ecGrid')
   grid.style.gridTemplateColumns='repeat('+q.size+',minmax(0,1fr))'
   grid.style.maxWidth=Math.min(640,q.size*70)+'px'
   const readout=el('p','Choose a square for its details.','ecNote')
   readout.setAttribute('role','status')
   for(let r=1;r<=q.size;r++)for(let col=1;col<=q.size;col++){
    const c=cells.get(r+','+col),p=c?.position,at='Row '+r+', column '+col+' · '
    const value=v=>v==null?'outside top '+q.depth:'position '+v
    const detail=at+(c?value(p)+(c.state==='unpaired'?' · no matched grid':' · previously '+value(c.previous_position)+' · '+c.state):'unmeasured')
    const b=button(!c?'·':p??'–',()=>{readout.textContent=detail},!c?'empty':p==null?'outside':p<=3?'top3':p<=10?'top10':'other')
    b.title=detail;b.setAttribute('aria-label',detail)
    b.onfocus=b.onmouseenter=()=>{readout.textContent=detail}
    grid.append(b)
   }
   const wrap=el('div','','ecScroll');wrap.append(grid)
   panel.replaceChildren(caption(q.observed+' observed · '+q.missing+' unmeasured · '+q.top_3+' in top 3'+(q.comparable?' · compared with '+q.previous_date:'')),
    wrap,readout,caption('Green 1–3  ·  Blue 4–10  ·  Amber 11+  ·  Dash outside search depth  ·  Dot unmeasured'))
  }
  pick.onchange=draw;draw()
  add(el('h2','Local visibility'),field('Market, query and site',pick),panel)
 }
 function social(m){
  const groups=new Map()
  for(const r of m.channels){
   const id=JSON.stringify([r.source,r.platform,r.channel,r.date])
   if(!groups.has(id))groups.set(id,[])
   groups.get(id).push(r)
  }
  if(!groups.size){add(el('h2','Engagement benchmark'),caption('Use a consistent engagement definition for each source. Compare profiles on the same platform, channel and week.'));return}
  const pick=select([...groups.keys()].map(k=>[k,JSON.parse(k).join(' · ')])),chart=el('div','','ecList')
  function draw(){
   const data=[...groups.get(pick.value)].sort((a,b)=>(b.engagements??-1)-(a.engagements??-1))
   const max=Math.max(1,...data.map(r=>r.engagements||0))
   chart.replaceChildren()
   for(const d of data.slice(0,15)){
    const line=el('div'),bar=el('div','','bar'),meter=el('progress')
    bar.append(el('strong',d.domain),el('span',d.engagements==null?'Incomplete week':format(d.engagements)+' engagements'+(d.change==null?'':' · '+(d.change>0?'+':'')+format(d.change)+' vs prior week')))
    line.append(bar)
    if(d.engagements!=null){meter.max=max;meter.value=d.engagements;meter.setAttribute('aria-label',d.domain+' weekly engagements');line.append(meter)}
    chart.append(line)
   }
  }
  pick.onchange=draw;draw()
  add(el('h2','Seven-day engagement'),field('Source, platform, channel and week ending',pick),chart,caption('Up to 15 profiles shown. Open Channels below for the full report.'))
 }
 function release(m){
  const choices=m.crawls.map(r=>[r.id,'#'+r.id+' · '+r.host+' · '+r.created+(r.render_js?' · JS':' · HTML')+(r.limited?' · limited':'')])
  if(choices.length<2){add(el('h2','Choose two completed crawls'),caption('Save two HTTPS crawls with the same rendering mode. Compare production with staging, or two production releases.'));return}
  const a=select(choices,m.baseline_id??choices[1][0]),b=select(choices,m.candidate_id),ap=input(m.baseline_prefix||'/'),bp=input(m.candidate_prefix||'/')
  const query=()=>({baseline_id:+a.value,candidate_id:+b.value,baseline_prefix:ap.value,candidate_prefix:bp.value})
  controls('Compare saved releases','Compare pages',async()=>{
   update('release',await request('/release/compare',query()))
  },caption('Map equivalent directories by relative path. Refresh restores the default comparison.'),
   row(field('Baseline crawl',a),field('Candidate crawl',b)),row(field('Baseline directory',ap),field('Candidate directory',bp)))
  const paging=m.pagination
  if(paging?.pages>1){
   const bar=el('div','','actions'),issue=el('p')
   issue.setAttribute('role','alert')
   const pair={baseline_id:m.baseline_id,candidate_id:m.candidate_id,baseline_prefix:m.baseline_prefix,candidate_prefix:m.candidate_prefix}
   const buttons=[]
   function reset(){
    for(const [b,page] of buttons)b.disabled=page<1||page>paging.pages
   }
   for(const [title,offset] of [['Previous release page',-1],['Next release page',1]]){
    const page=paging.page+offset
    const b=button(title,async()=>{
     if(Object.keys(pair).some(k=>query()[k]!==pair[k])){
      issue.textContent='Compare pages again to apply your new selection.';return
     }
     for(const [other] of buttons)other.disabled=true
     try{update('release',await request('/release/compare',{...pair,page}))}
     catch(e){issue.textContent=e.message}finally{reset()}
    })
    buttons.push([b,page]);bar.append(b)
   }
   reset()
   add(caption('Release detail '+paging.page+' of '+paging.pages+' · '+format(paging.totals.pages)+' public pages · Summary covers all pages.'),bar,issue)
  }
 }
 function audit(m){
  const lookup=m.publisher_page,query=input(lookup?.query||'','search')
  query.required=false;query.maxLength=253;query.placeholder='All saved publishers'
  async function load(term,page){
   const result=await request('/backlink_audit/browse',{query:term,page})
   const {results,...meta}=result
   update('backlink_audit',{...m,publisher_page:meta,matching_pairs:results})
  }
  controls('Find publisher evidence','Search saved pairs',()=>load(query.value.trim(),1),
   field('Publisher domain or part of a name',query))
  if(lookup){
   const bar=el('div','','actions'),issue=el('p')
   issue.setAttribute('role','alert')
   for(const [title,sign] of [['Previous pairs',-1],['Next pairs',1]]){
    const next=lookup.page+sign
    const btn=button(title,async()=>{
     btn.disabled=true
     try{await load(lookup.query,next)}catch(e){issue.textContent=e.message}finally{btn.disabled=false}
    })
    btn.disabled=next<1||next>lookup.pages;bar.append(btn)
   }
   add(caption(format(lookup.pairs)+' pairs · page '+lookup.page+' of '+lookup.pages+
    (lookup.pairs?' · See Matching pairs below.':' · Other tables still show site totals.')),bar,issue)
   for(const note of lookup.notes)add(caption(note))
   if(!lookup.pairs)return
  }
  const source=lookup?m.matching_pairs:[...m.domains,...m.decisions]
  const hosts=[...new Set(source.map(r=>r.publisher||r.domain).filter(Boolean))].sort()
  if(!hosts.length){add(el('h2','Review referring domains'),caption('Import a backlink file or check saved evidence first. Review labels never alter links or outreach eligibility.'),button('Backlink Gap',()=>activate('links')));return}
  const publisher=select(hosts.map(h=>[h,h]))
  const decision=select([['','Choose a decision'],['monitor','Monitor'],['review','Review'],['allow','Allow'],['ignore','Ignore'],['clear','Remove label']])
  decision.required=true
  const current=caption('')
  publisher.onchange=()=>{
   decision.value=''
   current.textContent='Current label · '+(source.find(r=>r.publisher===publisher.value)?.decision||'unreviewed')
  }
  publisher.onchange()
  controls('Review a publisher','Save decision',async()=>{
   const name=publisher.value
   await request('/backlink_audit/decision',{publisher:name,decision:decision.value})
   notice.textContent='Review saved for '+name+'. Search again to view updated evidence.'
   await refresh()
  },caption('This is a local label. It has no effect on link credit, search engines or publisher exclusions.'),row(field('Publisher',publisher),field('Review label',decision)),current)
 }
 function history(m){
  const config=m.config,enabled=input('', 'checkbox')
  enabled.checked=config.enabled;enabled.required=false
  const toggle=el('label','','check')
  toggle.append(enabled,el('span','Capture once a day while PureStudio is running'))
  const numeric=(key,min,max,step=1)=>{const c=input(config[key],'number');c.min=min;c.max=max;c.step=step;return c}
  const percent=numeric('change_pct',1,100,0.1),count=numeric('min_count',1,1000000),points=numeric('points',0.1,100,0.1)
  const capture=button('Save snapshot',async()=>{
   if(busy)return
   busy=capture.disabled=true
   try{
    const result=await request('/pulse/capture',{confirmed:true})
    notice.textContent=result.reason
    await refresh()
   }catch(e){notice.textContent=e.message}finally{busy=capture.disabled=false}
  },'primary')
  const line=el('div','','bar');line.append(el('h2','Local snapshots'),capture)
  add(line,caption('Toronto time · '+(m.state.last_capture?'Last saved '+m.state.last_capture:'No baseline saved')+'. Snapshots use saved reports only.'))
  const rows=m.trends
  if(rows.length){
   const mode=select([...new Set(rows.map(r=>r.mode))].map(k=>[k,k==='manual'?'Manual':'Daily']))
   const figure=el('div'),metric=el('select')
   function plot(){
    const k=metric.value
    const selected=rows.filter(r=>r.mode===mode.value).slice(0,60).reverse()
    const values=selected.filter(r=>typeof r[k]==='number')
    figure.replaceChildren()
    if(!values.length){figure.append(caption('No measurements for this selection.'));return}
    figure.append(caption('Latest measured value · '+format(values.at(-1)[k],k)+' · '+values.at(-1).captured_at))
    if(values.length>1&&values.length===selected.length){
     const chart=el('div')
     figure.append(chart)
     Pure.chart(chart,values.map(r=>({label:r.captured_at.replace('T',' ').slice(0,19),value:r[k]})),{label:label(k),unit:k.endsWith('_pct')?'%':'',height:128,min:0})
    }else if(values.length!==selected.length)figure.append(caption('The history table shows gaps in this series.'))
   }
   function options(){
    const group=rows.filter(r=>r.mode===mode.value).slice(0,60)
    const keys=[...new Set(group.flatMap(r=>Object.keys(r)))].filter(k=>k!=='snapshot'&&group.some(r=>typeof r[k]==='number'))
    metric.replaceChildren(...keys.map(k=>new Option(label(k),k)));plot()
   }
   mode.onchange=options;metric.onchange=plot
   add(row(field('Capture mode',mode),field('Metric',metric)),figure);options()
  }
  controls('Alert settings','Save settings',async()=>{
   await request('/pulse/configure',{enabled:enabled.checked,change_pct:+percent.value,min_count:+count.value,points:+points.value})
   notice.textContent='Settings saved for future captures.'
   await refresh()
  },toggle,caption('Both count thresholds must be met. From zero, only the minimum count applies. Rates use percentage points.'),
    row(field('Count change (%)',percent),field('Minimum count change',count),field('Rate change (points)',points)))
 }
 const renderers={priorities,pulse:history,maps,social,release,backlink_audit:audit}
 return {render(view,m,modules){
  if(view!==last){notice.textContent='';last=view}
  if(view==='overview')header(modules)
  container.replaceChildren()
  container.hidden=!(Object.hasOwn(renderers,view)&&!m.error&&m.metrics)
  if(container.hidden)return
  renderers[view](m);add(notice)
 }}
}
