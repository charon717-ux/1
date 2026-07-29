import type { WorkspaceError } from '../hooks/useDemoWorkspace'

export function ErrorBanner({ error, onClose }: { error: WorkspaceError; onClose: () => void }) {
  return (
    <div className="error-banner" role="alert">
      <div>
        <strong>操作未完成</strong>
        <p>{error.message}</p>
        <code>{error.code}</code>
      </div>
      <button type="button" className="text-button" onClick={onClose}>
        关闭
      </button>
    </div>
  )
}
