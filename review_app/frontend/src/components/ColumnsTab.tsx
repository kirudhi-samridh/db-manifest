import type { ColumnMeta, TableMeta } from '../types'

interface Props {
  table: TableMeta
  onChange: (updated: TableMeta) => void
}

function Badge({ label, color }: { label: string; color: string }) {
  return (
    <span className={`text-xs px-1.5 py-0.5 rounded-full font-medium ${color}`}>
      {label}
    </span>
  )
}

function tags(col: ColumnMeta) {
  const result: { label: string; color: string }[] = []
  if (col.is_primary_key)    result.push({ label: 'PK', color: 'bg-purple-100 text-purple-700' })
  if (col.is_foreign_key)    result.push({ label: `FK→${col.joins_to_table}`, color: 'bg-indigo-100 text-indigo-700' })
  if (col.is_time_dimension) result.push({ label: 'TIME', color: 'bg-cyan-100 text-cyan-700' })
  if (col.likely_enum)       result.push({ label: 'ENUM', color: 'bg-blue-100 text-blue-700' })
  if (col.skip || col.exclude) result.push({ label: col.skip ? 'SKIP' : 'EXCLUDE', color: 'bg-gray-200 text-gray-500' })
  if (col.aggregatable?.length) result.push({ label: col.aggregatable.join('/'), color: 'bg-emerald-100 text-emerald-700' })
  if (col.groupable)         result.push({ label: 'GROUP BY', color: 'bg-teal-100 text-teal-700' })
  return result
}

export default function ColumnsTab({ table, onChange }: Props) {
  const updateCol = (colName: string, patch: Partial<ColumnMeta>) => {
    onChange({
      ...table,
      columns: table.columns.map(c => c.name === colName ? { ...c, ...patch } : c),
    })
  }

  const confColor = (c: string) =>
    c === 'HIGH' ? 'text-green-600' : c === 'MEDIUM' ? 'text-amber-600' : 'text-red-500'

  return (
    <div className="space-y-2">
      {table.columns.map(col => (
        <div key={col.name} className={`border rounded-lg p-4 ${
          col.skip || col.exclude ? 'opacity-50 bg-gray-50' : 'bg-white border-gray-200'
        }`}>
          <div className="flex items-start justify-between gap-4">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-mono text-sm font-semibold text-gray-800">{col.name}</span>
                <span className="text-xs text-gray-400">{col.data_type}</span>
                <span className={`text-xs font-medium ${confColor(col.confidence)}`}>
                  {col.confidence}
                </span>
                {tags(col).map((t, i) => <Badge key={i} {...t} />)}
              </div>

              {/* Skip/exclude reason */}
              {(col.skip_reason || col.exclude_reason) && (
                <p className="text-xs text-gray-400 mt-1 italic">{col.skip_reason ?? col.exclude_reason}</p>
              )}

              {/* FK info */}
              {col.is_foreign_key && col.joins_to_table && (
                <p className="text-xs text-indigo-500 mt-1">
                  Joins to {col.joins_to_table}.{col.joins_to_column}
                </p>
              )}
            </div>

            {/* Editable human label */}
            <input
              className="border border-gray-300 rounded px-2 py-1 text-xs w-44 focus:outline-none focus:ring-1 focus:ring-blue-500"
              placeholder="Human label…"
              value={col.human_label ?? ''}
              onChange={e => updateCol(col.name, { human_label: e.target.value })}
            />
          </div>

          {/* Business description */}
          {col.business_description && (
            <p className="text-xs text-gray-500 mt-2">{col.business_description}</p>
          )}

          {/* Value range */}
          {col.value_range && (
            <p className="text-xs text-gray-400 mt-1">
              Range: {String(col.value_range.min)} – {String(col.value_range.max)}
              {col.value_range.avg != null && ` (avg ${String(col.value_range.avg)})`}
            </p>
          )}

          {/* Review flags */}
          {(col.review_flags ?? []).length > 0 && (
            <div className="mt-2 space-y-1">
              {(col.review_flags ?? []).map((f, i) => (
                <p key={i} className="text-xs text-amber-700 bg-amber-50 rounded px-2 py-1">⚠ {f}</p>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
