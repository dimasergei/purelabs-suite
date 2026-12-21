'use strict';
// All chart marks and filter choices come from the local observation panel.
window.PurePerception = ({container,request,update}) => {
 const node=(tag,text='',cls='')=>{
  const e=document.createElement(tag)
  e.className=cls;e.textContent=text
  return e
 }
 const list=v=>Array.isArray(v)?v:[]
 const pct=x=>Number.isFinite(x)?x.toLocaleString(undefined,{maximumFractionDigits:2})+'%':'—'
 const valid=x=>Number.isFinite(x)&&x>=0&&x<=100
 const site='getpurelabs.com'
 const palette=['#0073dd','#8755c9','#007e6a','#d46119','#be3c70','#396286','#5b741e','#584ab4','#984941','#4b6983']
 const style=node('style',`
 .bpReport{min-width:0;container-type:inline-size}
 .bpReport *{box-sizing:border-box}
 .bpReport .bpScope{display:grid;gap:10px;align-items:end;grid-template-columns:repeat(auto-fit,minmax(min(142px,100%),1fr))}
 #intel .bpReport label{display:grid;gap:5px;min-width:0;margin:0;font-size:12px;font-weight:550}
 #intel .bpReport select{width:100%;min-height:37px}
 .bpReport :is(button,input,select,summary):focus-visible{outline:3px solid #207ad0;outline-offset:2px}
 .bpReport .bpRivals{padding:0;background:none;border:0;margin:12px 0}
 .bpReport .bpRivals summary{cursor:pointer;color:var(--blue);font-size:13px}
 .bpReport .bpChecks{display:grid;gap:2px 10px;grid-template-columns:repeat(auto-fit,minmax(min(175px,100%),1fr));max-height:155px;overflow:auto;padding:4px}
 #intel .bpReport .bpChecks label{display:flex;align-items:center;gap:8px;overflow-wrap:anywhere;min-height:32px;cursor:pointer;font-weight:450}
 #intel .bpReport input[type=checkbox]{width:16px;height:16px;flex-shrink:0;margin:0}
 .bpReport .bpButtons{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
 #intel .bpReport .bpButtons button{margin:0;min-height:36px}
 .bpReport .bpContent{margin-top:16px;padding-top:15px;border-top:1px solid var(--line)}
 .bpReport .bpGrid{display:grid;grid-template-columns:minmax(245px,1.35fr) minmax(275px,1fr);gap:30px;align-items:start}
 .bpReport .bpChart{position:relative;height:196px;margin:20px 20px 37px 46px;border:1px solid var(--line);background-color:#fbfcfe}
 .bpReport .bpTick{position:absolute;color:var(--muted);font-size:11px;font-weight:450;white-space:nowrap}
 .bpReport .bpX{bottom:-26px;transform:translateX(-50%)}
 .bpReport .bpY{left:-11px;transform:translate(-100%,50%)}
 .bpReport .bpLine{position:absolute;background:var(--line)}
 .bpReport .bpBubble{position:absolute;transform:translate(-50%,50%);border-radius:50%;opacity:.64;border:1px solid white}
 .bpReport .bpBubble.selected{opacity:1;box-shadow:0 0 0 2px #19263e;z-index:1}
 .bpReport .bpAxis{font-size:12px;color:var(--muted)}
 .bpReport .bpBrands{max-height:240px;overflow-y:auto;padding:3px}
 #intel .bpReport .bpBrand{width:100%;display:grid;grid-template-columns:minmax(0,1fr) 60px 75px;text-align:right;align-items:center;gap:4px;white-space:normal;border:none;background:transparent;padding:9px 6px;font-size:12px;min-height:38px;margin:0}
 #intel .bpReport .bpBrand:hover{background:#f2f5f9}
 #intel .bpReport .bpBrand[aria-pressed=true]{background:#e7f2ff;color:#005dbb}
 #intel .bpReport .bpBrand:first-child{color:var(--muted);min-height:28px;padding-top:4px}
 .bpReport .bpBrand>span:first-child{text-align:left;overflow-wrap:anywhere}
 .bpReport .bpDot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}
 .bpReport .bpStack{display:flex;height:10px;margin:9px 0;overflow:hidden;border-radius:4px}
 .bpReport .bpTones{display:flex;gap:8px 16px;flex-wrap:wrap;font-size:12px;color:var(--muted)}
 .bpReport .bpDetail{margin-top:14px;overflow-wrap:anywhere}
 .bpReport .bpDetail strong{font-size:14px;font-weight:600}
 @container(max-width:615px){.bpReport .bpGrid{grid-template-columns:minmax(0,1fr);gap:6px}}
 @media print{.bpReport .bpButtons,.bpReport .bpChecks{display:none}.bpReport .bpBrands{max-height:none;overflow:visible}.bpReport{print-color-adjust:exact}}
 `)
 const root=node('section','','bpReport'),form=node('form'),fields=node('div','','bpScope')
 root.setAttribute('aria-label','Brand performance comparison')
 form.setAttribute('aria-label','Filter brand observations')
 const specs={provider:['AI platform','All platforms'],location:['Location','All locations'],language:['Language','All languages'],week:['Week starting','All weeks']}
 const selectors={}
 for(const [key,[name]] of Object.entries(specs)){
  const label=node('label',name),select=node('select')
  select.name=key;selectors[key]=select;label.append(select);fields.append(label)
 }
 const rivals=node('details','','bpRivals'),summary=node('summary'),checks=node('div','','bpChecks')
 rivals.append(summary,node('p','Select up to nine rivals to compare only answers reviewed for every selected brand. Leave all unchecked to include all available panels.'),checks)
 const buttons=node('div','','bpButtons'),apply=node('button','Apply filters','primary'),reset=node('button','Reset'),status=node('small'),error=node('p')
 apply.type='submit';reset.type='button';status.setAttribute('role','status');error.setAttribute('role','alert')
 buttons.append(apply,reset,status);form.append(fields,rivals,buttons,error)
 const content=node('div','','bpContent')
 root.append(style,form,content);container.replaceChildren(root)
 let focused=site,serial=0,last=null,applied=null
 const choices=()=>Array.from(checks.querySelectorAll('input:checked'),c=>c.value)
 function count(){
  const n=choices().length
  summary.textContent=n?'Competitors · '+n+' of 9 selected':'Competitors · All tracked brands'
  for(const c of checks.querySelectorAll('input'))c.disabled=!c.checked&&n>=9
 }
 function dirty(){count();status.textContent='Apply filters to update the report.'}
 form.onchange=dirty
 function options(data){
  for(const [k,select] of Object.entries(selectors)){
   const value=select.value
   const values=list(data.options?.[k])
   select.replaceChildren(new Option(specs[k][1],''),...values.map(v=>new Option(v,v)))
   if(values.includes(value))select.value=value
  }
  const prior=new Set(choices())
  checks.replaceChildren(...list(data.options?.rivals).map(name=>{
   const label=node('label'),c=node('input')
   c.type='checkbox';c.value=name;c.checked=prior.has(name)
   label.append(c,document.createTextNode(name));return label
  }))
  rivals.hidden=!checks.childElementCount;count()
 }
 function detail(box,row){
  box.replaceChildren(node('strong',row.brand+' · '+row.mentions+' '+(row.mentions===1?'mention':'mentions')+' in '+row.answers+' '+(row.answers===1?'answer':'answers')))
  if(!row.mentions){box.append(node('p','Sentiment unmeasured for this brand.'));return}
  const bar=node('div','','bpStack'),tones=node('div','','bpTones')
  bar.setAttribute('aria-hidden','true')
  for(const [key,label,color] of [['favorable','Favorable','#00816f'],['general','General','#8392aa'],['mixed','Mixed','#d88609'],['negative','Negative','#c84154']]){
   if(!Number.isFinite(row[key])||row[key]<0)continue
   const slice=node('span'),dot=node('i','','bpDot'),name=node('span')
   slice.style.width=(100*row[key]/row.mentions)+'%'
   slice.style.backgroundColor=dot.style.backgroundColor=color
   bar.append(slice);name.append(dot,label+' '+row[key]);tones.append(name)
  }
  box.append(bar,tones)
 }
 function draw(data){
  content.replaceChildren(node('h2','Share of voice vs. sentiment'))
  const all=list(data.brand_performance)
  if(!all.length){
   content.append(node('p',data.error|| (applied?'No reviewed answers match these filters. Reset to show all panels.':'Import reviewed public answers to compare brand mentions and sentiment.')))
   return
  }
  const rows=all.slice(0,10)
  const pure=all.find(r=>r.brand===site)
  if(pure&&!rows.includes(pure))rows[rows.length-1]=pure
  const measured=rows.filter(r=>valid(r.voice_pct)&&valid(r.favorable_pct))
  const grid=node('div','','bpGrid'),plot=node('div'),chart=node('div','','bpChart')
  const legend=node('div','','bpBrands'),title=node('div','','bpBrand'),split=node('div','','bpDetail')
  split.setAttribute('aria-live','polite')
  title.append(node('span','Brand'),node('span','Voice'),node('span','Favorable'))
  legend.append(title)
  chart.setAttribute('aria-hidden','true')
  if(measured.length){
   plot.append(node('div','Favorable mentions (%)','bpAxis'))
   for(const n of [0,25,50,75,100]){
    const x=node('span',n+'%','bpTick bpX'),y=node('span',n+'%','bpTick bpY')
    x.style.left=y.style.bottom=n+'%';chart.append(x,y)
    if(n>0&&n<100){
     const h=node('i','','bpLine'),v=node('i','','bpLine')
     Object.assign(h.style,{bottom:n+'%',width:'100%',height:'1px'})
     Object.assign(v.style,{left:n+'%',height:'100%',width:'1px'})
     chart.append(h,v)
    }
   }
   const axis=node('div','Share of voice (%)','bpAxis');axis.style.textAlign='center'
   plot.append(chart,axis)
  }else plot.append(node('p','No measured sentiment in this sample.'))
  const max=Math.max(1,...rows.map(r=>r.mentions)),marks=[]
  function selectBrand(r){
   focused=r.brand
   for(const [brand,b,dot] of marks){
    b.setAttribute('aria-pressed',String(brand===focused))
    dot.classList.toggle('selected',brand===focused)
   }
   detail(split,r)
  }
  let ix=1
  for(const r of rows){
   const color=r.brand===site?palette[0]:palette[ix++%palette.length]
   const dot=node('span','','bpBubble'),icon=node('i','','bpDot'),button=node('button','','bpBrand')
   const label=node('span')
   icon.style.backgroundColor=dot.style.backgroundColor=color
   label.append(icon,r.brand)
   button.type='button';button.append(label,node('span',pct(r.voice_pct)),node('span',pct(r.favorable_pct)))
   button.setAttribute('aria-label',r.brand+', voice '+(pct(r.voice_pct)==='—'?'unmeasured':pct(r.voice_pct))+', favorable '+(pct(r.favorable_pct)==='—'?'unmeasured':pct(r.favorable_pct)))
   button.onclick=()=>selectBrand(r)
   marks.push([r.brand,button,dot]);legend.append(button)
   if(measured.includes(r)){
    dot.style.width=dot.style.height=Math.max(8,28*Math.sqrt(r.mentions/max))+'px'
    dot.style.left=r.voice_pct+'%';dot.style.bottom=r.favorable_pct+'%'
    dot.title=r.brand+' · '+r.mentions+' mentions';chart.append(dot)
   }
  }
  selectBrand(rows.find(r=>r.brand===focused)||rows[0])
  grid.append(plot,legend)
  content.append(node('p',(all.length>10?'Showing ten brands. ':'')+'Bubble size reflects mentions. Select a brand to see its sentiment breakdown.'),grid,split)
 }
 const params=()=>{
  const out=Object.fromEntries(Object.entries(selectors).map(([k,s])=>[k,s.value||null]))
  const selected=choices()
  return {...out,rivals:selected.length?selected:null}
 }
 function busy(value){
  form.setAttribute('aria-busy',String(value))
  apply.disabled=value
  for(const s of Object.values(selectors))s.disabled=value
  if(value)for(const c of checks.querySelectorAll('input'))c.disabled=true
  else count()
 }
 async function load(query){
  const id=++serial
  busy(true);error.textContent='';status.textContent='Updating…'
  try{
   const result=await request('/perception/filter',query)
   if(id!==serial)return
   if(!result?.metrics||result.error)throw Error(result?.error||'Brand report unavailable.')
   applied=Object.values(query).some(Boolean)?query:null
   last=result;options(result);draw(result);rivals.open=false
   status.textContent=result.metrics.answers+' reviewed '+(result.metrics.answers===1?'answer':'answers')
   update(result)
  }catch(e){
   if(id===serial){status.textContent='';error.textContent=e.message||'Could not update the report.'}
  }finally{if(id===serial)busy(false)}
 }
 form.onsubmit=e=>{e.preventDefault();if(!apply.disabled)load(params())}
 reset.onclick=()=>{
  for(const s of Object.values(selectors))s.value=''
  for(const c of checks.querySelectorAll('input'))c.checked=false
  focused=site;count();load(params())
 }
 return {render(data){
  if(!data||data===last)return
  ++serial;busy(false);last=data;error.textContent='';status.textContent=''
  options(data);draw(data)
  if(applied&&!data.error)load(applied)
 }}
}
