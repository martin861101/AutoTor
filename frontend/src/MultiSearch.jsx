import { useEffect, useState } from 'react'

export default function MultiSearch({ api, formatBytes, onDownloaded, onBulkPage }) {
  const [sources, setSources] = useState([])
  const [query, setQuery] = useState('')
  const [quality, setQuality] = useState('1080p')
  const [destination, setDestination] = useState('series')
  const [results, setResults] = useState([])
  const [selected, setSelected] = useState([])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [ready, setReady] = useState(false)
  useEffect(() => { api('/api/search/sources').then(x => {setSources(x.sources); setReady(true)}).catch(e => setMessage(e.message)) }, [api])
  const post = (path, body, method = 'POST') => api(path, {method, body: JSON.stringify(body)})
  const edit = (i, patch) => setSources(old => old.map((s,j) => i === j ? {...s,...patch} : s))
  async function save() {
    setBusy(true)
    try { await post('/api/search/sources', {sources}, 'PUT'); setMessage('Sources saved.') }
    catch(e) { setMessage(e.message) } finally { setBusy(false) }
  }
  async function search(e) {
    e.preventDefault(); setBusy(true); setResults([]); setSelected([]); setMessage('')
    try {
      const data = await post('/api/search', {query, quality})
      setResults(data.results)
      setMessage(data.results.length + ' results. ' + data.errors.map(x => x.source + ': ' + x.error).join(' '))
    } catch(e) {setMessage(e.message)} finally {setBusy(false)}
  }
  async function download(rows) {
    setBusy(true); let added = 0; const failures = []
    try {
      for (const row of rows) {
        try { await post('/api/downloads', {source: row.magnet, destination}); added++ }
        catch(e) { failures.push(row.title + ': ' + e.message) }
      }
      setMessage(added + ' added. ' + failures.join(' | '))
      await onDownloaded()
    } finally {setBusy(false)}
  }
  return <section className="panel" style={{padding: 20, display:'grid', gap:12}}>
    <h2>Multi-source search</h2>
    <details><summary>Search sources ({sources.length})</summary>
      <p>Use public Torznab-compatible search endpoints for authorised content.</p>
      {sources.map((s,i) => <div key={i} style={{display:'grid',gap:6,margin:'12px 0'}}>
        <input aria-label="Source label" placeholder="Label" value={s.label} disabled={busy} onChange={e=>edit(i,{label:e.target.value})}/>
        <input aria-label="Source URL" placeholder="https://example.org/api" value={s.url} disabled={busy} onChange={e=>edit(i,{url:e.target.value})}/>
        <label><input type="checkbox" checked={s.enabled} disabled={busy} onChange={e=>edit(i,{enabled:e.target.checked})}/> Enabled</label>
        <button className="button secondary" disabled={busy} onClick={()=>setSources(old=>old.filter((_,j)=>i!==j))}>Remove</button>
      </div>)}
      <button className="button secondary" disabled={busy||!ready||sources.length>=30} onClick={()=>setSources(old=>[...old,{label:'',url:'',enabled:true}])}>Add source</button>
      <button className="button primary" disabled={busy||!ready} onClick={save}>Save sources</button>
    </details>
    <form onSubmit={search} style={{display:'grid',gap:8}}>
      <input aria-label="Search title" placeholder="Search title" required maxLength={200} value={query} onChange={e=>setQuery(e.target.value)} disabled={busy}/>
      <label>Quality <select value={quality} disabled={busy} onChange={e=>setQuality(e.target.value)}>{['any','480p','720p','1080p','2160p'].map(q=><option key={q}>{q}</option>)}</select></label>
      <label>Destination <select value={destination} disabled={busy} onChange={e=>setDestination(e.target.value)}><option value="series">Series</option><option value="movies">Movies</option></select></label>
      <button className="button primary" disabled={busy||!ready}>{busy?'Working…':'Search all enabled sources'}</button>
    </form>
    <p role="status">{message}</p>
    {!!results.length && <><div><button className="button secondary" disabled={busy} onClick={()=>setSelected(selected.length===results.length?[]:results.map(r=>r.hash))}>Select / deselect all</button>
      <button className="button primary" disabled={busy||!selected.length} onClick={()=>download(results.filter(r=>selected.includes(r.hash)))}>Download selected ({selected.length})</button></div>
      {results.map(r=><article key={r.hash} style={{display:'grid',gap:6,borderTop:'1px solid #7775',paddingTop:10}}>
        <label><input type="checkbox" checked={selected.includes(r.hash)} disabled={busy} onChange={e=>setSelected(old=>e.target.checked?[...old,r.hash]:old.filter(h=>h!==r.hash))}/> <strong>{r.title}</strong></label>
        <small>{r.source} · {r.seeds} seeds · {formatBytes(r.size)}</small>
        <div><button className="button secondary" disabled={busy} onClick={()=>download([r])}>Download</button>
        {r.page && <button className="button secondary" disabled={busy} onClick={()=>onBulkPage(r.page,destination,quality)}>Use page for bulk download</button>}</div>
      </article>)}
    </>}
  </section>
}
