import { adaptAnalysisRequest, adaptAnalysisResponse } from '../adapters/hybridAnalysisAdapter'
import type {
  AnalysisRequestViewModel,
  AnalysisViewModel,
  HybridConflictAnalysisResponseDTO,
} from '../types/analysis'
import { apiMode, delay, requestJson } from './client'
import { buildMockAnalysisResponse } from './mock/hybridAnalysisMock'

// Runs the hybrid conflict analysis. In mock mode it returns a clearly-labelled
// synthetic result; in real mode it POSTs to the backend and surfaces any error
// (never silently falling back to mock).
export async function analyzeHybrid(
  request: AnalysisRequestViewModel,
): Promise<AnalysisViewModel> {
  if (apiMode === 'mock') {
    const dto = buildMockAnalysisResponse({ requirementIds: request.requirementIds })
    await delay(250)
    return adaptAnalysisResponse(dto)
  }
  const body = JSON.stringify(adaptAnalysisRequest(request))
  const dto = await requestJson<HybridConflictAnalysisResponseDTO>(
    '/api/requirement-relations/analyze-hybrid',
    { method: 'POST', body },
  )
  return adaptAnalysisResponse(dto)
}
