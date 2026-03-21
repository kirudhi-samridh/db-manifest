import { useState } from 'react'
import type { TableMeta } from '../types'
import EnumEditor from './EnumEditor'
import ColumnsTab from './ColumnsTab'
import MetricsTab from './MetricsTab'
import FiltersTab from './FiltersTab'

interface Props {
  table: TableMeta
  onChange: (updated: TableMeta) => void
  onSave: () => void   // auto-save when marking reviewed
}

type Tab = 'overview' | 'enums' | 'columns' | 'metrics' | 'filters' | 'flags'

export default function TablePanel({ table, onChange, onSave }: Props) {
  const [tab, setTab] = useState<Tab>('enums')

  const enumCols  = (table.columns ?? []).filter(c => c.likely_enum)
  const flagCount = (table.review_flags ?? []).length + (table.columns ?? []).flatMap(c => c.review_flags ?? []).length

  const tabs: { id: Tab; label: string; count?: number; warn?: boolean }[] = [
    { id: 'overview', label: 'Overview' },
    { id: 'enums',    label: 'Enums',    count: enumCols.length },
    { id: 'columns',  label: 'Columns',  count: (table.columns ?? []).length },
    { id: 'metrics',  label: 'Metrics',  count: (table.metrics ?? []).length },
    { id: 'filters',  label: 'Mandatory Filters', count: (table.mandatory_filters ?? []).length, warn: (table.mandatory_filters ?? []).length === 0 },
    { id: 'flags',    label: 'Flags',    count: flagCount },
  ]

  const set = (patch: Partial<TableMeta>) => onChange({ ...table, ...patch })

  const markReviewed = () => {
    onChange({ ...table, _reviewed: true, _reviewed_date: new Date().toISOString() })
    setTimeout(onSave, 100)   // auto-save after state propagates
  }

  return (
    <div className="p-6 max-w-5xl">
      {/* Table header */}
      <div className="flex items-start justify-between mb-4">
        <div>
          <h2 className="text-xl font-bold text-gray-900">{table.name}</h2>
          <p className="text-sm text-gray-400">
            {table.schema} · {table.row_count?.toLocaleString() ?? '?'} rows
          </p>
        </div>
        <button
          onClick={markReviewed}
          className={`px-4 py-2 rounded text-sm font-medium transition ${
            table._reviewed
              ? 'bg-green-100 text-green-700 border border-green-300'
              : 'bg-blue-600 text-white hover:bg-blue-700'
          }`}
        >
          {table._reviewed ? '✓ Reviewed' : 'Mark as Reviewed'}
        </button>
      </div>

      {/* Tabs */}
      <div className="flex gap-1 border-b border-gray-200 mb-6">
        {tabs.map(t => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px transition ${
              tab === t.id
                ? 'border-blue-600 text-blue-700'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            {t.label}
            {(t.count ?? 0) > 0 && (
              <span className={`ml-1.5 text-xs px-1.5 py-0.5 rounded-full ${
                tab === t.id ? 'bg-blue-100 text-blue-600' : 'bg-gray-100 text-gray-500'
              }`}>
                {t.count}
              </span>
            )}
            {t.warn && (t.count ?? 0) === 0 && (
              <span className="ml-1.5 text-xs text-amber-500" title="No mandatory filters defined">⚠</span>
            )}
          </button>
        ))}
      </div>

      {/* Tab content */}
      {tab === 'overview' && (
        <div className="space-y-5">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Business Purpose</label>
            <textarea
              rows={2}
              className="w-full border border-gray-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              value={table.business_purpose ?? ''}
              onChange={e => set({ business_purpose: e.target.value })}
              placeholder="One sentence describing what this table stores…"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Typical Questions</label>
            <div className="space-y-2">
              {(table.typical_questions ?? []).map((q, i) => (
                <input
                  key={i}
                  className="w-full border border-gray-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  value={q}
                  onChange={e => {
                    const qs = [...(table.typical_questions ?? [])]
                    qs[i] = e.target.value
                    set({ typical_questions: qs })
                  }}
                />
              ))}
            </div>
          </div>
          {table.claude_notes && (
            <div className="bg-blue-50 border border-blue-200 rounded p-3 text-sm text-blue-800">
              <span className="font-medium">Claude notes: </span>{table.claude_notes}
            </div>
          )}
        </div>
      )}

      {tab === 'enums' && (
        enumCols.length === 0
          ? <p className="text-gray-400 text-sm">No enum columns detected for this table.</p>
          : <EnumEditor columns={enumCols} table={table} onChange={onChange} />
      )}

      {tab === 'columns'  && <ColumnsTab table={table} onChange={onChange} />}
      {tab === 'metrics'  && <MetricsTab table={table} onChange={onChange} />}
      {tab === 'filters'  && <FiltersTab table={table} onChange={onChange} />}

      {tab === 'flags' && (
        <div className="space-y-3">
          {flagCount === 0
            ? <p className="text-gray-400 text-sm">No review flags — all clear.</p>
            : <>
                {(table.review_flags ?? []).map((f, i) => (
                  <div key={i} className="flex items-start gap-2 bg-amber-50 border border-amber-200 rounded p-3 text-sm text-amber-800">
                    <span className="mt-0.5">⚠</span><span>{f}</span>
                  </div>
                ))}
                {(table.columns ?? []).flatMap(col =>
                  (col.review_flags ?? []).map((f, i) => (
                    <div key={`${col.name}-${i}`} className="bg-amber-50 border border-amber-200 rounded p-3 text-sm">
                      <span className="font-medium text-amber-900">{col.name}: </span>
                      <span className="text-amber-800">{f}</span>
                    </div>
                  ))
                )}
              </>
          }
        </div>
      )}
    </div>
  )
}
