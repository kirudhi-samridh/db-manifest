import type { TableMeta } from '../types'

interface Props {
  tables: TableMeta[]
  activeTable: string
  onSelect: (name: string) => void
}

export default function TableSidebar({ tables, activeTable, onSelect }: Props) {
  return (
    <aside className="w-56 shrink-0 bg-white border-r border-gray-200 overflow-y-auto">
      <div className="px-3 py-3 text-xs font-semibold text-gray-400 uppercase tracking-wider border-b">
        Tables
      </div>
      <nav className="py-1">
        {tables.map(t => {
          const enumCount  = (t.columns ?? []).filter(c => c.likely_enum).length
          const flagCount  = (t.review_flags ?? []).length
          const isActive   = t.name === activeTable
          const isReviewed = !!t._reviewed

          return (
            <button
              key={t.name}
              onClick={() => onSelect(t.name)}
              className={`w-full text-left px-3 py-2 flex items-center justify-between gap-2 text-sm transition
                ${isActive ? 'bg-blue-50 text-blue-700 font-medium' : 'text-gray-700 hover:bg-gray-50'}`}
            >
              <span className="truncate">{t.name}</span>
              <span className="flex items-center gap-1 shrink-0">
                {isReviewed
                  ? <span className="text-green-500 text-xs">✓</span>
                  : flagCount > 0
                    ? <span className="bg-amber-100 text-amber-700 text-xs px-1.5 rounded-full">{flagCount}</span>
                    : enumCount > 0
                      ? <span className="bg-blue-100 text-blue-600 text-xs px-1.5 rounded-full">{enumCount}</span>
                      : null
                }
              </span>
            </button>
          )
        })}
      </nav>
    </aside>
  )
}
