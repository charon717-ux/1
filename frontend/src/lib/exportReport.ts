import type { AnalysisViewModel } from '../types/analysis'
import type { EvidenceLocatorViewModel, EvidenceReferenceViewModel } from '../types/policyEvidence'

// P1-2 report export. The frontend posts the analysis result it already holds;
// the backend resolves requirement texts and renders Word/Excel (see
// app/services/report_export.py). Shapes mirror the backend schema — snake_case
// request fields are intentional.

export interface ReportRelation {
  relation_type: string
  requirement_ids: string[]
  explanation: string
  severity: string | null
  confidence: number | null
  judgment_source: string | null
  evidence_values: string[]
  requires_human_review: boolean
}

export interface ReportIssue {
  relation_type: string
  requirement_id: string
  explanation: string
  severity: string | null
  requires_human_review: boolean
}

export interface ReportSuggestion {
  suggestion_type: string
  suggested_action: string
  responsible_parties: string[]
}

export interface ReportEvidence {
  evidence_id: string
  title: string
  document_number: string | null
  excerpt: string | null
  source_url: string | null
  effective_from: string | null
  policy_status: string | null
  applicability_status: string | null
  applicability_reasons: string[]
  locator: string | null
  requires_human_review: boolean
}

export interface ReportExportRequest {
  analysis_id: string
  analyzed_at: string
  final_status: string
  requirement_ids: string[]
  notes: string[] | null
  engine_versions: Record<string, string> | null
  relations: ReportRelation[]
  issues: ReportIssue[]
  coordination_suggestions: ReportSuggestion[]
  policy_evidence: ReportEvidence[]
  evidence_review: { applicable: number; uncertain: number; rejected: number } | null
}

export function locatorText(locator: EvidenceLocatorViewModel | null): string | null {
  if (!locator) return null
  if (locator.locatorType === 'page' && locator.pageStart != null) {
    return locator.pageEnd != null && locator.pageEnd !== locator.pageStart
      ? `第${locator.pageStart}-${locator.pageEnd}页`
      : `第${locator.pageStart}页`
  }
  if (locator.locatorType === 'section' && locator.sectionTitle) return locator.sectionTitle
  if (locator.paragraphStart != null) return `第${locator.paragraphStart}段`
  if (locator.chunkId) return locator.chunkId
  return null
}

function toReportEvidence(evidence: EvidenceReferenceViewModel): ReportEvidence {
  return {
    evidence_id: evidence.evidenceId,
    title: evidence.title,
    document_number: evidence.documentNumber,
    excerpt: evidence.excerpt,
    source_url: evidence.sourceUrl,
    effective_from: evidence.effectiveFrom,
    policy_status: evidence.policyStatus,
    applicability_status: evidence.applicability?.status ?? null,
    applicability_reasons: evidence.applicability?.reasons ?? [],
    locator: locatorText(evidence.locator),
    requires_human_review: evidence.requiresHumanReview,
  }
}

export function buildReportPayload(analysis: AnalysisViewModel): ReportExportRequest {
  const policyEvidence: ReportEvidence[] = []
  for (const decision of analysis.semanticDecisions) {
    for (const evidence of decision.policyEvidenceRefs) {
      policyEvidence.push(toReportEvidence(evidence))
    }
  }
  return {
    analysis_id: analysis.analysisId,
    analyzed_at: analysis.analyzedAt,
    final_status: analysis.finalStatus,
    requirement_ids: analysis.requirementIds,
    notes: analysis.notes,
    engine_versions: analysis.engineVersions,
    relations: analysis.relations.map((relation) => ({
      relation_type: relation.relationType,
      requirement_ids: [...relation.requirementIds],
      explanation: relation.explanation,
      severity: relation.severity,
      confidence: relation.confidence,
      judgment_source: relation.judgmentSource,
      evidence_values: relation.evidenceValues ?? [],
      requires_human_review: relation.requiresHumanReview,
    })),
    issues: analysis.issues.map((issue) => ({
      relation_type: issue.relationType,
      requirement_id: issue.requirementId,
      explanation: issue.explanation,
      severity: issue.severity,
      requires_human_review: issue.requiresHumanReview,
    })),
    coordination_suggestions: analysis.coordinationSuggestions.map((suggestion) => ({
      suggestion_type: suggestion.suggestionType,
      suggested_action: suggestion.suggestedAction,
      responsible_parties: suggestion.responsibleParties ?? [],
    })),
    policy_evidence: policyEvidence,
    evidence_review: analysis.evidenceReview
      ? {
          applicable: analysis.evidenceReview.applicableCount,
          uncertain: analysis.evidenceReview.uncertainCount,
          rejected: analysis.evidenceReview.rejectedCount,
        }
      : null,
  }
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export async function downloadReport(
  analysis: AnalysisViewModel,
  format: 'docx' | 'xlsx',
): Promise<void> {
  const payload = buildReportPayload(analysis)
  const response = await fetch(`/api/reports/export?format=${format}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    throw new Error(`报告导出失败（HTTP ${response.status}）`)
  }
  const blob = await response.blob()
  const filename = `低空需求分析报告-${analysis.analysisId.slice(0, 8)}.${format}`
  triggerBlobDownload(blob, filename)
}
