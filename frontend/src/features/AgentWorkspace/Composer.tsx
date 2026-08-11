import { useState } from 'react'

export interface ComposerInput {
  message: string
}

export function Composer({
  onSubmit,
  disabled,
  onOpenFiles,
}: {
  onSubmit: (input: ComposerInput) => void
  disabled: boolean
  onOpenFiles?: () => void
}) {
  const [message, setMessage] = useState('')

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    const normalized = message.trim()
    if (disabled || !normalized) return
    onSubmit({ message: normalized })
    setMessage('')
  }

  return (
    <form className="workspace-composer" onSubmit={submit}>
      <label className="sr-only" htmlFor="agent-message">向智能体描述任务或继续追问</label>
      <textarea
        id="agent-message"
        value={message}
        maxLength={4000}
        rows={3}
        placeholder="继续提问、补充材料或下达指令，智能体将结合上下文持续分析……"
        onChange={(event) => setMessage(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault()
            event.currentTarget.form?.requestSubmit()
          }
        }}
        disabled={disabled}
      />
      <footer>
        <div className="workspace-composer__tools">
          <button type="button" onClick={onOpenFiles}><span aria-hidden="true">＋</span> 上传文件</button>
          <span>{message.length}/4000</span>
        </div>
        <button type="submit" className="workspace-composer__submit" aria-label="发送" disabled={disabled || !message.trim()}>
          {disabled ? <span className="agent-spinner" aria-hidden="true" /> : <span aria-hidden="true">↗</span>}
          {disabled ? '分析中' : '开始分析'}
        </button>
      </footer>
    </form>
  )
}
