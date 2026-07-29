const LABELS: Record<string, string> = {
  waiting_for_user: '等待补充',
  ready_for_review: '待人工确认',
  question_limit_reached: '追问已停止',
  completed: '已完成',
  waiting_for_human: '待人工复核',
  manual_intervention_required: '需人工处理',
  failed: '失败',
  parsed: '解析完成',
  quarantined: '已隔离',
  approved: '审核通过',
  revise: '需要修订',
}

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === 'completed' || status === 'parsed' || status === 'approved'
      ? 'success'
      : status === 'failed' || status === 'quarantined'
        ? 'danger'
        : 'warning'
  return <span className={`status status--${tone}`}>{LABELS[status] ?? status}</span>
}
