import { useEffect, useRef, useState } from 'react'

function ConfirmDelete({ item, label, busy, error, onClose, onConfirm, Icon }) {
  const [confirmed, setConfirmed] = useState(false)
  const dialog = useRef(null)
  const current = useRef({ busy, onClose })
  current.current = { busy, onClose }

  useEffect(() => {
    const previous = document.activeElement
    dialog.current.querySelector('input').focus()
    const handleKey = (event) => {
      if (event.key === 'Escape' && !current.current.busy) current.current.onClose()
      if (event.key !== 'Tab') return
      const controls = [...dialog.current.querySelectorAll('button:not(:disabled), input:not(:disabled)')]
      const first = controls[0]
      const last = controls.at(-1)
      if (!first) {
        event.preventDefault()
        dialog.current.focus()
      } else if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.current)) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('keydown', handleKey)
      if (previous?.isConnected) previous.focus()
    }
  }, [])

  return (
    <div className="dialog-backdrop" onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}>
      <section
        ref={dialog}
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="library-delete-title"
        aria-describedby="library-delete-description"
        tabIndex={-1}
      >
        <span className="sheet-handle" aria-hidden="true" />
        <div className="dialog-header">
          <div className="dialog-icon"><Icon name="alert" size={20} /></div>
          <h2 id="library-delete-title">Permanently delete {item.type === 'folder' ? 'folder' : 'file'}?</h2>
        </div>
        <p className="library-delete-path mono">{label} / {item.path}</p>
        <p id="library-delete-description" className="dialog-description">
          {item.type === 'folder'
            ? 'This removes the folder and everything inside it from media storage.'
            : 'This removes the file from media storage.'}{' '}
          It cannot be undone. Associated completed torrents are also removed from the download queue.
        </p>
        <label className="checkbox-row">
          <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} disabled={busy} />
          <span>
            <strong>I understand this permanently deletes the files.</strong>
            <small>They will not be moved to a recycle bin.</small>
          </span>
        </label>
        {error && <p className="library-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="button secondary" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="button" className="button destructive" onClick={onConfirm} disabled={busy || !confirmed}>
            {busy ? 'Deleting…' : 'Delete permanently'}
          </button>
        </div>
      </section>
    </div>
  )
}

export default function LibraryBrowser({ api, Icon, formatBytes, storage, onNotice, onDeleted }) {
  const [destination, setDestination] = useState('movies')
  const [path, setPath] = useState('')
  const [listing, setListing] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [revision, setRevision] = useState(0)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState(null)
  const selectedShare = storage.find((item) => item.destination === destination)
  const label = destination === 'movies' ? 'Movies' : 'Series'
  const currentListing = listing?.destination === destination && listing.path === path ? listing : null

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    api(`/api/library/${destination}?path=${encodeURIComponent(path)}`, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setListing(result) })
      .catch((failure) => { if (!controller.signal.aborted) { setError(failure.message); setListing(null) } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [api, destination, path, revision])

  const deleteItem = async () => {
    setDeleting(true)
    setDeleteError(null)
    try {
      const result = await api(`/api/library/${destination}/delete`, {
        method: 'POST',
        body: JSON.stringify({ path: deleteTarget.path, version: deleteTarget.version, confirm_delete: true }),
      })
      setDeleteTarget(null)
      setRevision((value) => value + 1)
      onNotice(result.message, 'success')
      onDeleted()
    } catch (failure) {
      setDeleteError(failure.message)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="library-browser">
      <div className="library-toolbar">
        <div className="mode-toggle library-share-toggle" role="group" aria-label="Choose media share">
          {['movies', 'series'].map((key) => (
            <button
              type="button"
              key={key}
              className={destination === key ? 'active' : ''}
              aria-pressed={destination === key}
              onClick={() => { setDestination(key); setPath('') }}
            >
              <Icon name={key === 'movies' ? 'film' : 'tv'} size={15} />
              <span>{key === 'movies' ? 'Movies' : 'Series'}</span>
            </button>
          ))}
        </div>
        <button type="button" className="button secondary compact" onClick={() => setRevision((value) => value + 1)} disabled={loading}>
          <Icon name="refresh" size={15} className={loading ? 'spin' : ''} />
          <span>Refresh list</span>
        </button>
      </div>

      <div className="library-location">
        <button
          type="button"
          className="button secondary compact"
          onClick={() => setPath(path.split('/').slice(0, -1).join('/'))}
          disabled={!path || loading}
        >
          <Icon name="arrowUp" size={15} />
          <span>Up</span>
        </button>
        <div className="library-path-info">
          <strong className="mono">{label}{path ? ` / ${path}` : ' /'}</strong>
          <small className="mono">{selectedShare?.share || selectedShare?.path || 'Windows media share'}</small>
        </div>
      </div>

      {error && <p className="library-error" role="alert">{error}</p>}

      {loading ? (
        <div className="library-loading" role="status">
          <div className="skeleton library-skeleton-row" />
          <div className="skeleton library-skeleton-row" />
          <div className="skeleton library-skeleton-row" />
          <span className="sr-only">Loading library…</span>
        </div>
      ) : currentListing && (
        <>
          <p className="library-message" role="status">
            {currentListing.entries.length} {currentListing.entries.length === 1 ? 'item' : 'items'} in this folder. Delete removes files permanently from media storage.
          </p>
          <div className="table-wrap">
            {currentListing.entries.length > 0 ? (
              <table className="library-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Type</th>
                    <th className="num-col">Size</th>
                    <th className="num-col">Modified</th>
                    <th className="actions-col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {currentListing.entries.map((item) => (
                    <tr key={item.path} className="library-row">
                      <td className="library-name" data-label="Name">
                        {item.type === 'folder' ? (
                          <button type="button" className="library-folder" onClick={() => setPath(item.path)}>
                            <Icon name="folder" size={17} />
                            <strong>{item.name}</strong>
                          </button>
                        ) : (
                          <div className="library-file">
                            <Icon name="file" size={16} />
                            <strong>{item.name}</strong>
                          </div>
                        )}
                      </td>
                      <td className="library-type" data-label="Type">
                        <span className="type-pill">{item.type === 'folder' ? 'Folder' : 'File'}</span>
                      </td>
                      <td className="library-size num" data-label="Size">{item.type === 'folder' ? '—' : formatBytes(item.size)}</td>
                      <td className="library-modified num" data-label="Modified">{new Date(item.modified * 1000).toLocaleDateString()}</td>
                      <td className="library-actions" data-label="Actions">
                        <button
                          type="button"
                          className="button destructive-subtle library-delete"
                          disabled={!selectedShare?.mounted || !selectedShare?.writable}
                          onClick={() => { setDeleteError(null); setDeleteTarget(item) }}
                          aria-label={`Permanently delete ${item.name}`}
                        >
                          <Icon name="trash" size={15} />
                          <span>Delete</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="empty-state">
                <span className="empty-icon" aria-hidden="true"><Icon name="folder" size={22} /></span>
                <strong>This folder is empty</strong>
                <span>Files saved to {label} will appear here.</span>
              </div>
            )}
          </div>
        </>
      )}

      {deleteTarget && (
        <ConfirmDelete
          item={deleteTarget}
          label={label}
          busy={deleting}
          error={deleteError}
          onClose={() => setDeleteTarget(null)}
          onConfirm={deleteItem}
          Icon={Icon}
        />
      )}
    </div>
  )
}
