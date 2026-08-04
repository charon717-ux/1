import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import * as policyApi from '../../../api/policyEvidence'
import { ApiClientError, ContractMismatchError } from '../../../api/errors'
import { usePolicyEvidenceDetails } from './usePolicyEvidenceDetails'
import { makeApplicability, makeDocument, makeVersion } from './testFixtures'

vi.mock('../../../api/policyEvidence')

function Harness() {
  const details = usePolicyEvidenceDetails()
  const v = Object.values(details.versionsByPolicy)[0]
  const a = Object.values(details.applicability)[0]
  return (
    <div>
      <button onClick={() => details.loadVersions('POL-1')}>loadVersions</button>
      <button onClick={() => details.loadVersion('VER-1')}>loadVersion</button>
      <button
        onClick={() => details.loadApplicability('VER-1', { query_date: '2024-01-01', jurisdiction_id: 'CN' })}
      >
        loadApplicability
      </button>
      <pre data-testid="state">{JSON.stringify({ vStatus: v?.status ?? null, vErr: v?.error ?? null, aStatus: a?.status ?? null, aErr: a?.error ?? null })}</pre>
    </div>
  )
}

function state() {
  const el = screen.getByTestId('state')
  return JSON.parse(el.textContent ?? '{}')
}

beforeEach(() => {
  vi.mocked(policyApi.getPolicyVersions).mockResolvedValue({ policy: makeDocument(), versions: [makeVersion()] })
  vi.mocked(policyApi.getPolicyVersion).mockResolvedValue(makeVersion())
  vi.mocked(policyApi.evaluateVersionApplicability).mockResolvedValue(makeApplicability())
})

afterEach(() => vi.resetAllMocks())

describe('usePolicyEvidenceDetails', () => {
  it('loads versions into a success state', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vStatus).toBe('success'))
  })

  it('maps a 404 without "version" to policy_not_found', async () => {
    const user = userEvent.setup()
    vi.mocked(policyApi.getPolicyVersions).mockRejectedValueOnce(new ApiClientError('NOT_FOUND', 'policy X not found', 404))
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vErr).toBe('policy_not_found'))
  })

  it('maps a 404 mentioning version to version_not_found', async () => {
    const user = userEvent.setup()
    vi.mocked(policyApi.getPolicyVersions).mockRejectedValueOnce(new ApiClientError('NOT_FOUND', 'policy version X not found', 404))
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vErr).toBe('version_not_found'))
  })

  it('maps a network error to network_error', async () => {
    const user = userEvent.setup()
    vi.mocked(policyApi.getPolicyVersions).mockRejectedValueOnce(new ApiClientError('NETWORK_UNAVAILABLE', 'offline', 0, true))
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vErr).toBe('network_error'))
  })

  it('maps a timeout to timeout', async () => {
    const user = userEvent.setup()
    vi.mocked(policyApi.getPolicyVersions).mockRejectedValueOnce(new ApiClientError('REQUEST_TIMEOUT', 'slow', 0))
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vErr).toBe('timeout'))
  })

  it('maps a 400 to validation_error', async () => {
    const user = userEvent.setup()
    vi.mocked(policyApi.getPolicyVersions).mockRejectedValueOnce(new ApiClientError('BAD_REQUEST', 'bad', 400))
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vErr).toBe('validation_error'))
  })

  it('maps a ContractMismatchError to contract_mismatch', async () => {
    const user = userEvent.setup()
    vi.mocked(policyApi.getPolicyVersions).mockRejectedValueOnce(new ContractMismatchError('missing field'))
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vErr).toBe('contract_mismatch'))
  })

  it('falls back to unknown for an unexpected error', async () => {
    const user = userEvent.setup()
    vi.mocked(policyApi.getPolicyVersions).mockRejectedValueOnce(new Error('boom'))
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vErr).toBe('unknown'))
  })

  it('caches a successful version load (does not refetch)', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    await waitFor(() => expect(state().vStatus).toBe('success'))
    expect(policyApi.getPolicyVersions).toHaveBeenCalledTimes(1)
    // Second click on the already-loaded key must not trigger another fetch.
    await user.click(screen.getByRole('button', { name: 'loadVersions' }))
    expect(policyApi.getPolicyVersions).toHaveBeenCalledTimes(1)
  })

  it('loads an applicability verdict keyed by version+date+jurisdiction', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'loadApplicability' }))
    await waitFor(() => expect(state().aStatus).toBe('success'))
    expect(policyApi.evaluateVersionApplicability).toHaveBeenCalledWith('VER-1', { query_date: '2024-01-01', jurisdiction_id: 'CN' })
  })
})
