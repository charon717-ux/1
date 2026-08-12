import { adaptAnalysisResponse } from '../adapters/hybridAnalysisAdapter'
import type { AnalysisViewModel, HybridConflictAnalysisResponseDTO } from '../types/analysis'
import { requestJson } from './client'
import { validateAnalysisContract } from './contract'

// P2-6A one-shot pipeline: free-text natural-language requirements in, a
// ready-to-export conflict analysis out. The backend single-shot extracts each
// requirement into a structured draft, finalizes it (missing fields stay
// flagged and deferred for human review), then runs the hybrid conflict
// analysis (policy evidence surfaces with two or more requirements).
//
// Real mode only — the pipeline is a backend feature; mock mode keeps the
// existing synthetic hybrid analysis.

// Mirror of app/schemas/pipeline.py limits — used by the Composer so client
// validation matches the backend contract instead of silently truncating.
export const PIPELINE_MAX_REQUIREMENTS = 5
export const PIPELINE_MAX_REQUIREMENT_CHARS = 4000

export interface PipelineRunRequest {
  requirements: string[]
  enableSemanticAnalysis: boolean
  enablePolicyEvidence: boolean
  requireHumanConfirmation: boolean
}

export interface PipelineDraftSummary {
  id: string
  title: string
  departmentAlias: string
  jurisdictionId: string
  scenarioType: string
  missingInformation: string[]
}

export interface PipelineSessionSummary {
  sessionId: string
  status: string
  draft: PipelineDraftSummary
}

export interface PipelineRunResult {
  pipelineId: string
  createdAt: string
  requirements: string[]
  draftIds: string[]
  sessions: PipelineSessionSummary[]
  analysis: AnalysisViewModel
  notes: string[]
}

// Splits free text into requirement blocks on blank lines; a paragraph without
// blank lines is a single requirement. Used by the Composer to preview how many
// requirements the pipeline will process.
export function splitRequirementBlocks(text: string): string[] {
  return text
    .split(/\n\s*\n/)
    .map((block) => block.trim())
    .filter(Boolean)
}

// Raw backend payloads (snake_case). Only the fields the chat summary needs are
// modeled; extra backend fields are tolerated.
interface PipelineDraftDTO {
  id: string
  title: { value?: string } | null
  department_alias: { value?: string } | null
  jurisdiction_id: { value?: string } | null
  scenario_type: { value?: string } | null
  missing_information: string[] | null
}

interface PipelineSessionDTO {
  session_id: string
  status: string
  draft: PipelineDraftDTO
}

export interface PipelineRunResultDTO {
  pipeline_id: string
  created_at: string
  requirements: string[] | null
  draft_ids: string[] | null
  sessions: PipelineSessionDTO[] | null
  analysis: HybridConflictAnalysisResponseDTO
  notes: string[] | null
}

function traceValue(value: { value?: string } | null | undefined, fallback: string): string {
  const raw = value?.value
  return raw && raw !== 'unknown' ? raw : fallback
}

export function adaptPipelineResult(dto: PipelineRunResultDTO): PipelineRunResult {
  validateAnalysisContract(dto.analysis)
  return {
    pipelineId: dto.pipeline_id,
    createdAt: dto.created_at,
    requirements: dto.requirements ?? [],
    draftIds: dto.draft_ids ?? [],
    sessions: (dto.sessions ?? []).map((session) => ({
      sessionId: session.session_id,
      status: session.status,
      draft: {
        id: session.draft.id,
        title: traceValue(session.draft.title, '未命名需求'),
        departmentAlias: traceValue(session.draft.department_alias, '部门未提取'),
        jurisdictionId: traceValue(session.draft.jurisdiction_id, '区域未提取'),
        scenarioType: traceValue(session.draft.scenario_type, '场景未提取'),
        missingInformation: session.draft.missing_information ?? [],
      },
    })),
    analysis: adaptAnalysisResponse(dto.analysis),
    notes: dto.notes ?? [],
  }
}

export async function runPipeline(
  request: PipelineRunRequest,
  options?: { signal?: AbortSignal; timeoutMs?: number },
): Promise<PipelineRunResult> {
  const dto = await requestJson<PipelineRunResultDTO>(
    '/api/pipeline/run',
    {
      method: 'POST',
      body: JSON.stringify({
        requirements: request.requirements,
        enable_semantic_analysis: request.enableSemanticAnalysis,
        enable_policy_evidence: request.enablePolicyEvidence,
        require_human_confirmation: request.requireHumanConfirmation,
      }),
    },
    { signal: options?.signal, timeoutMs: options?.timeoutMs },
  )
  return adaptPipelineResult(dto)
}

// ---------------------------------------------------------------------------
// Delivery export helpers
// ---------------------------------------------------------------------------

export type ExportFormat = 'word' | 'excel'

export async function downloadExport(
  conversationId: string,
  format: ExportFormat,
  options?: { signal?: AbortSignal; timeoutMs?: number },
): Promise<void> {
  const path = `/api/conversations/${encodeURIComponent(conversationId)}/export/${format}`
  const url = import.meta.env.VITE_API_BASE_URL
    ? `${import.meta.env.VITE_API_BASE_URL}${path}`
    : path

  const timeoutMs = options?.timeoutMs ?? 60_000
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)
  const incomingSignal = options?.signal
  const signal = incomingSignal
    ? (() => {
        const combined = new AbortController()
        incomingSignal?.addEventListener('abort', () => combined.abort(incomingSignal?.reason), { once: true })
        controller.signal.addEventListener('abort', () => combined.abort(controller.signal.reason), { once: true })
        return combined.signal
      })()
    : controller.signal

  try {
    const response = await fetch(url, { signal, headers: { Accept: '*/*' } })
    if (!response.ok) {
      let message = `导出失败 (HTTP ${response.status})`
      try {
        const payload = await response.json() as { detail?: string }
        if (payload.detail) message = payload.detail
      } catch { /* fall through */ }
      throw new Error(message)
    }
    const blob = await response.blob()
    const disposition = response.headers.get('Content-Disposition') ?? ''
    const filenameMatch = /filename\*?=(?:UTF-8''|")?([^";]+)/.exec(disposition)
    const filename = filenameMatch?.[1] ?? `export.${format === 'word' ? 'docx' : 'xlsx'}`

    const downloadUrl = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = downloadUrl
    anchor.download = filename
    document.body.appendChild(anchor)
    anchor.click()
    document.body.removeChild(anchor)
    URL.revokeObjectURL(downloadUrl)
  } finally {
    clearTimeout(timeoutId)
  }
}
