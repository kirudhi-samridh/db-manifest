import type { MandatoryFilter, TableMeta } from '../types'

interface Props {
  table: TableMeta
  onChange: (updated: TableMeta) => void
}

const EMPTY_FILTER: MandatoryFilter = {
  column: '',
  reason: '',
  always_apply: true,
}

export default function FiltersTab({ table, onChange }: Props) {
  const filters = table.mandatory_filters ?? []

  const update = (i: number, patch: Partial<MandatoryFilter>) => {
    onChange({ ...table, mandatory_filters: filters.map((f, idx) => idx === i ? { ...f, ...patch } : f) })
  }

  const remove = (i: number) => {
    onChange({ ...table, mandatory_filters: filters.filter((_, idx) => idx !== i) })
  }

  const add = () => {
    onChange({ ...table, mandatory_filters: [...filters, { ...EMPTY_FILTER }] })
  }

  // Columns available for selection
  const colNames = (table.columns ?? []).map(c => c.name)

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-sm text-gray-700 font-medium">Mandatory WHERE filters</p>
          <p className="text-sm text-gray-500 mt-0.5">
            Filters that must always be applied to every query on this table —
            e.g. <code className="bg-gray-100 px-1 rounded text-xs">is_deleted = false</code>,{' '}
            <code className="bg-gray-100 px-1 rounded text-xs">tenant_id = :tenant</code>.
            Critical for security and data correctness.
          </p>
        </div>
        <button
          onClick={add}
          className="shrink-0 px-3 py-1.5 text-sm bg-red-600 text-white rounded hover:bg-red-700"
        >
          + Add Filter
        </button>
      </div>

      {filters.length === 0 && (
        <div className="text-center py-10 text-gray-400 border-2 border-dashed border-gray-200 rounded-lg">
          <p className="font-medium">No mandatory filters defined</p>
          <p className="text-sm mt-1">Add filters for multi-tenancy, soft-deletes, environments, etc.</p>
        </div>
      )}

      {filters.map((f, i) => (
        <div key={i} className="border border-red-200 rounded-lg p-4 bg-red-50 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-red-700 uppercase tracking-wide">Mandatory Filter</span>
            <button onClick={() => remove(i)} className="text-xs text-red-400 hover:text-red-600">Remove</button>
          </div>

          <div className="grid grid-cols-2 gap-3">
            {/* Column selector */}
            <div>
              <label className="block text-xs font-medium text-gray-700 mb-1">Column <span className="text-red-500">*</span></label>
              <select
                className="w-full border border-gray-300 rounded px-2 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-red-400"
                value={f.column}
                onChange={e => update(i, { column: e.target.value })}
              >
                <option value="">Select column…</option>
                {colNames.map(c => <option key={c} value={c}>{c}</option>)}
                <option value="__custom__">Custom (type below)</option>
              </select>
              {f.column === '__custom__' && (
                <input
                  className="mt-1 w-full border border-gray-300 rounded px-2 py-1 text-sm focus:outline-none focus:ring-1 focus:ring-red-400"
                  placeholder="column_name"
                  onChange={e => update(i, { column: e.target.value })}
                />
              )}
            </div>

            {/* Always apply toggle */}
            <div className="flex items-end pb-1">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  className="w-4 h-4 accent-red-600"
                  checked={f.always_apply}
                  onChange={e => update(i, { always_apply: e.target.checked })}
                />
                <span className="text-sm text-gray-700">Always inject in every query</span>
              </label>
            </div>
          </div>

          {/* Reason */}
          <div>
            <label className="block text-xs font-medium text-gray-700 mb-1">Reason / Description <span className="text-red-500">*</span></label>
            <input
              className="w-full border border-gray-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
              value={f.reason}
              placeholder="e.g. Prevents cross-tenant data leakage — always filter by tenant_id"
              onChange={e => update(i, { reason: e.target.value })}
            />
          </div>

          {/* Preview */}
          {f.column && f.column !== '__custom__' && (
            <div className="text-xs text-red-600 bg-white border border-red-200 rounded px-3 py-2 font-mono">
              WHERE {f.column} = :value
              {!f.always_apply && ' (optional)'}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
