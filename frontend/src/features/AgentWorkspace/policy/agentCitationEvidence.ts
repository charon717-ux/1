import type { AgentCitation } from '../../../api/agentChat'

function canonicalUrl(value: string | null): string | null {
  if (!value) return null
  try {
    const url = new URL(value)
    url.hash = ''
    url.search = ''
    return url.toString().replace(/\/$/, '')
  } catch {
    return value.trim().replace(/[?#].*$/, '').replace(/\/$/, '') || null
  }
}

function identity(citation: AgentCitation): string {
  if (citation.documentId) return `document:${citation.documentId}`
  if (citation.policyId) return `policy:${citation.policyId}`
  const url = canonicalUrl(citation.sourceUrl)
  if (url) return `url:${url}`
  return `title:${citation.title.normalize('NFC').trim()}`
}

export function aggregateAgentPolicyCitations(citations: AgentCitation[]): AgentCitation[] {
  const result = new Map<string, AgentCitation>()
  for (const citation of citations) {
    if (citation.sourceKind !== 'policy_library') continue
    const key = identity(citation)
    if (!result.has(key)) result.set(key, citation)
  }
  return [...result.values()]
}
