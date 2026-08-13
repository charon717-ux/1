import type { ReactNode } from 'react'

import type {
  ApplicabilityStatus,
  EvidenceReferenceViewModel,
  EvidenceSupportStatus,
} from '../../types/policyEvidence'
import type {
  CoordinationSuggestionViewModel,
  DependencyViewModel,
  IssueViewModel,
  RelationSeverity,
  RelationViewModel,
} from '../../types/analysis'
import { presentRequirementText } from './requirementPresentation'
import {
  JUDGMENT_SOURCE_LABELS,
  relationTypeLabel,
  SUGGESTION_TYPE_LABELS,
} from '../../types/analysis'
import { SeverityBadge, StatusPill } from './shared'
import { toneClass } from './tone'

const APPLICABILITY_LABELS: Record<ApplicabilityStatus, string> = {
  applicable: '适用',
  not_applicable: '不适用',
  uncertain: '不确定',
  superseded: '已被替代',
  expired: '已过期',
  repealed: '已废止',
  future_effective: '尚未生效',
  jurisdiction_mismatch: '管辖不匹配',
  missing_metadata: '元数据缺失',
}

const SUPPORT_LABELS: Record<EvidenceSupportStatus, string> = {
  supported: '支持',
  partially_supported: '部分支持',
  unsupported: '不支持',
  contradictory: '相矛盾',
  unverifiable: '无法核实',
  inapplicable: '不适用',
}

const APPLICABILITY_TONE: Record<ApplicabilityStatus, 'success' | 'warning' | 'danger' | 'neutral'> = {
  applicable: 'success',
  not_applicable: 'neutral',
  uncertain: 'warning',
  superseded: 'warning',
  expired: 'warning',
  repealed: 'danger',
  future_effective: 'warning',
  jurisdiction_mismatch: 'warning',
  missing_metadata: 'warning',
}

const SUPPORT_TONE: Record<EvidenceSupportStatus, 'success' | 'warning' | 'danger' | 'neutral'> = {
  supported: 'success',
  partially_supported: 'warning',
  unsupported: 'danger',
  contradictory: 'danger',
  unverifiable: 'warning',
  inapplicable: 'neutral',
}

function FieldList({ label, items }: { label: string; items: string[] | null }) {
  if (!items || items.length === 0) return null
  return (
    <div className="ws-card-fields">
      <span className="ws-card-fields__label">{label}</span>
      <div className="tag-list">
        {items.map((item) => (
          <span key={item}>{item}</span>
        ))}
      </div>
    </div>
  )
}

export function RelationCard({ relation }: { relation: RelationViewModel }) {
  return (
    <article className="ws-card">
      <header className="ws-card__header">
        <strong>{relationTypeLabel(relation.relationType)}</strong>
        <SeverityBadge severity={relation.severity} />
      </header>
      <p className="ws-card__body">{presentRequirementText(relation.explanation, {})}</p>
      <div className="ws-card__meta">
        <span>判定来源：{JUDGMENT_SOURCE_LABELS[relation.judgmentSource]}</span>
        {relation.confidence !== null && <span>置信度：{Math.round(relation.confidence * 100)}%</span>}
        {relation.ruleId && <span>规则：{relation.ruleId}</span>}
      </div>
      <FieldList label="冲突字段" items={relation.conflictingFields} />
      <FieldList label="证据值" items={relation.evidenceValues} />
      {relation.requiresHumanReview && <span className="manual-tag">需人工复核</span>}
    </article>
  )
}

export function IssueCard({ issue }: { issue: IssueViewModel }) {
  return (
    <article className="ws-card">
      <header className="ws-card__header">
        <strong>{relationTypeLabel(issue.relationType)}</strong>
        <SeverityBadge severity={issue.severity} />
      </header>
      <p className="ws-card__body">{issue.explanation}</p>
      <div className="ws-card__meta">
        <span>涉及需求：相关任务</span>
        <span>判定来源：{JUDGMENT_SOURCE_LABELS[issue.judgmentSource]}</span>
      </div>
      <FieldList label="影响字段" items={issue.affectedFields} />
      {issue.requiresHumanReview && <span className="manual-tag">需人工复核</span>}
    </article>
  )
}

export function DependencyView({ dependency }: { dependency: DependencyViewModel }) {
  const hasCycles = Boolean(dependency.cycles && dependency.cycles.length > 0)
  const taskNames = new Map(
    dependency.nodeIds.map((id, index) => [id, `任务${index + 1}`]),
  )
  const taskName = (id: string) => taskNames.get(id) ?? '相关任务'
  return (
    <div className="ws-dependency">
      {hasCycles && (
        <div className="ws-error-state ws-dependency__cycle" role="alert">
          <strong>检测到循环依赖</strong>
          <p>以下需求组存在循环先决条件，无法线性排序：{dependency.cycles!.map((cycle) => cycle.map(taskName).join(' → ')).join('；')}</p>
        </div>
      )}
      {!hasCycles && dependency.topologicalOrder && (
        <ol className="ws-dependency__order">
          {dependency.topologicalOrder.map((id, index) => (
            <li key={id}>
              <span>{String(index + 1).padStart(2, '0')}</span>
              <span>{taskName(id)}</span>
            </li>
          ))}
        </ol>
      )}
      {!hasCycles && !dependency.topologicalOrder && dependency.unorderedReason && (
        <p className="ws-dependency__reason">{dependency.unorderedReason}</p>
      )}
      {dependency.edges.length > 0 && (
        <ul className="ws-dependency__edges">
          {dependency.edges.map((edge, index) => (
            <li key={`${edge.prerequisiteId}-${edge.dependentId}-${index}`}>
              <span>{taskName(edge.prerequisiteId)}</span>
              <span aria-hidden="true"> → </span>
              <span>{taskName(edge.dependentId)}</span>
              {edge.reason && <small>{edge.reason}</small>}
            </li>
          ))}
        </ul>
      )}
      {dependency.edges.length === 0 && !hasCycles && !dependency.topologicalOrder && (
        <p className="muted">未发现依赖关系。</p>
      )}
    </div>
  )
}

export function CoordinationSuggestionCard({
  suggestion,
}: {
  suggestion: CoordinationSuggestionViewModel
}) {
  return (
    <article className="ws-card">
      <header className="ws-card__header">
        <strong>{SUGGESTION_TYPE_LABELS[suggestion.suggestionType]}</strong>
        {suggestion.requiresHumanConfirmation && <StatusPill label="需人工确认" tone="warning" />}
      </header>
      <p className="ws-card__body">{suggestion.suggestedAction}</p>
      {suggestion.responsibleParties && suggestion.responsibleParties.length > 0 && (
        <FieldList label="责任方" items={suggestion.responsibleParties} />
      )}
      <div className="ws-card__meta">
        <span>生成来源：{suggestion.generationSource ?? 'unknown'}</span>
      </div>
    </article>
  )
}

function locatorText(evidence: EvidenceReferenceViewModel): string | null {
  const loc = evidence.locator
  if (!loc) return null
  const parts: string[] = []
  if (loc.sectionTitle) parts.push(loc.sectionTitle)
  if (loc.paragraphStart) parts.push(`第 ${loc.paragraphStart}${loc.paragraphEnd ? `–${loc.paragraphEnd}` : ''} 段`)
  if (loc.pageStart) parts.push(`第 ${loc.pageStart}${loc.pageEnd ? `–${loc.pageEnd}` : ''} 页`)
  if (loc.chunkId) parts.push(`片段 ${loc.chunkId}`)
  return parts.length ? parts.join(' · ') : null
}

export function EvidenceCard({ evidence }: { evidence: EvidenceReferenceViewModel }) {
  const support = evidence.evidenceSupportStatus
  const applicability = evidence.applicability?.status ?? null
  return (
    <article className="ws-card ws-evidence-card">
      <header className="ws-card__header">
        <strong>{evidence.title}</strong>
        {applicability && (
          <span className={`status ${toneClass(APPLICABILITY_TONE[applicability])}`}>
            {APPLICABILITY_LABELS[applicability]}
          </span>
        )}
      </header>
      <div className="ws-evidence-card__doc">
        {evidence.documentNumber && <span>{evidence.documentNumber}</span>}
        {evidence.issuingAuthorities.length > 0 && (
          <span>{evidence.issuingAuthorities.join('、')}</span>
        )}
      </div>
      {evidence.excerpt && <blockquote className="ws-evidence-card__excerpt">{evidence.excerpt}</blockquote>}
      <div className="ws-card__meta">
        {support && (
          <span>
            支持状态：
            <span className={`status ${toneClass(SUPPORT_TONE[support])}`}>{SUPPORT_LABELS[support]}</span>
          </span>
        )}
        {locatorText(evidence) && <span>定位：{locatorText(evidence)}</span>}
      </div>
      {evidence.requiresHumanReview && <span className="manual-tag">需人工复核</span>}
    </article>
  )
}

export interface RequirementSummary {
  requirementId: string
  displayName: string
  relationCount: number
  issueCount: number
  maxSeverity: RelationSeverity | null
  requiresHumanReview: boolean
}

export function RequirementCard({ summary }: { summary: RequirementSummary }) {
  return (
    <article className="ws-card ws-requirement-card">
      <header className="ws-card__header">
        <strong>{summary.displayName}</strong>
        {summary.maxSeverity && <SeverityBadge severity={summary.maxSeverity} />}
      </header>
      <div className="ws-card__meta">
        <span>冲突关系：{summary.relationCount}</span>
        <span>待澄清问题：{summary.issueCount}</span>
      </div>
      {summary.requiresHumanReview && <span className="manual-tag">需人工复核</span>}
    </article>
  )
}

export function CardList({ children }: { children: ReactNode }) {
  return <div className="card-list">{children}</div>
}
