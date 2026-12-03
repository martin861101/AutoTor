import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import LibraryBrowser from './LibraryBrowser'
import MultiSearch from './MultiSearch'

const icons = {
  download: '<path d="M12 4v11m0 0 4-4m-4 4-4-4M5 19h14"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.1.1l2-2a5 5 0 0 0-7.1-7.1l-1.1 1.1M14 11a5 5 0 0 0-7.1-.1l-2 2A5 5 0 0 0 12 20l1.1-1.1"/>',
  film: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 3v18m8-18v18M4 8h4m8 0h4M4 16h4m8 0h4"/>',
  tv: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="m8 3 4 3 4-3"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  pause: '<path d="M9 5v14M15 5v14"/>',
  play: '<path d="m8 5 11 7-11 7z"/>',
  trash: '<path d="M4 6h16M9 6V4h6v2m3 0-1 14a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1L6 6m4 4v7m4-7v7"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
  alert: '<path d="M12 9v4m0 4h.01M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  refresh: '<path d="M20 7v5h-5M4 17v-5h5M6.1 7a7 7 0 0 1 11.6-2L20 8M4 16l2.3 3A7 7 0 0 0 17.9 17"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4.6a2 2 0 0 1 1.4.6L12.4 7H19a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
  chevronDown: '<path d="m6 9 6 6 6-6"/>',
  arrowUp: '<path d="M12 19V5m0 0-5 5m5-5 5 5"/>',
}

function Icon({ name, size = 18, className = '' }) {
  return (
    <svg
      aria-hidden="true"
      className={className ? `icon ${className}` : 'icon'}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.85"
      strokeLinecap="round"
      strokeLinejoin="round"
      dangerouslySetInnerHTML={{ __html: icons[name] }}
    />
  )
}

const formatBytes = (bytes, speed = false) => {
  if (!bytes) return speed ? '0 B/s' : '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1)
  const value = bytes / 1024 ** index
  return `${value >= 10 || index === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[index]}${speed ? '/s' : ''}`
}

const formatEta = (seconds) => {
  if (seconds == null) return '—'
  if (seconds < 60) return `${seconds}s`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`
}

async function api(path, options) {
  const response = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.detail || `Request failed (${response.status})`)
  }
  if (response.status === 204) return null
  return response.json()
}

function StorageCard({ item }) {
  if (!item) return <div className="storage-card skeleton" aria-label="Loading storage status" />
  const used = Math.max(0, item.total_bytes - item.available_bytes)
  const percentage = item.total_bytes ? Math.round((used / item.total_bytes) * 100) : 0
  const ready = item.mounted && item.writable
  const level = !ready ? 'error' : percentage >= 90 ? 'critical' : percentage >= 80 ? 'high' : 'normal'

  return (
    <article className={`storage-card ${ready ? '' : 'storage-error'} storage-${level}`}>
      <div className="storage-header">
        <div className="storage-identity">
          <span className="storage-icon" aria-hidden="true">
            <Icon name={item.destination === 'series' ? 'tv' : 'film'} size={18} />
          </span>
          <div className="storage-name">
            <h3>{item.label}</h3>
            <p className="mono">{item.share || item.path}</p>
          </div>
        </div>
        <div className="storage-free">
          <strong>{ready ? `${formatBytes(item.available_bytes)} free` : 'Unavailable'}</strong>
          <span>{ready ? `of ${formatBytes(item.total_bytes)}` : item.error}</span>
        </div>
      </div>

      <div className="meter" role="progressbar" aria-valuenow={percentage} aria-valuemin={0} aria-valuemax={100} aria-label={`${percentage}% used`}>
        <span style={{ width: `${percentage}%` }} />
      </div>

      <div className="storage-footer">
        <span className="storage-used">
          {ready ? `${formatBytes(used)} used (${percentage}%)` : 'Downloads are blocked until storage is writable'}
        </span>
        <div className="share-status">
          <span className={item.mounted ? 'available' : 'unavailable'}>
            <i aria-hidden="true" />
            {item.mounted ? 'Mounted' : 'Offline'}
          </span>
          <span className={item.writable ? 'available' : 'unavailable'}>
            <i aria-hidden="true" />
            {item.writable ? 'Writable' : 'Not writable'}
          </span>
        </div>
      </div>
    </article>
  )
}

function StatusBadge({ status }) {
  return (
    <span className={`status status-${status}`}>
      <i aria-hidden="true" />
      {status[0].toUpperCase() + status.slice(1)}
    </span>
  )
}

function TorrentRow({ torrent, onAction }) {
  const percent = Math.round(torrent.progress * 100)
  return (
    <tr className={`torrent-row status-row-${torrent.status}`}>
      <td className="torrent-name" data-label="Name">
        <strong title={torrent.name}>{torrent.name}</strong>
      </td>
      <td className="torrent-dest" data-label="Destination">
        <span className="destination">
          <Icon name={torrent.destination === 'series' ? 'tv' : 'film'} size={15} />
          {torrent.destination_label}
        </span>
      </td>
      <td className="torrent-size num" data-label="Size">{formatBytes(torrent.size)}</td>
      <td className="progress-cell" data-label="Progress">
        <div className="progress-wrap">
          <div className="progress">
            <i style={{ width: `${percent}%` }} />
          </div>
          <span className="num">{percent}%</span>
        </div>
      </td>
      <td className="torrent-speed num" data-label="Speed">{formatBytes(torrent.speed, true)}</td>
      <td className={`torrent-eta num ${torrent.status === 'completed' ? 'is-complete' : ''}`} data-label="ETA">{torrent.status === 'completed' ? 'Complete' : formatEta(torrent.eta)}</td>
      <td className="torrent-status" data-label="Status">
        <StatusBadge status={torrent.status} />
      </td>
      <td className="actions" data-label="Actions">
        <div className="action-group">
          {torrent.status === 'downloading' || torrent.status === 'pending' ? (
            <button type="button" className="icon-button" onClick={() => onAction(torrent, 'pause')} aria-label={`Pause ${torrent.name}`}>
              <Icon name="pause" size={16} />
            </button>
          ) : torrent.status === 'paused' || torrent.status === 'error' ? (
            <button type="button" className="icon-button" onClick={() => onAction(torrent, 'resume')} aria-label={`Resume ${torrent.name}`}>
              <Icon name="play" size={16} />
            </button>
          ) : (
            <span className="action-spacer" aria-hidden="true" />
          )}
          <button type="button" className="icon-button danger" onClick={() => onAction(torrent, 'remove')} aria-label={`Remove ${torrent.name}`}>
            <Icon name="trash" size={16} />
          </button>
        </div>
      </td>
    </tr>
  )
}

function DeleteDialog({ torrent, onClose, onConfirm, busy }) {
  const [deleteFiles, setDeleteFiles] = useState(false)
  const dialogRef = useRef(null)

  useEffect(() => {
    const previous = document.activeElement
    dialogRef.current?.focus()
    const handler = (event) => {
      if (event.key === 'Escape' && !busy) onClose()
    }
    document.addEventListener('keydown', handler)
    return () => {
      document.removeEventListener('keydown', handler)
      if (previous?.isConnected) previous.focus()
    }
  }, [busy, onClose])

  return (
    <div
      className="dialog-backdrop"
      role="presentation"
      onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}
    >
      <section ref={dialogRef} className="dialog" role="dialog" aria-modal="true" aria-labelledby="delete-title" tabIndex={-1}>
        <span className="sheet-handle" aria-hidden="true" />
        <div className="dialog-header">
          <div className="dialog-icon"><Icon name="alert" size={20} /></div>
          <h2 id="delete-title">Remove torrent?</h2>
        </div>
        <p className="dialog-target">{torrent.name}</p>
        <label className="checkbox-row">
          <input type="checkbox" checked={deleteFiles} onChange={(event) => setDeleteFiles(event.target.checked)} />
          <span>
            <strong>Also delete downloaded files</strong>
            <small>This permanently removes data from media storage.</small>
          </span>
        </label>
        <div className="dialog-actions">
          <button type="button" className="button secondary" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="button" className="button destructive" onClick={() => onConfirm(deleteFiles)} disabled={busy}>
            {busy ? 'Removing…' : deleteFiles ? 'Delete files' : 'Remove torrent'}
          </button>
        </div>
      </section>
    </div>
  )
}

export default function App() {
  const [source, setSource] = useState('')
  const [mode, setMode] = useState('single')
  const [rangeEnabled, setRangeEnabled] = useState(false)
  const [startEpisode, setStartEpisode] = useState('')
  const [endEpisode, setEndEpisode] = useState('')
  const [includeEnabled, setIncludeEnabled] = useState(false)
  const [mustInclude, setMustInclude] = useState('')
  const [resolutions, setResolutions] = useState([])
  const [otherFilter, setOtherFilter] = useState('')
  const [destination, setDestination] = useState('series')
  const [health, setHealth] = useState(null)
  const [storage, setStorage] = useState([])
  const [torrents, setTorrents] = useState([])
  const [filter, setFilter] = useState('all')
  const [busy, setBusy] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [notice, setNotice] = useState(null)
  const [jellyfinConfigured, setJellyfinConfigured] = useState(false)
  const [refreshingJellyfin, setRefreshingJellyfin] = useState(false)
  const [plexConfigured, setPlexConfigured] = useState(false)
  const [scanningPlex, setScanningPlex] = useState(false)
  const [libraryOpen, setLibraryOpen] = useState(false)

  const showNotice = useCallback((message, type = 'error') => setNotice({ message, type }), [])
  const load = useCallback(async () => {
    const [healthResult, storageResult, torrentsResult, jellyfinResult, plexResult] = await Promise.allSettled([
      api('/api/health'), api('/api/storage'), api('/api/torrents'), api('/api/jellyfin'), api('/api/plex'),
    ])
    setHealth(healthResult.status === 'fulfilled' ? healthResult.value : { status: 'degraded' })
    if (storageResult.status === 'fulfilled') setStorage(storageResult.value.destinations)
    if (torrentsResult.status === 'fulfilled') setTorrents(torrentsResult.value.torrents)
    setJellyfinConfigured(jellyfinResult.status === 'fulfilled' && jellyfinResult.value.configured)
    setPlexConfigured(plexResult.status === 'fulfilled' && plexResult.value.configured)
  }, [])

  useEffect(() => {
    load()
    const interval = window.setInterval(load, 5000)
    return () => window.clearInterval(interval)
  }, [load])

  useEffect(() => {
    if (!notice) return undefined
    const timeout = window.setTimeout(() => setNotice(null), 5000)
    return () => window.clearTimeout(timeout)
  }, [notice])

  const submit = async (event) => {
    event.preventDefault()
    if (!source.trim()) return showNotice(`Paste a ${mode === 'bulk' ? 'listing page URL' : 'webpage URL or magnet URI'}.`)
    if (mode === 'bulk' && rangeEnabled && (!startEpisode.trim() || !endEpisode.trim())) return showNotice('Enter both episode codes for the range.')
    if (mode === 'bulk' && includeEnabled && !mustInclude.trim()) return showNotice('Enter a name for Must Include.')
    setBusy(true)
    try {
      if (mode === 'bulk') {
        const result = await api('/api/downloads/bulk', {
          method: 'POST',
          body: JSON.stringify({
            source, destination,
            start: rangeEnabled ? startEpisode : null,
            end: rangeEnabled ? endEpisode : null,
            must_include: includeEnabled ? mustInclude : '',
            resolutions,
            other_filter: otherFilter,
          }),
        })
        const summary = `${result.added.length} added, ${result.skipped.length} skipped, ${result.failed.length} failed.`
        showNotice(`Bulk scan complete: ${summary}`, result.added.length || result.skipped.length ? 'success' : 'error')
        if (!result.failed.length) {
          setSource('')
        }
      } else {
        await api('/api/downloads', { method: 'POST', body: JSON.stringify({ source, destination }) })
        setSource('')
        showNotice('Download added to qBittorrent.', 'success')
      }
      await load()
    } catch (error) {
      showNotice(error.message)
    } finally {
      setBusy(false)
    }
  }

  const torrentAction = async (torrent, action) => {
    if (action === 'remove') return setDeleteTarget(torrent)
    try {
      await api(`/api/torrents/${torrent.hash}/${action}`, { method: 'POST', body: '{}' })
      await load()
    } catch (error) {
      showNotice(error.message)
    }
  }

  const removeTorrent = async (deleteFiles) => {
    setBusy(true)
    try {
      await api(`/api/torrents/${deleteTarget.hash}/remove`, {
        method: 'POST',
        body: JSON.stringify({ delete_files: deleteFiles, confirm_delete_files: deleteFiles }),
      })
      setDeleteTarget(null)
      showNotice(deleteFiles ? 'Torrent and downloaded files deleted.' : 'Torrent removed.', 'success')
      await load()
    } catch (error) {
      showNotice(error.message)
    } finally {
      setBusy(false)
    }
  }

  const requestLibraryScan = async (path, setRequesting) => {
    setRequesting(true)
    try {
      const result = await api(path, { method: 'POST' })
      showNotice(result.message, 'success')
    } catch (error) {
      showNotice(error.message)
    } finally {
      setRequesting(false)
    }
  }

  const counts = useMemo(() => ({
    all: torrents.length,
    downloading: torrents.filter((item) => item.status === 'downloading' || item.status === 'pending').length,
    paused: torrents.filter((item) => item.status === 'paused').length,
    completed: torrents.filter((item) => item.status === 'completed').length,
  }), [torrents])
  const visible = filter === 'all' ? torrents : torrents.filter((item) => filter === 'downloading' ? ['downloading', 'pending'].includes(item.status) : item.status === filter)
  const selectedStorage = storage.find((item) => item.destination === destination)
  const filtersReady = mode !== 'bulk' || ((!rangeEnabled || (startEpisode.trim() && endEpisode.trim())) && (!includeEnabled || mustInclude.trim()))
  const canSubmit = source.trim() && filtersReady && selectedStorage?.mounted && selectedStorage?.writable && !busy
  const online = health?.status === 'ok'

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">Skip to content</a>

      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand-group">
            <div className="brand-mark" aria-hidden="true">
              <Icon name="download" size={20} />
            </div>
            <div className="brand">
              <h1>Auto<span>Tor</span></h1>
              <p>Paste a link. Choose a destination. We’ll handle the rest.</p>
            </div>
          </div>

          <div className={`connection ${online ? 'online' : 'offline'}`} title={health?.qbittorrent?.version ? `qBittorrent ${health.qbittorrent.version}` : 'qBittorrent unavailable'}>
            <i aria-hidden="true" />
            <div className="connection-text">
              <strong>{online ? 'Connected' : 'Disconnected'}</strong>
              <span>{health?.qbittorrent?.version ? `qBittorrent ${health.qbittorrent.version}` : 'qBittorrent unavailable'}</span>
            </div>
          </div>
        </div>
      </header>

      <main id="main" className="container">
        {notice && (
          <div className={`toast ${notice.type}`} role="status" aria-live="polite">
            <span className="toast-icon" aria-hidden="true">
              <Icon name={notice.type === 'success' ? 'check' : 'alert'} size={17} />
            </span>
            <span className="toast-message">{notice.message}</span>
            <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notification">
              <Icon name="x" size={16} />
            </button>
          </div>
        )}

        <form className="panel add-panel" onSubmit={submit}>
          <div className="panel-head add-heading-row">
            <div className="section-heading">
              <h2>{mode === 'bulk' ? 'Add downloads from a page' : 'Add a download'}</h2>
              <p>{mode === 'bulk' ? 'Scan a listing page and add its torrent links, skipping duplicates.' : 'Paste a torrent webpage URL or a direct magnet URI.'}</p>
            </div>
            <div className="mode-toggle" role="group" aria-label="Download mode">
              <button type="button" className={mode === 'single' ? 'active' : ''} aria-pressed={mode === 'single'} onClick={() => setMode('single')}>
                Single
              </button>
              <button type="button" className={mode === 'bulk' ? 'active' : ''} aria-pressed={mode === 'bulk'} onClick={() => setMode('bulk')}>
                Bulk
              </button>
            </div>
          </div>

          <div className="field-block">
            <label htmlFor="source" className="field-label">
              {mode === 'bulk' ? 'Listing page URL' : 'Webpage URL or magnet URI'}
            </label>
            <div className="input-wrap">
              <span className="input-leading" aria-hidden="true"><Icon name="link" size={17} /></span>
              <input
                id="source"
                value={source}
                onChange={(event) => setSource(event.target.value)}
                placeholder={mode === 'bulk' ? 'https://example.com/search-or-listing-page' : 'https://example.com/torrent-page or magnet:?xt=…'}
                autoComplete="off"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                inputMode="url"
                enterKeyHint="go"
                required
              />
              {source && (
                <button type="button" className="input-clear" onClick={() => setSource('')} aria-label="Clear link">
                  <Icon name="x" size={16} />
                </button>
              )}
            </div>
          </div>

          {mode === 'bulk' && (
            <fieldset className="bulk-options">
              <legend>Bulk filters</legend>
              <p className="bulk-hint">Selected filters apply together. With a range, only one torrent is added per matching episode.</p>

              <div className="bulk-filter-row">
                <label className="bulk-switch">
                  <input type="checkbox" checked={rangeEnabled} onChange={(event) => setRangeEnabled(event.target.checked)} />
                  <span className="switch-track" aria-hidden="true" />
                  <span>Episode range</span>
                </label>
                {rangeEnabled && (
                  <div className="bulk-range">
                    <label htmlFor="start-episode">
                      From
                      <input
                        id="start-episode"
                        value={startEpisode}
                        onChange={(event) => setStartEpisode(event.target.value)}
                        placeholder="S01E01"
                        autoComplete="off"
                        autoCapitalize="characters"
                        autoCorrect="off"
                        spellCheck={false}
                        required
                      />
                    </label>
                    <label htmlFor="end-episode">
                      To
                      <input
                        id="end-episode"
                        value={endEpisode}
                        onChange={(event) => setEndEpisode(event.target.value)}
                        placeholder="S01E05"
                        autoComplete="off"
                        autoCapitalize="characters"
                        autoCorrect="off"
                        spellCheck={false}
                        required
                      />
                    </label>
                  </div>
                )}
              </div>

              <div className="bulk-filter-row">
                <label className="bulk-switch">
                  <input type="checkbox" checked={includeEnabled} onChange={(event) => setIncludeEnabled(event.target.checked)} />
                  <span className="switch-track" aria-hidden="true" />
                  <span>Must include</span>
                </label>
                {includeEnabled && (
                  <label className="bulk-text-label" htmlFor="must-include">
                    Name or phrase
                    <input
                      id="must-include"
                      value={mustInclude}
                      onChange={(event) => setMustInclude(event.target.value)}
                      placeholder="Lantern"
                      autoComplete="off"
                      required
                    />
                  </label>
                )}
              </div>

              <div className="bulk-filter-row">
                <span className="bulk-filter-heading">Resolution</span>
                <div className="quality-options" role="group" aria-label="Resolution filters">
                  {['480p', '720p', '1080p', '2160p'].map((value) => (
                    <label key={value} className={resolutions.includes(value) ? 'checked' : ''}>
                      <input
                        type="checkbox"
                        checked={resolutions.includes(value)}
                        onChange={(event) => setResolutions((current) => event.target.checked ? [...current, value] : current.filter((item) => item !== value))}
                      />
                      <span>{value === '2160p' ? '2160p / 4K' : value}</span>
                    </label>
                  ))}
                </div>
                <small>Choose one or more. Leave all clear for any resolution.</small>
              </div>

              <div className="bulk-filter-row">
                <label className="bulk-text-label" htmlFor="other-filter">
                  Other keyword (optional)
                  <input
                    id="other-filter"
                    value={otherFilter}
                    onChange={(event) => setOtherFilter(event.target.value)}
                    placeholder="e.g. WEB-DL"
                    autoComplete="off"
                    enterKeyHint="done"
                  />
                </label>
              </div>
            </fieldset>
          )}

          <fieldset className="destination-fieldset">
            <legend>
              <span className="field-label">Destination</span>
              <small>Select where qBittorrent saves files.</small>
            </legend>
            <div className="destination-grid">
              {['series', 'movies'].map((key) => (
                <label className={`destination-card ${destination === key ? 'selected' : ''}`} key={key}>
                  <input type="radio" name="destination" value={key} checked={destination === key} onChange={() => setDestination(key)} />
                  <span className="dest-icon" aria-hidden="true">
                    <Icon name={key === 'series' ? 'tv' : 'film'} size={19} />
                  </span>
                  <span className="dest-copy">
                    <strong>{key === 'series' ? 'Series' : 'Movies'}</strong>
                    <small className="mono">/downloads/{key}</small>
                  </span>
                  <span className="radio-dot" aria-hidden="true" />
                </label>
              ))}
              <button className="button primary submit-button" type="submit" disabled={!canSubmit}>
                <Icon name="download" size={18} />
                <span>{busy ? (mode === 'bulk' ? 'Scanning…' : 'Adding…') : (mode === 'bulk' ? 'Start bulk download' : 'Start download')}</span>
              </button>
            </div>
          </fieldset>
        </form>

        <MultiSearch api={api} formatBytes={formatBytes} onDownloaded={load} onBulkPage={(page, dest, quality) => { setSource(page); setMode('bulk'); setDestination(dest); setResolutions(quality === 'any' ? [] : [quality]); window.scrollTo({top:0,behavior:'smooth'}) }} />

        <section className="storage-section" aria-label="Storage status">
          <div className="storage-grid">
            <StorageCard item={storage.find((item) => item.destination === 'series')} />
            <StorageCard item={storage.find((item) => item.destination === 'movies')} />
          </div>
          {storage.length === 2 && storage[0].volume_id === storage[1].volume_id && (
            <p className="shared-volume-note">Movies and Series share one storage volume. Their free space is shared.</p>
          )}
        </section>

        <section className="panel library-panel">
          <div className="panel-head library-head">
            <div className="section-heading">
              <h2>Media library</h2>
              <p>Browse and manage Movies and Series folders.</p>
            </div>
            <button
              type="button"
              className={`button secondary library-toggle ${libraryOpen ? 'open' : ''}`}
              onClick={() => setLibraryOpen((value) => !value)}
              aria-expanded={libraryOpen}
              aria-controls="media-library"
            >
              <Icon name="folder" size={16} />
              <span>{libraryOpen ? 'Hide library' : 'Browse library'}</span>
              <Icon name="chevronDown" size={15} className="chevron" />
            </button>
          </div>
          {libraryOpen && (
            <div id="media-library">
              <LibraryBrowser api={api} Icon={Icon} formatBytes={formatBytes} storage={storage} onNotice={showNotice} onDeleted={load} />
            </div>
          )}
        </section>

        <section className="panel queue-panel">
          <div className="panel-head queue-header">
            <div className="section-heading">
              <h2>Downloads</h2>
              <p>Live queue from qBittorrent.</p>
            </div>

            <div className="sync-actions" aria-label="Media server scans">
              <div className="library-scan-control">
                <button
                  type="button"
                  className="button secondary compact"
                  onClick={() => requestLibraryScan('/api/jellyfin/refresh', setRefreshingJellyfin)}
                  disabled={!jellyfinConfigured || refreshingJellyfin}
                  aria-busy={refreshingJellyfin}
                  aria-describedby="jellyfin-hint"
                  title={jellyfinConfigured ? 'Scan your libraries after downloads finish.' : 'Connect Jellyfin to enable library refresh.'}
                >
                  <Icon name="refresh" size={15} className={refreshingJellyfin ? 'spin' : ''} />
                  <span>{refreshingJellyfin ? 'Refreshing…' : 'Refresh Jellyfin'}</span>
                </button>
                <small id="jellyfin-hint">{jellyfinConfigured ? 'Scan your libraries after downloads finish.' : 'Connect Jellyfin to enable library refresh.'}</small>
              </div>
              <div className="library-scan-control">
                <button
                  type="button"
                  className="button secondary compact"
                  onClick={() => requestLibraryScan('/api/plex/scan', setScanningPlex)}
                  disabled={!plexConfigured || scanningPlex}
                  aria-busy={scanningPlex}
                  aria-describedby="plex-hint"
                  title={plexConfigured ? 'Scan Movies and Series for new files.' : 'Connect Plex to enable library scans.'}
                >
                  <Icon name="refresh" size={15} className={scanningPlex ? 'spin' : ''} />
                  <span>{scanningPlex ? 'Scanning…' : 'Sync to Plex'}</span>
                </button>
                <small id="plex-hint">{plexConfigured ? 'Scan Movies and Series for new files.' : 'Connect Plex to enable library scans.'}</small>
              </div>
            </div>
          </div>

          <div className="queue-toolbar">
            <div className="filters" role="group" aria-label="Filter downloads">
              {['all', 'downloading', 'paused', 'completed'].map((key) => (
                <button
                  type="button"
                  key={key}
                  className={filter === key ? 'active' : ''}
                  aria-pressed={filter === key}
                  onClick={() => setFilter(key)}
                >
                  <span>{key[0].toUpperCase() + key.slice(1)}</span>
                  <i className="num">{counts[key]}</i>
                </button>
              ))}
            </div>
          </div>

          <div className="table-wrap">
            {visible.length > 0 ? (
              <table className="queue-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Destination</th>
                    <th className="num-col">Size</th>
                    <th>Progress</th>
                    <th className="num-col">Speed</th>
                    <th className="num-col">ETA</th>
                    <th>Status</th>
                    <th className="actions-col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((torrent) => (
                    <TorrentRow key={torrent.hash} torrent={torrent} onAction={torrentAction} />
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="empty-state">
                <span className="empty-icon" aria-hidden="true"><Icon name="download" size={22} /></span>
                <strong>{torrents.length ? 'No downloads match this filter' : 'Your queue is empty'}</strong>
                <span>{torrents.length ? 'Try another filter tab above to view other items.' : 'Paste a link above to add a download.'}</span>
              </div>
            )}
          </div>
        </section>
      </main>

      {deleteTarget && (
        <DeleteDialog
          torrent={deleteTarget}
          busy={busy}
          onClose={() => setDeleteTarget(null)}
          onConfirm={removeTorrent}
        />
      )}
    </div>
  )
}
