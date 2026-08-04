import type { EvidenceLocatorViewModel } from '../../../types/policyEvidence'
import { locatorDescription } from './labels'

// Renders the precise locator of an evidence reference. The `unavailable` case
// is shown honestly (never a fabricated page). `confidence` is surfaced when the
// backend supplied it.
export function EvidenceLocatorSection({ locator }: { locator: EvidenceLocatorViewModel | null }) {
  const text = locatorDescription(locator)
  if (!text) return null
  return (
    <div className="pe-locator">
      <span className="pe-locator__type">{locator?.locatorType ?? 'unavailable'}</span>
      <span className="pe-locator__value">{text}</span>
      {locator?.locatorConfidence != null && (
        <span className="pe-locator__confidence">定位置信度 {Math.round(locator.locatorConfidence * 100)}%</span>
      )}
      {locator?.locatorType === 'unavailable' && (
        <span className="pe-locator__note">未提供精确定位，引用时请注明“出处未标注具体页码/章节”。</span>
      )}
    </div>
  )
}
