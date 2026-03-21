import type { ColumnMeta, TableMeta } from '../types'

interface Props {
  columns: ColumnMeta[]
  table: TableMeta
  onChange: (updated: TableMeta) => void
}

export default function EnumEditor({ columns, table, onChange }: Props) {
  const updateEnumValue = (colName: string, rawVal: string, label: string) => {
    const updatedCols = table.columns.map(col => {
      if (col.name !== colName) return col
      return { ...col, enum_values: { ...col.enum_values, [rawVal]: label } }
    })
    onChange({ ...table, columns: updatedCols })
  }

  const updateHumanLabel = (colName: string, label: string) => {
    const updatedCols = table.columns.map(col =>
      col.name === colName ? { ...col, human_label: label } : col
    )
    onChange({ ...table, columns: updatedCols })
  }

  return (
    <div className="space-y-6">
      <p className="text-sm text-gray-500">
        Label each detected enum value with its business meaning.
        These will be used by Claude when generating SQL filters.
      </p>

      {columns.map(col => {
        const entries = Object.entries(col.enum_values ?? {})
        const unlabeled = entries.filter(([, v]) => !v || v.startsWith('UNKNOWN')).length

        return (
          <div key={col.name} className="border border-gray-200 rounded-lg overflow-hidden">
            {/* Column header */}
            <div className={`px-4 py-3 flex items-center justify-between ${
              unlabeled > 0 ? 'bg-amber-50 border-b border-amber-200' : 'bg-green-50 border-b border-green-200'
            }`}>
              <div>
                <span className="font-semibold text-gray-800">{col.name}</span>
                <span className="ml-2 text-xs text-gray-500">{col.data_type}</span>
                {unlabeled > 0
                  ? <span className="ml-2 text-xs text-amber-600">{unlabeled} unlabeled</span>
                  : <span className="ml-2 text-xs text-green-600">✓ all labeled</span>
                }
              </div>
              <div className="flex items-center gap-2">
                <label className="text-xs text-gray-500">Human label:</label>
                <input
                  className="border border-gray-300 rounded px-2 py-1 text-xs w-40 focus:outline-none focus:ring-1 focus:ring-blue-500"
                  placeholder={col.name.replace(/_/g, ' ')}
                  value={col.human_label ?? ''}
                  onChange={e => updateHumanLabel(col.name, e.target.value)}
                />
              </div>
            </div>

            {/* Value → label grid */}
            <div className="divide-y divide-gray-100">
              {entries.length === 0 && (
                <p className="px-4 py-3 text-sm text-gray-400 italic">No sample values detected.</p>
              )}
              {entries.map(([rawVal, currentLabel]) => {
                const needsLabel = !currentLabel || currentLabel.startsWith('UNKNOWN')
                return (
                  <div key={rawVal} className="flex items-center px-4 py-2 gap-4 hover:bg-gray-50">
                    <span className="w-24 font-mono text-sm text-gray-600 shrink-0 bg-gray-100 px-2 py-0.5 rounded">
                      {rawVal}
                    </span>
                    <span className="text-gray-400 text-sm shrink-0">→</span>
                    <input
                      className={`flex-1 border rounded px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                        needsLabel
                          ? 'border-amber-300 bg-amber-50 placeholder-amber-400'
                          : 'border-gray-300'
                      }`}
                      placeholder="Enter business meaning…"
                      value={needsLabel ? '' : currentLabel}
                      onChange={e => updateEnumValue(col.name, rawVal, e.target.value)}
                    />
                  </div>
                )
              })}
            </div>
          </div>
        )
      })}
    </div>
  )
}
