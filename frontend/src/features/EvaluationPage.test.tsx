import { render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { EvaluationPage } from './EvaluationPage'

afterEach(() => vi.unstubAllGlobals())

describe('EvaluationPage', () => {
  it('renders only metrics returned by an actual versioned evaluation report', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      run_id: '00000000-0000-0000-0000-000000007001',
      dataset_version: 'golden-requirements-v1',
      evaluator_version: 'phase7-evaluator-v1',
      started_at: '2026-07-16T00:00:00Z',
      completed_at: '2026-07-16T00:00:01Z',
      total_cases: 36,
      passed_cases: 35,
      failed_cases: 1,
      readiness: 'needs_review',
      metrics: [{ key: 'schema_pass_rate', label: 'Schema 通过率', value: 1, numerator: 36, denominator: 36, unit: 'ratio', status: 'pass', threshold: 1, notes: null }],
      case_results: [],
      limitations: ['Fake model baseline'],
    }), { status: 200 })))

    render(<EvaluationPage />)

    await waitFor(() => expect(screen.getByText('Schema 通过率')).toBeInTheDocument())
    expect(screen.getByText('100.00%')).toBeInTheDocument()
    expect(screen.getByText('golden-requirements-v1')).toBeInTheDocument()
    expect(screen.queryByText('未评测')).not.toBeInTheDocument()
  })
})
