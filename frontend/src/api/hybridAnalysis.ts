import { adaptAnalysisRequest, adaptAnalysisResponse } from '../adapters/hybridAnalysisAdapter'
import type {
  AnalysisRequestViewModel,
  AnalysisViewModel,
  HybridConflictAnalysisResponseDTO,
} from '../types/analysis'
import { validateAnalysisContract } from './contract'
import { apiMode, delay, requestJson } from './client'
import { buildMockAnalysisResponse } from './mock/hybridAnalysisMock'

// Runs the hybrid conflict analysis. In mock mode it returns a clearly-labelled
// synthetic result; in real mode it POSTs to the backend, validates the
// response against the contract, and surfaces any error (never silently
// falling back to mock).
export async function analyzeHybrid(
  request: AnalysisRequestViewModel,
  options?: { signal?: AbortSignal; timeoutMs?: number },
): Promise<AnalysisViewModel> {
  if (apiMode === 'mock') {
    const dto = buildMockAnalysisResponse({ requirementIds: request.requirementIds })
    const configuredDelay = Number(import.meta.env.VITE_E2E_MOCK_DELAY_MS ?? 250)
    await delay(Number.isFinite(configuredDelay) && configuredDelay >= 0 ? configuredDelay : 250, options?.signal)
    return adaptAnalysisResponse(dto)
  }
  const body = JSON.stringify(adaptAnalysisRequest(request))
  const dto = await requestJson<HybridConflictAnalysisResponseDTO>(
    '/api/requirement-relations/analyze-hybrid',
    { method: 'POST', body },
    { signal: options?.signal, timeoutMs: options?.timeoutMs },
  )
  // Real mode: fail closed on any contract drift before adapting/rendering.
  validateAnalysisContract(dto)
  return adaptAnalysisResponse(dto)
}
