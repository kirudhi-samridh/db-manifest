import { useEffect, useState } from 'react'
import { fetchRuns } from '../api'
import type { RunInfo } from '../types'

interface Props { onSelect: (runId: string) => void }

export default function RunSelector({ onSelect }: Props) {
  const [runs, setRuns] = useState<RunInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    fetchRuns()
      .then(setRuns)
      .catch(() => setError('Cannot reach API. Is the backend running?'))
      .finally(() => setLoading(false))
  }, [])

  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-gray-50 p-8">
      <div className="w-full max-w-2xl">
        {/* Header */}
        <div className="mb-8">
          <h1 className="text-3xl font-bold text-gray-900">Ellamaa</h1>
          <p className="text-gray-500 mt-1">Living Metadata — Human Review Console</p>
        </div>

        {loading && <p className="text-gray-400">Loading runs…</p>}
        {error   && <p className="text-red-500 bg-red-50 border border-red-200 rounded p-3">{error}</p>}

        {!loading && !error && runs.length === 0 && (
          <div className="bg-white border rounded-lg p-6 text-center text-gray-500">
            <p className="font-medium">No scanner runs found.</p>
            <p className="text-sm mt-1">Run <code className="bg-gray-100 px-1 rounded">python run_scanner.py --config config/connection.yaml</code> first.</p>
          </div>
        )}

        <div className="space-y-3">
          {runs.map(run => {
            const pct = run.tables_total > 0
              ? Math.round((run.tables_reviewed / run.tables_total) * 100)
              : 0
            const isApproved = run.review_status === 'APPROVED'
            return (
              <div
                key={run.id}
                className="bg-white border border-gray-200 rounded-lg p-5 hover:border-blue-400 hover:shadow-sm transition cursor-pointer"
                onClick={() => onSelect(run.id)}
              >
                <div className="flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-semibold text-gray-700">{run.id}</span>
                      <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                        isApproved
                          ? 'bg-green-100 text-green-700'
                          : 'bg-yellow-100 text-yellow-700'
                      }`}>
                        {run.review_status}
                      </span>
                    </div>
                    <p className="text-gray-500 text-sm mt-1">
                      <span className="font-medium text-gray-700">{run.db_name}</span>
                      {' · '}{run.db_type}
                      {' · '}{run.tables_total} tables
                    </p>
                  </div>
                  <button className="text-blue-600 text-sm font-medium hover:underline">
                    Review →
                  </button>
                </div>

                {/* Progress bar */}
                <div className="mt-3">
                  <div className="flex justify-between text-xs text-gray-400 mb-1">
                    <span>{run.tables_reviewed} / {run.tables_total} tables reviewed</span>
                    <span>{pct}%</span>
                  </div>
                  <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all ${isApproved ? 'bg-green-500' : 'bg-blue-500'}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
