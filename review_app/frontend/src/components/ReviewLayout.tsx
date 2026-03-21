import { useEffect, useState, useCallback } from 'react'
import { fetchManifest, saveManifest, approveManifest } from '../api'
import type { Manifest, TableMeta } from '../types'
import TableSidebar from './TableSidebar'
import TablePanel from './TablePanel'

interface Props {
  runId: string
  onBack: () => void
}

export default function ReviewLayout({ runId, onBack }: Props) {
  const [manifest, setManifest]       = useState<Manifest | null>(null)
  const [activeTable, setActiveTable] = useState<string>('')
  const [saving, setSaving]           = useState(false)
  const [saveMsg, setSaveMsg]         = useState('')
  const [loading, setLoading]         = useState(true)

  useEffect(() => {
    fetchManifest(runId)
      .then(m => {
        setManifest(m)
        if (m.tables.length > 0) setActiveTable(m.tables[0].name)
      })
      .finally(() => setLoading(false))
  }, [runId])

  const updateTable = useCallback((updated: TableMeta) => {
    setManifest(prev => {
      if (!prev) return prev
      return {
        ...prev,
        tables: prev.tables.map(t => t.name === updated.name ? updated : t),
      }
    })
  }, [])

  const handleSave = async () => {
    if (!manifest) return
    setSaving(true)
    await saveManifest(runId, manifest)
    setSaveMsg('Saved ✓')
    setSaving(false)
    setTimeout(() => setSaveMsg(''), 2000)
  }

  const handleApprove = async () => {
    if (!manifest) return
    setSaving(true)
    await approveManifest(runId, { ...manifest, review_status: 'APPROVED' })
    setManifest(prev => prev ? { ...prev, review_status: 'APPROVED' } : prev)
    setSaveMsg('Approved & exported ✓')
    setSaving(false)
    setTimeout(() => setSaveMsg(''), 3000)
  }

  if (loading) return <div className="flex items-center justify-center min-h-screen text-gray-400">Loading manifest…</div>
  if (!manifest) return <div className="flex items-center justify-center min-h-screen text-red-500">Failed to load manifest.</div>

  const reviewed = manifest.tables.filter(t => t._reviewed).length
  const total    = manifest.tables.length
  const pct      = total > 0 ? Math.round((reviewed / total) * 100) : 0
  const allDone  = reviewed === total

  const activeTableObj = manifest.tables.find(t => t.name === activeTable) ?? manifest.tables[0]

  return (
    <div className="flex flex-col h-screen">
      {/* Top bar */}
      <header className="flex items-center justify-between px-5 py-3 bg-white border-b border-gray-200 shrink-0">
        <div className="flex items-center gap-4">
          <button onClick={onBack} className="text-gray-400 hover:text-gray-700 text-sm">← Runs</button>
          <div>
            <span className="font-semibold text-gray-800">{manifest.db_name}</span>
            <span className="text-gray-400 text-sm ml-2">/ {runId}</span>
          </div>
          <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
            manifest.review_status === 'APPROVED'
              ? 'bg-green-100 text-green-700'
              : 'bg-yellow-100 text-yellow-700'
          }`}>
            {manifest.review_status}
          </span>
        </div>

        <div className="flex items-center gap-4">
          {/* Progress */}
          <div className="flex items-center gap-2">
            <div className="w-32 h-1.5 bg-gray-100 rounded-full overflow-hidden">
              <div className="h-full bg-blue-500 rounded-full transition-all" style={{ width: `${pct}%` }} />
            </div>
            <span className="text-xs text-gray-500">{reviewed}/{total} reviewed</span>
          </div>

          {saveMsg && <span className="text-green-600 text-sm font-medium">{saveMsg}</span>}

          <button
            onClick={handleSave}
            disabled={saving}
            className="px-3 py-1.5 text-sm border border-gray-300 rounded hover:bg-gray-50 disabled:opacity-50"
          >
            Save Draft
          </button>
          <button
            onClick={handleApprove}
            disabled={saving || !allDone}
            title={!allDone ? `Approve all ${total} tables first` : ''}
            className="px-3 py-1.5 text-sm bg-green-600 text-white rounded hover:bg-green-700 disabled:opacity-40"
          >
            Export Approved
          </button>
        </div>
      </header>

      {/* Body */}
      <div className="flex flex-1 overflow-hidden">
        <TableSidebar
          tables={manifest.tables}
          activeTable={activeTable}
          onSelect={setActiveTable}
        />
        <main className="flex-1 overflow-y-auto">
          {activeTableObj && (
            <TablePanel
              table={activeTableObj}
              onChange={updateTable}
              onSave={handleSave}
            />
          )}
        </main>
      </div>
    </div>
  )
}
