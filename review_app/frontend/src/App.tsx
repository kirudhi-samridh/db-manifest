import { useState } from 'react'
import RunSelector from './components/RunSelector'
import ReviewLayout from './components/ReviewLayout'

export default function App() {
  const [selectedRun, setSelectedRun] = useState<string | null>(null)

  if (selectedRun) {
    return <ReviewLayout runId={selectedRun} onBack={() => setSelectedRun(null)} />
  }
  return <RunSelector onSelect={setSelectedRun} />
}
