import { useState } from 'react'
import type { MetricDefinition, TableMeta } from '../types'

interface Props {
  table: TableMeta
  onChange: (updated: TableMeta) => void
}

const EMPTY_METRIC: MetricDefinition = {
  name: '',
  human_terms: [],
  formula: '',
  requires_tables: [],
  description: '',
  group_by: [],
  filter_dimensions: [],
}

function TagInput({
  label, values, onChange, placeholder,
}: {
  label: string
  values: string[]
  onChange: (v: string[]) => void
  placeholder?: string
}) {
  const [input, setInput] = useState('')
  const add = () => {
    const v = input.trim()
    if (v && !values.includes(v)) onChange([...values, v])
    setInput('')
  }
  return (
    <div>
      <label className="block text-xs font-medium text-gray-600 mb-1">{label}</label>
      <div className="flex flex-wrap gap-1 mb-1">
        {values.map((v, i) => (
          <span key={i} className="flex items-center gap-1 bg-blue-100 text-blue-700 text-xs px-2 py-0.5 rounded-full">
            {v}
            <button onClick={() => onChange(values.filter((_, j) => j !== i))} className="hover:text-red-500">×</button>
          </span>
        ))}
      </div>
      <div className="flex gap-2">
        <input
          className="flex-1 border border-gray-300 rounded px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-blue-500"
          value={input}
          placeholder={placeholder ?? 'Type and press Enter…'}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), add())}
        />
        <button onClick={add} className="text-xs px-2 py-1 bg-gray-100 rounded hover:bg-gray-200">Add</button>
      </div>
    </div>
  )
}

function MetricCard({
  metric, index, tableName, onUpdate, onDelete,
}: {
  metric: MetricDefinition
  index: number
  tableName: string
  onUpdate: (patch: Partial<MetricDefinition>) => void
  onDelete: () => void
}) {
  const [open, setOpen] = useState(true)

  return (
    <div className="border border-gray-200 rounded-lg overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 bg-gray-50 border-b border-gray-200">
        <div className="flex items-center gap-2">
          <button onClick={() => setOpen(o => !o)} className="text-gray-400 text-xs">{open ? '▾' : '▸'}</button>
          <span className="font-semibold text-gray-800">{metric.name || <span className="text-gray-400 italic">unnamed metric</span>}</span>
          {metric.review_flag && (
            <span className="text-xs bg-amber-100 text-amber-700 px-2 py-0.5 rounded-full">needs review</span>
          )}
        </div>
        <button onClick={onDelete} className="text-xs text-red-400 hover:text-red-600">Remove</button>
      </div>

      {open && (
        <div className="p-4 space-y-4">
          {metric.review_flag && (
            <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-3 py-2">⚠ {metric.review_flag}</p>
          )}

          {/* Name */}
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Metric Name <span className="text-red-400">*</span></label>
            <input
              className="w-full border border-gray-300 rounded px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
              value={metric.name}
              placeholder="e.g. revenue_by_employee"
              onChange={e => onUpdate({ name: e.target.value })}
            />
          </div>

          {/* Formula */}
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">SQL Formula <span className="text-red-400">*</span></label>
            <input
              className="w-full border border-gray-300 rounded px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
              value={metric.formula}
              placeholder="e.g. SUM(invoice_amount)"
              onChange={e => onUpdate({ formula: e.target.value })}
            />
          </div>

          {/* GROUP BY */}
          <TagInput
            label="GROUP BY columns"
            values={metric.group_by ?? []}
            onChange={v => onUpdate({ group_by: v })}
            placeholder="e.g. employee_id  (press Enter)"
          />

          {/* WHERE / filter dimensions */}
          <TagInput
            label="WHERE / Filter dimensions (optional parameters)"
            values={metric.filter_dimensions ?? []}
            onChange={v => onUpdate({ filter_dimensions: v })}
            placeholder="e.g. region, date_range, status  (press Enter)"
          />

          {/* Description */}
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Description</label>
            <input
              className="w-full border border-gray-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              value={metric.description ?? ''}
              placeholder="What does this metric measure?"
              onChange={e => onUpdate({ description: e.target.value })}
            />
          </div>

          {/* Human terms */}
          <TagInput
            label="User might say… (natural language terms)"
            values={metric.human_terms ?? []}
            onChange={v => onUpdate({ human_terms: v })}
            placeholder="e.g. revenue by employee  (press Enter)"
          />

          {/* Requires tables */}
          <TagInput
            label="Requires tables"
            values={metric.requires_tables ?? [tableName]}
            onChange={v => onUpdate({ requires_tables: v })}
            placeholder="e.g. invoices  (press Enter)"
          />
        </div>
      )}
    </div>
  )
}

export default function MetricsTab({ table, onChange }: Props) {
  const metrics = table.metrics ?? []

  const updateMetric = (i: number, patch: Partial<MetricDefinition>) => {
    onChange({ ...table, metrics: metrics.map((m, idx) => idx === i ? { ...m, ...patch } : m) })
  }

  const deleteMetric = (i: number) => {
    onChange({ ...table, metrics: metrics.filter((_, idx) => idx !== i) })
  }

  const addMetric = () => {
    onChange({ ...table, metrics: [...metrics, { ...EMPTY_METRIC, requires_tables: [table.name] }] })
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-gray-500">
          Define metrics for this table. Each metric becomes a named formula Claude can use when answering questions.
        </p>
        <button
          onClick={addMetric}
          className="shrink-0 px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 flex items-center gap-1"
        >
          + Add Metric
        </button>
      </div>

      {metrics.length === 0 && (
        <div className="text-center py-10 text-gray-400 border-2 border-dashed border-gray-200 rounded-lg">
          <p className="font-medium">No metrics yet</p>
          <p className="text-sm mt-1">Click "+ Add Metric" to define revenue, counts, ratios, etc.</p>
        </div>
      )}

      {metrics.map((m, i) => (
        <MetricCard
          key={i}
          metric={m}
          index={i}
          tableName={table.name}
          onUpdate={patch => updateMetric(i, patch)}
          onDelete={() => deleteMetric(i)}
        />
      ))}
    </div>
  )
}
