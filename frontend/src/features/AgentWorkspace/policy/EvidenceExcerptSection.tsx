import { useState } from 'react'
import { copyText } from './clipboard'

// The citable excerpt. The whole excerpt is selectable (accessibility: users
// can copy by selecting), and an explicit copy button is provided.
export function EvidenceExcerptSection({ excerpt }: { excerpt: string | null }) {
  const [copied, setCopied] = useState(false)
  if (!excerpt) return null
  const onCopy = async () => {
    const ok = await copyText(excerpt)
    if (ok) {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    }
  }
  return (
    <div className="pe-excerpt">
      <blockquote className="pe-excerpt__text">{excerpt}</blockquote>
      <button type="button" className="pe-copy-button" onClick={onCopy}>
        {copied ? '已复制' : '复制引用'}
      </button>
    </div>
  )
}
