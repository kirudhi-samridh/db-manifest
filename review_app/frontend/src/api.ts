import type { Manifest, RunInfo } from './types'

const BASE = '/api'

export async function fetchRuns(): Promise<RunInfo[]> {
  const r = await fetch(`${BASE}/runs`)
  if (!r.ok) throw new Error('Failed to load runs')
  return r.json()
}

export async function fetchManifest(runId: string): Promise<Manifest> {
  const r = await fetch(`${BASE}/runs/${runId}`)
  if (!r.ok) throw new Error('Failed to load manifest')
  return r.json()
}

export async function saveManifest(runId: string, manifest: Manifest): Promise<void> {
  await fetch(`${BASE}/runs/${runId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(manifest),
  })
}

export async function approveManifest(runId: string, manifest: Manifest): Promise<void> {
  await fetch(`${BASE}/runs/${runId}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(manifest),
  })
}
