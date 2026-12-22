// Optional local visualisations. Keep server evidence separate from chart state.
;(() => {
  'use strict'
  const style = `
  .peChart{container-type:inline-size;min-width:0;color:var(--ink,#191b23);font-size:13px;line-height:1.4;
    border-top:1px solid var(--line,#dfe3eb);padding-top:16px;font-variant-numeric:tabular-nums}
  .peChart .peHead,.peChart .peKey,.peChart .peFooter,.peChart .peReading{
    display:flex;align-items:center;gap:6px 15px;flex-wrap:wrap;justify-content:space-between}
  .peChart .peHead h3{font-size:15px;font-weight:640;letter-spacing:-.015em;margin:0}
  .peChart .peHead select{font-size:13px;width:auto;max-width:100%;min-width:0}
  .peChart .peBody{font-size:13px;margin-top:12px;overflow-wrap:anywhere}
  .peChart .peKey{justify-content:flex-start;font-size:12px;color:#444d60;margin-bottom:10px}
  .peChart .peKey span,.peChart .peReading span{display:inline-flex;align-items:center;gap:6px}
  .peChart .peKey i{width:9px;height:9px;border-radius:2px}
  .peChart .peFirst{background:#076bcc}
  .peChart .peSecond{background:#af5a09}
  .peChart .peHint,.peChart .peFooter{color:#535f73;font-size:12px;line-height:1.5;margin-top:9px}
  .peChart .peReading{min-height:26px;color:#3f495b;justify-content:flex-start;margin:8px 0}
  .peChart .peReading strong{font-weight:650;color:#141d2e}
  .peChart .peAxis{height:112px;border-bottom:1px solid #cdd6e3;display:flex;align-items:stretch;
    background:repeating-linear-gradient(to bottom,#e6ebf2 0 1px,transparent 1px 25%)}
  #plot .peChart button.pePoint{display:flex;align-items:end;justify-content:center;gap:2px;
    padding:0 2px;min-width:0;flex:1;border:0;border-radius:4px 4px 0 0;background:transparent}
  #plot .peChart button.pePoint.peBreak{border-left:2px dashed #73839a}
  #plot .peChart button.pePoint:is(:hover,[aria-pressed=true]){background:#e3efff99}
  #plot .peChart button:focus-visible{outline:2px solid #165eaa;outline-offset:1px}
  .peChart .pePoint i{flex:1 1 0;max-width:32px;border-radius:3px 3px 0 0}
  .peChart .pePoint .peMissing{font-size:14px;font-weight:600;color:#626e81}
  .peChart .peNav{display:flex;gap:6px}
  #plot .peChart .peNav button{background:white;border:1px solid #c3c9d5;color:#164e91;
    font-size:12px;min-height:30px;padding:4px 9px}
  #plot .peChart .peNav button:enabled:hover{background:#eef6ff}
  .peChart .peRow{display:grid;align-items:center;grid-template-columns:minmax(0,30%) minmax(0,1fr) auto;
    gap:3px 14px;padding:5px 0;font-size:12.5px}
  .peChart .peRow+.peRow{border-top:1px solid #f1f3f7}
  .peChart .peName{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
    color:#30394b;font-weight:530;grid-row:1}
  .peChart .peRow.pePair .peName{grid-row:1/span 2}
  .peChart .peTrack{height:7px;border-radius:4px;background:#eef1f6;overflow:hidden;grid-column:2}
  .peChart .peTrack i{display:block;height:100%;border-radius:4px}
  .peChart .peValue{grid-column:3;min-width:60px;text-align:right}
  @container (max-width:460px){
    .peChart .peRow{grid-template-columns:minmax(0,1fr) auto;gap:1px 10px}
    .peChart .peName,.peChart .peRow.pePair .peName{grid-row:1;grid-column:1/-1}
    .peChart .peTrack{grid-column:1}
    .peChart .peValue{grid-column:2}
    .peChart .peHead select{flex:1 1 100%}
  }
  @media print{.peChart .peNav{display:none}.peChart{break-inside:avoid;print-color-adjust:exact}}
  `
  const el = (tag, cls, text) => {
    const n = document.createElement(tag)
    if (cls) n.className = cls
    if (text != null) n.textContent = text
    return n
  }
  const rows = (list, limit=500) => Array.isArray(list)
    ? list.slice(0,limit).filter(r=>r && typeof r==='object' && !Array.isArray(r)) : []
  const num = v => Number.isFinite(v) && v>=0
  const fmt = new Intl.NumberFormat('en-CA',{maximumFractionDigits:4})
  const show = (v,unit='') => !num(v) ? '—' : (v>0 && v<0.0001 ? '<0.0001' : fmt.format(v))+unit
  const hint = text => el('div','peHint',text)
  const date = d => typeof d==='string' && /^\d{4}-\d\d-\d\d$/.test(d)
  const button = (label, action) => {
    const b = el('button','',label)
    b.type='button'
    b.onclick=action
    return b
  }
  function legend(names) {
    const key=el('div','peKey')
    names.forEach((name,i)=>{
      const part=el('span')
      part.append(el('i',i?'peSecond':'peFirst'),document.createTextNode(name))
      key.append(part)
    })
    return key
  }

  function bars(body,{data, names, note, unit='', max}) {
    const items=data.filter(r=>r.label && r.values.some(num)).slice(0,6)
    if (!items.length) return body.append(hint('No measurements for this selection.'))
    const peak=max || Math.max(...items.flatMap(r=>r.values.filter(num)))
    body.append(legend(names))
    for (const item of items) {
      const row=el('div',item.values.length>1?'peRow pePair':'peRow'), name=el('span','peName',item.label)
      name.title=item.label
      row.append(name)
      item.values.forEach((v,i)=>{
        const track=el('div','peTrack'), value=el('span','peValue',show(v,unit))
        const ink=el('i',i?'peSecond':'peFirst')
        ink.style.width=(num(v) && peak ? 100*v/peak : 0)+'%'
        track.append(ink)
        value.setAttribute('aria-label',names[i]+' '+show(v,unit))
        row.append(track,value)
      })
      body.append(row)
    }
    body.append(hint(note))
  }

  // Equally spaced samples, never interpolate. A dash denotes a missing
  // observation. Keep a common scale while paging to earlier samples.
  function timeline(body,{data,names,note,unit='',max,weekly=false}) {
    const measured=data.flatMap(p=>p.values.filter(num))
    if (!measured.length) return body.append(hint('No measurements for this selection.'))
    const peak = max || Math.max(...measured)
    const limit=Math.max(6, Math.min(26, Math.floor((body.clientWidth||280)/29)))
    let start=Math.max(0,data.length-limit)
    const axis=el('div','peAxis'), detail=el('div','peReading'), footer=el('div','peFooter')
    const range=el('span'), nav=el('div','peNav')
    const back=button('Earlier',()=>{start=Math.max(0,start-limit); paint()})
    const next=button('Later',()=>{start=Math.min(data.length-limit,start+limit); paint()})
    detail.setAttribute('aria-live','polite')
    axis.setAttribute('role','group')
    axis.setAttribute('aria-label','Samples by date. Use arrow keys to inspect values.')
    footer.append(range)
    if (data.length>limit) {nav.append(back,next);footer.append(nav)}
    const key=legend(names)
    key.append(el('span','',peak ? 'Scale 0 – '+show(peak,unit) : 'All measured values are zero'))
    body.append(key,detail,axis,footer,hint(note))
    function paint() {
      const subset=data.slice(start,start+limit)
      axis.replaceChildren()
      back.disabled=start===0
      next.disabled=start+limit>=data.length
      range.textContent=subset.length===1 ? subset[0].day : subset[0].day+'  —  '+subset.at(-1).day
      function inspect(index) {
        const p=subset[index]
        for(const [i,b] of Array.from(axis.children).entries()) {
          b.tabIndex=i===index?0:-1
          b.setAttribute('aria-pressed',String(i===index))
        }
        detail.replaceChildren(el('strong','',p.title||p.day))
        p.values.forEach((v,i)=>{
          const n=el('span','',names[i])
          n.append(el('strong','',show(v,unit)))
          detail.append(n)
        })
      }
      subset.forEach((point,index)=>{
        const b=button('',()=>inspect(index))
        b.className='pePoint'
        if(weekly && point.period==='After' && data[start+index-1]?.period==='Before') b.classList.add('peBreak')
        b.title=[point.title||point.day,...point.values.map((v,i)=>names[i]+' '+show(v,unit))].join(' · ')
        b.setAttribute('aria-label',b.title)
        b.onfocus=()=>inspect(index)
        b.onpointerenter=e=>{if(e.pointerType==='mouse' && !axis.contains(document.activeElement)) inspect(index)}
        b.onkeydown=e=>{
          const move={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:subset.length-1}
          if(!Object.hasOwn(move,e.key))return
          e.preventDefault()
          axis.children[move[e.key]]?.focus()
        }
        point.values.forEach((v,i)=>{
          if(!num(v))return b.append(el('span','peMissing','—'))
          const mark=el('i',i?'peSecond':'peFirst')
          mark.style.height=peak ? 100*v/peak+'%' : '0'
          if(v===0) mark.style.borderTop='2px solid '+(i?'#af5a09':'#076bcc')
          b.append(mark)
        })
        axis.append(b)
      })
      inspect(subset.length-1)
    }
    paint()
  }

  function google(m) {
    const periods=rows(m.periods,2), history=rows(m.history,90)
    const entries=[]
    const current=periods.find(r=>r.period==='current') || history[0]
    for (const [field,title,unit] of [['clicks','Search clicks'],['ctr_pct','Search CTR','%'],
      ['impressions','Impressions'],['sessions','Sessions'],['active_users','Active users']]) {
      const key=['sessions','active_users'].includes(field)?'property':'site'
      if(!current?.[key])continue
      const seen=new Map()
      // History is newest first. Retain only one revision per window.
      for(const row of [...history,...periods]){
        if(row[key]!==current[key] || !date(row.end) || seen.has(row.end))continue
        seen.set(row.end,{day:row.end,values:[row[field]]})
      }
      const data=[...seen.values()].sort((a,b)=>a.day.localeCompare(b.day))
      if(data.some(p=>num(p.values[0]))) entries.push({title,names:[title],data,unit,time:true,
        note:'28-day windows by end date. Latest copy per date, including the prior comparison window. Windows may overlap.'})
    }
    for(const [field,title,unit] of [['clicks','Page clicks'],['ctr_pct','Page CTR','%'],['sessions','Channel sessions']]) {
      const channel=field==='sessions'
      const data=rows(channel?m.channels:m.pages,200).map(r=>({
        label:channel?r.channel:page(r.page),values:[r[field],r['previous_'+field]]
      })).filter(r=>r.label && r.values.every(num)).sort(difference)
      if(data.length)entries.push({title,names:['Current','Previous'],data,unit,
        note:'Largest absolute changes among rows measured in both windows. Detail tables are filtered for privacy.'})
    }
    return ['Google performance',entries]
  }
  const difference=(a,b)=>Math.abs(b.values[0]-b.values[1])-Math.abs(a.values[0]-a.values[1])
  const page=v=>typeof v==='string' ? v.slice(0,500).replace(/^https?:\/\/[^/]+/,'').split(/[?#]/)[0]||'/' : ''
  function references(m) {
    const pub=rows(m.publishers)
    return ['Top imported publishers',[
      ['records','Imported records'],['pairs','Exact pairs'],['unknown_targets','Source only'],
      ['restricted','Reported restrictions'],['reported_lost','Reported losses']
    ].map(([field,title])=>({
      title,names:[title],data:pub.filter(r=>typeof r.publisher==='string' && num(r[field]) && r[field]>0)
        .sort((a,b)=>b[field]-a[field]).map(r=>({label:r.publisher.slice(0,253),values:[r[field]]})),
      note:'Up to six publishers from the filtered preview. Imports may include owned pages, directories and unverified links.'
    }))]
  }
  function verification(m) {
    const buckets=[['review','Needs review'],['restricted','Restricted'],['no_match','No matching evidence'],
      ['unavailable','Unavailable or interrupted']]
    const counts=buckets.map(([key])=>m.metrics?.[key])
    if(!counts.every(num) || !counts.some(Boolean))return ['Recent verification',[]]
    const total=counts.reduce((a,b)=>a+b)
    return ['Recent verification',['Result rows','Share of results'].map((title,i)=>({
      title,names:[title],unit:i?'%':'',max:i?100:undefined,
      data:buckets.map(([,label],k)=>({label,values:[i?100*counts[k]/total:counts[k]]})),
      note:show(total)+' result rows from the last seven days. One page can have several destinations. Queued items are excluded. Editorial credit requires separate review.'
    }))]
  }
  function rendering(m) {
    const pages=rows(m.pages)
    return ['HTML and rendered pages',[
      ['Words','html_words','dom_words'],['Internal links','html_links','dom_links'],['Link turnover','removed','added']
    ].map(([title,a,b],i)=>({
      title,names:i===2?['Removed','Added']:['Response HTML','Rendered DOM'],
      data:pages.filter(r=>num(r[a])&&num(r[b])).map(r=>({label:page(r.url),values:[r[a],r[b]]}))
        .sort(i===2?(x,y)=>y.values[0]+y.values[1]-x.values[0]-x.values[1]:difference),
      note:i===2?'Pages with the most added and removed internal destinations in the preview.':
        'Largest absolute differences in the measured preview. Unmeasured pages are excluded.'
    }))]
  }
  function answers(m) {
    const samples=rows(m.daily,120).filter(r=>date(r.day)).sort((a,b)=>a.day.localeCompare(b.day))
    const complete=r=>[r.measured,r.unmeasured,r.failed].every(num)?r.measured+r.unmeasured+r.failed:null
    return ['Local answer history',[
      ['Brand mentions','mentions','measured','Mentions','Measured'],
      ['Prompt completion','measured',complete,'Measured','Questions'],
      ['URLs in answers','direct','wordpress','Direct','WordPress']
    ].map(([title,a,b,left,right])=>({
      title,names:[left,right],time:true,
      data:samples.map(r=>({day:r.day,values:[r[a],typeof b==='function'?b(r):r[b]]})),
      note:'Latest local model run per Toronto date. Missing days are skipped. Generated URLs do not establish public AI citations.'
    }))]
  }
  function experiments(m) {
    const samples=rows(m.weekly,104).filter(r=>date(r.start)).sort((a,b)=>a.start.localeCompare(b.start))
    if(!samples.length)return ['Page group comparison',[]]
    return ['Daily averages by week',['clicks','impressions'].map(field=>({
      title:field==='clicks'?'Clicks per page':'Impressions per page',names:['Test','Control'],time:true,weekly:true,
      data:samples.map(r=>({day:r.start,period:r.period,title:r.start+' · '+r.period,
        values:[r['test_'+field],r['control_'+field]]})),
      note:'Each column covers one week starting on the selected date. The dashed divider marks the change when visible. Differences alone cannot establish causation.'
    }))]
  }
  const renderers={paired_google:google,references,verification,render_delta:rendering,local_answers:answers,experiments}
  window.PureEvidenceCharts=(view,m,plot)=>{
    if(!plot || !m || m.error || !Object.hasOwn(renderers,view))return
    const [heading,options]=renderers[view](m)
    const charts=options.filter(o=>o.data.some(r=>r.values.some(num)))
    if(!charts.length)return
    const root=el('div','peChart'), header=el('div','peHead'), body=el('div','peBody')
    const picker=el('select')
    picker.setAttribute('aria-label',heading+' chart metric')
    header.append(el('h3','',heading))
    if(charts.length>1){
      charts.forEach((c,i)=>picker.add(new Option(c.title,i)))
      header.append(picker)
    }
    const draw=()=>{
      const config=charts[picker.selectedIndex]||charts[0]
      body.replaceChildren()
      if(config.time)timeline(body,config)
      else bars(body,config)
    }
    picker.onchange=draw
    root.append(el('style','',style),header,body)
    plot.append(root)
    draw()
  }
})()
