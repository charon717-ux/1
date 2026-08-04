// Display labels, tone maps, and copy-citation helpers for the F2.4 policy
// evidence detail / version / applicability UI.
//
// Honesty constraints baked into these helpers:
//   * confidence is always labelled "规则判断置信度" — never "法律有效概率".
//   * `unavailable` locator NEVER invents a page/section number.
//   * The copy-citation string is limited to title / document-number /
//     version-label / locator / (shortest) excerpt — never synthetic page refs.

import type { Tone } from '../tone'
import type {
  ApplicabilityStatus,
  EvidenceLocatorViewModel,
  EvidenceReferenceViewModel,
  EvidenceReviewSeverity,
  EvidenceSupportStatus,
  PolicyStatus,
  PolicyVersionRelationType,
} from '../../../types/policyEvidence'
import type { JurisdictionScopeViewModel } from '../../../types/policyEvidence'

export const POLICY_STATUS_LABELS: Record<PolicyStatus, string> = {
  unknown: '未知',
  draft: '草案',
  published: '已发布',
  effective: '现行有效',
  amended: '已修订',
  superseded: '已被替代',
  repealed: '已废止',
  expired: '已过期',
}

export const POLICY_STATUS_TONE: Record<PolicyStatus, Tone> = {
  unknown: 'neutral',
  draft: 'neutral',
  published: 'info',
  effective: 'success',
  amended: 'warning',
  superseded: 'warning',
  repealed: 'danger',
  expired: 'warning',
}

// NOTE: `published` ≠ `effective`. A published instrument is not necessarily in
// force; only `effective` (现行有效) means it is currently applicable by status.
export const POLICY_STATUS_NOTE: Partial<Record<PolicyStatus, string>> = {
  published: '已公开发布，但尚未进入施行状态，不能直接作为现行依据。',
  effective: '当前处于施行状态。',
  superseded: '已被更新的版本替代，通常不作为现行依据。',
  repealed: '已被明文废止，不再具有效力。',
  expired: '施行期限已届满。',
  amended: '已被修订，以修订后的版本为准。',
}

export const RELATION_TYPE_LABELS: Record<PolicyVersionRelationType, string> = {
  supersedes: '替代',
  superseded_by: '被替代',
  amends: '修订',
  amended_by: '被修订',
  repeals: '废止',
  repealed_by: '被废止',
  implements: '实施',
  references: '引用',
  unknown: '待确认关系',
}

export const APPLICABILITY_LABELS: Record<ApplicabilityStatus, string> = {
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

export const APPLICABILITY_TONE: Record<ApplicabilityStatus, Tone> = {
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

export const SUPPORT_LABELS: Record<EvidenceSupportStatus, string> = {
  supported: '支持',
  partially_supported: '部分支持',
  unsupported: '不支持',
  contradictory: '相矛盾',
  unverifiable: '无法核实',
  inapplicable: '不适用',
}

export const SUPPORT_TONE: Record<EvidenceSupportStatus, Tone> = {
  supported: 'success',
  partially_supported: 'warning',
  unsupported: 'danger',
  contradictory: 'danger',
  unverifiable: 'warning',
  inapplicable: 'neutral',
}

export const SUPPORT_DESCRIPTIONS: Record<EvidenceSupportStatus, string> = {
  supported: '该证据支持对应判断。',
  partially_supported: '该证据部分支持对应判断，仍有不确定之处。',
  unsupported: '该证据不支持对应判断。',
  contradictory: '存在与该判断相矛盾的证据，系统未自动判定哪条正确。',
  unverifiable: '该证据目前无法核实。',
  inapplicable: '该证据不适用于此判断。',
}

export const SEVERITY_LABELS: Record<EvidenceReviewSeverity, string> = {
  info: '提示',
  warning: '注意',
  error: '错误',
}

export const SEVERITY_TONE: Record<EvidenceReviewSeverity, Tone> = {
  info: 'neutral',
  warning: 'warning',
  error: 'danger',
}

// ---- date / locator helpers ----

/** Format an ISO `YYYY-MM-DD` (or full timestamp) as `YYYY年M月D日`. */
export function formatDate(value: string | null): string | null {
  if (!value) return null
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  if (!m) return value
  const [, y, mo, d] = m
  return `${y}年${Number(mo)}月${Number(d)}日`
}

/**
 * Human-readable locator description. NEVER fabricates a page/section for
 * `unavailable` — it honestly reports the absence of a precise locator.
 */
export function locatorDescription(locator: EvidenceLocatorViewModel | null): string | null {
  if (!locator) return null
  switch (locator.locatorType) {
    case 'page': {
      if (locator.pageStart == null) return '无法定位具体页码'
      const end = locator.pageEnd != null && locator.pageEnd !== locator.pageStart ? `–${locator.pageEnd}` : ''
      return `第 ${locator.pageStart}${end} 页`
    }
    case 'section':
      return locator.sectionTitle ? `章节：${locator.sectionTitle}` : '章节（未提供标题）'
    case 'paragraph': {
      if (locator.paragraphStart == null) return '无法定位具体段落'
      const end = locator.paragraphEnd != null && locator.paragraphEnd !== locator.paragraphStart ? `–${locator.paragraphEnd}` : ''
      return `第 ${locator.paragraphStart}${end} 段`
    }
    case 'character_range': {
      if (locator.characterStart == null) return '无法定位字符区间'
      const end = locator.characterEnd != null ? `–${locator.characterEnd}` : ''
      return `字符 ${locator.characterStart}${end}`
    }
    case 'file':
      return '整篇文件'
    case 'unavailable':
    default:
      return '无法定位具体页码或章节（来源未提供精确定位）'
  }
}

/** Compact one-line scope label for a structured jurisdiction scope. */
export function jurisdictionLabel(vm: JurisdictionScopeViewModel | null): string | null {
  if (!vm) return null
  const parts: string[] = []
  if (vm.countryCode) parts.push(vm.countryCode)
  if (vm.provinceCodes.length) parts.push(vm.provinceCodes.join('/'))
  if (vm.cityCodes.length) parts.push(vm.cityCodes.join('/'))
  if (vm.districtCodes.length) parts.push(vm.districtCodes.join('/'))
  if (vm.namedRegions.length) parts.push(vm.namedRegions.join('/'))
  if (vm.organizationScope) parts.push(vm.organizationScope)
  if (parts.length === 0 && vm.scopeDescription) return vm.scopeDescription
  return parts.length ? parts.join(' ') : null
}

/**
 * Build a copy-safe citation string. Limited to title / document-number /
 * version-label / locator / (shortest) excerpt — deliberately omits any
 * fabricated page reference.
 */
export function buildCitation(
  evidence: EvidenceReferenceViewModel,
  opts: { versionLabel?: string | null } = {},
): string {
  const parts: string[] = []
  parts.push(`《${evidence.title}》`)
  if (evidence.documentNumber) parts.push(`（${evidence.documentNumber}）`)
  if (opts.versionLabel) parts.push(opts.versionLabel)
  const loc = locatorDescription(evidence.locator)
  if (loc) parts.push(loc)
  let citation = parts.join(' ')
  if (evidence.excerpt) {
    const shortest = evidence.excerpt.length > 120 ? `${evidence.excerpt.slice(0, 120)}…` : evidence.excerpt
    citation += `：“${shortest}”`
  }
  return citation
}
