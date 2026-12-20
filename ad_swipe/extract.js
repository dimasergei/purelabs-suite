// Use rendered content, since class names and generated React IDs change.
({platform, limit}) => {
  const meta = platform === 'Meta'
  const nodes = [...document.querySelectorAll('video, img')]
    .filter(n => n.getBoundingClientRect().width >= 135 && n.getBoundingClientRect().height >= 110)
    .sort((a,b) => Number(b.tagName==='VIDEO') - Number(a.tagName==='VIDEO'))
  const results = [], seen = new Set()
  for (const media of nodes) {
    let card = media.parentElement
    let best = null
    while (card && card !== document.documentElement) {
      const text = card.innerText || ''
      const ids = text.match(/Library ID\s*:?\s*\d+/ig) || []
      if (ids.length > 1 || card.querySelectorAll('video').length > 1) break
      if (meta && ids.length === 1) { best = card; break }
      if (!meta && text.trim() && (card.querySelector('a[href]') || media.tagName === 'VIDEO')) {
        best = card
        if (card.matches('article, [role=article], [class*=card], main, body')) break
      }
      card = card.parentElement
    }
    if (!best) continue
    const text = best.innerText
    const id = text.match(/Library ID\s*:?\s*(\d+)/i)?.[1]
    const links = [...best.querySelectorAll('a[href]')].map(a=>a.href).filter(h=>/^https?:/.test(h))
    const detail = links.find(h=>/\/creativecenter\/.*(?:detail|topads)\/\d+/.test(h))
    const source = id ? 'https://www.facebook.com/ads/library/?id='+id : detail || location.href
    const identity = id || detail || media.currentSrc || source
    if (seen.has(identity)) continue
    seen.add(identity)
    let landing = ''
    for (let link of links) {
      let url = new URL(link)
      if (/^(l|lm)\.facebook\.com$/.test(url.hostname)) link = url.searchParams.get('u') || ''
      if (/^https?:/.test(link) && !/(^|\.)(facebook|instagram|tiktok|fbcdn)\.(com|net)$/.test(new URL(link).hostname)) {
        landing = link
        break
      }
    }
    const lines = text.split('\n').map(l=>l.trim()).filter(Boolean)
    const cta = lines.find(l=>/^(shop now|learn more|download|sign up|contact us|buy now|book now|order now|get offer|apply now|watch more|subscribe|install now|try now|send message)$/i.test(l)) || ''
    const label = lines.findIndex(l=>/^sponsored$/i.test(l))
    const brand = label>0 ? lines[label-1] : best.querySelector('strong,h2,h3,[class*=brand],a')?.innerText || ''
    const copy = lines.slice(label+1).filter(l=>l!==cta && l!==brand && !/^(active|inactive|platforms|see ad details|library id|started running)/i.test(l)).join('\n')
    const status = lines.find(l=>/^(active|inactive)$/i.test(l))
    const index = results.length
    media.setAttribute('data-pure-asset', String(index))
    results.push({source, landing, brand:brand.slice(0,120), copy:copy.slice(0,6000), cta,
      status:status ? status.toLowerCase() : 'unknown',
      url:media.currentSrc || media.src, video:media.tagName==='VIDEO'})
    if (results.length >= limit) break
  }
  return results
}
