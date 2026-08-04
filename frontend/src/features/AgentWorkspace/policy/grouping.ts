import type { EvidenceReferenceViewModel, PolicyEvidenceGroupViewModel } from '../../../types/policyEvidence'

function policyKey(evidence: EvidenceReferenceViewModel): string {
  if (evidence.policyId) return evidence.policyId
  if (evidence.documentId) return `doc:${evidence.documentId}`
  return `title:${evidence.title}`
}

// Group flat evidence references into the layered display shape:
//   logical policy identity -> version -> evidence references.
// Ordering is display-only (never mutates the underlying verdicts).
export function groupEvidenceByPolicy(
  evidence: EvidenceReferenceViewModel[],
): PolicyEvidenceGroupViewModel[] {
  const byPolicy = new Map<string, PolicyEvidenceGroupViewModel>()

  for (const item of evidence) {
    const key = policyKey(item)
    let group = byPolicy.get(key)
    if (!group) {
      group = {
        policyId: item.policyId ?? key,
        documentId: item.documentId,
        title: item.title,
        documentNumber: item.documentNumber,
        issuingAuthorities: item.issuingAuthorities,
        versions: [],
      }
      byPolicy.set(key, group)
    }
    const versionKey = item.versionId ?? 'unversioned'
    let versionBucket = group.versions.find((v) => (v.versionId ?? 'unversioned') === versionKey)
    if (!versionBucket) {
      versionBucket = { versionId: item.versionId, versionLabel: null, evidence: [] }
      group.versions.push(versionBucket)
    }
    versionBucket.evidence.push(item)
  }

  const groups = [...byPolicy.values()]
  groups.sort((a, b) => a.title.localeCompare(b.title))
  for (const group of groups) {
    group.versions.sort((a, b) => {
      const av = a.evidence[0]?.effectiveFrom ?? ''
      const bv = b.evidence[0]?.effectiveFrom ?? ''
      return av.localeCompare(bv)
    })
  }
  return groups
}
