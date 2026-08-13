import type { PipelineRunResult } from '../../api/pipeline'

export type RequirementLabelMap = Record<string, string>

const UUID_PATTERN = /\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b/gi

export function buildRequirementLabels(pipeline: Pick<PipelineRunResult, 'draftIds' | 'requirements' | 'sessions'>): RequirementLabelMap {
  return Object.fromEntries(pipeline.draftIds.map((requirementId, index) => {
    const session = pipeline.sessions.find((candidate) => candidate.draft.id === requirementId) ?? pipeline.sessions[index]
    const title = session?.draft.title.trim()
    const department = session?.draft.departmentAlias?.trim() ?? ''
    return [
      requirementId,
      title && title !== '未命名需求'
        ? businessDisplayName(department, title)
        : `任务${toChineseOrdinal(index)}`,
    ]
  }))
}

function businessDisplayName(department: string, title: string): string {
  const taskName = title.endsWith('任务') ? title : `${title}任务`
  if (!department || taskName.startsWith(department)) return taskName
  const departmentStem = department.replace(/部门$/, '')
  if (departmentStem && taskName.startsWith(departmentStem)) {
    return `${department}${taskName.slice(departmentStem.length)}`
  }
  return `${department}${taskName}`
}

export function presentRequirementName(requirementId: string, labels: RequirementLabelMap): string {
  return labels[requirementId] ?? '相关任务'
}

export function presentRequirementText(value: string, labels: RequirementLabelMap): string {
  let text = value
  for (const [requirementId, title] of Object.entries(labels).sort(([left], [right]) => right.length - left.length)) {
    text = text.replace(new RegExp(`需求\\s+${escapeRegExp(requirementId)}\\s*`, 'g'), title)
    text = text.replaceAll(requirementId, title)
    text = text.replaceAll(`需求 ${title}`, title)
  }
  return text
    .replace(/\bunverifiable\b/gi, '未直接验证支持关系')
    .replace(UUID_PATTERN, '相关任务')
    .replaceAll('需求 相关任务', '相关任务')
    .replace(/[（(]\s*operate\s*[）)]/gi, '')
    .replace(/[ \t]{2,}|(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])/g, '')
}

export function referencedPolicyDocumentIds(pipeline: PipelineRunResult | null): string[] {
  if (!pipeline) return []
  return [...new Set(
    pipeline.analysis.semanticDecisions.flatMap((decision) => decision.policyEvidenceRefs.map((reference) => reference.documentId)),
  )]
}

export function pipelineJurisdiction(pipeline: PipelineRunResult | null): string | null {
  if (!pipeline) return null
  return pipeline.sessions.find((session) => Boolean(session.draft.jurisdictionId))?.draft.jurisdictionId ?? null
}

function toChineseOrdinal(index: number): string {
  return ['一', '二', '三', '四', '五'][index] ?? String(index + 1)
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}
