export type ChatMessageKind =
  | 'user'
  | 'assistant'
  | 'system_status'
  | 'tool_activity'
  | 'warning'
  | 'error'

export interface ChatMessage {
  id: string
  kind: ChatMessageKind
  content: string
  timestamp: string
  meta?: string
}

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

function SystemLine({ message }: { message: ChatMessage }) {
  const tone =
    message.kind === 'error'
      ? 'danger'
      : message.kind === 'warning'
        ? 'warning'
        : 'neutral'
  const icon = message.kind === 'error' ? '!' : message.kind === 'warning' ? '⚠' : message.kind === 'tool_activity' ? '⚙' : '•'
  return (
    <div
      className={`ws-system-message ws-system-message--${tone}`}
      role={message.kind === 'error' ? 'alert' : undefined}
    >
      <span className="ws-system-message__icon" aria-hidden="true">{icon}</span>
      <div>
        {message.meta && <strong>{message.meta}</strong>}
        <span>{message.content}</span>
      </div>
    </div>
  )
}

export function ConversationThread({ messages }: { messages: ChatMessage[] }) {
  return (
    <div className="ws-conversation" aria-label="Agent 对话" aria-live="polite">
      <div className="chat-feed ws-conversation__feed">
        {messages.map((message) => {
          if (message.kind === 'user' || message.kind === 'assistant') {
            const isUser = message.kind === 'user'
            return (
              <article
                key={message.id}
                className={`chat-message chat-message--${message.kind}`}
              >
                <span className="chat-message__avatar" aria-hidden="true">
                  {isUser ? '你' : 'AI'}
                </span>
                <div>
                  <div className="chat-message__meta">
                    <strong>{isUser ? '需求方' : '分析助手'}</strong>
                    <time dateTime={message.timestamp}>{formatTime(message.timestamp)}</time>
                  </div>
                  <p>{message.content}</p>
                </div>
              </article>
            )
          }
          return <SystemLine key={message.id} message={message} />
        })}
      </div>
    </div>
  )
}
