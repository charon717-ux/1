import type { ReactNode } from 'react'

import { apiMode } from '../../api/client'
import type { ProviderStatusResponse } from '../../types/api'
import type { AnalysisViewModel, FinalStatus, RelationSeverity } from '../../types/analysis'
import { SEVERITY_LABELS } from '../../types/analysis'
import { toneClass, type Tone } from './tone'

// Recording Blocker Fix: the connection badge must reflect the runtime
// provider (real DeepSeek vs offline), never a hardcoded "Fake Provider" label.
export function providerLabel(status: ProviderStatusResponse | null): string {
  if (!status) return '真实后端'
  const model = status.llm?.model
  const provider = status.llm?.provider
  if (status.runtime_mode === 'real' && model) {
    return provider ? `${provider} · ${model}` : `真实模型 · ${model}`
  }
  if (status.runtime_mode === 'real') return '真实后端（模型已配置）'
  return '离线模式（未启用真实模型）'
}

export function StatusPill({ label, tone }: { label: string; tone: Tone }) {
  return <span className={`status ${toneClass(tone)}`}>{label}</span>
}

const SEVERITY_TONE: Record<RelationSeverity, Tone> = {
  low: 'neutral',
  medium: 'warning',
  high: 'warning',
  critical: 'danger',
}

export function SeverityBadge({ severity }: { severity: RelationSeverity }) {
  return <span className={`status ${toneClass(SEVERITY_TONE[severity])}`}>{SEVERITY_LABELS[severity]}</span>
}

export function MockBadge() {
  if (apiMode !== 'mock') return null
  return (
    <span className="ws-mock-badge" title="当前为前端模拟数据，未连接真实后端">
      模拟数据
    </span>
  )
}

// Mode-aware connection badge. In mock mode it mirrors MockBadge; in real mode
// it honestly reports the actual runtime provider (real DeepSeek or offline),
// never a hardcoded "Fake Provider" label.
export function ConnectionBadge({ providerStatus }: { providerStatus?: ProviderStatusResponse | null }) {
  if (apiMode === 'mock') {
    return (
      <span className="ws-mock-badge" title="当前为前端模拟数据，未连接真实后端">
        模拟数据
      </span>
    )
  }
  const real = providerStatus?.runtime_mode === 'real'
  return (
    <span
      className="ws-real-badge"
      title={real ? `已连接真实后端（${providerLabel(providerStatus)}）` : '已连接真实后端（离线模型）'}
    >
      {real ? providerLabel(providerStatus) : '真实后端'}
    </span>
  )
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="empty-state">
      <span aria-hidden="true">◎</span>
      <strong>{title}</strong>
      {hint ? <p>{hint}</p> : null}
    </div>
  )
}

export function ErrorState({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="ws-error-state" role="alert">
      <span aria-hidden="true">!</span>
      <strong>{title}</strong>
      {detail ? <p>{detail}</p> : null}
    </div>
  )
}

export function LoadingState({ label }: { label: string }) {
  return (
    <div className="ws-loading-state" role="status">
      <span className="assistant-thinking">
        <span />
        <span />
        <span />
      </span>
      {label}
    </div>
  )
}

// Honesty-first banner. `NEEDS_MORE_INFORMATION` is shown as an explicit
// "not a clean bill" notice — never as "未发现冲突".
export function ReviewStatusBanner({
  analysis,
  providerStatus,
}: {
  analysis: AnalysisViewModel
  providerStatus?: ProviderStatusResponse | null
}) {
  const { finalStatus, errorCode } = analysis
  const config = reviewBannerConfig(finalStatus, errorCode, providerStatus ?? null)
  return (
    <div className={`ws-review-banner ws-review-banner--${config.tone}`} role="status">
      <strong>{config.title}</strong>
      <p>{config.body}</p>
    </div>
  )
}

function reviewBannerConfig(
  status: FinalStatus,
  errorCode: string | null,
  providerStatus: ProviderStatusResponse | null,
): {
  tone: Tone
  title: string
  body: string
} {
  switch (status) {
    case 'completed':
      if (apiMode === 'mock') {
        return {
          tone: 'info',
          title: '分析完成（演示数据）',
          body: '本结果为离线合成数据，工程流程已跑通，不代表真实空域判断、飞行审批或安全结论。',
        }
      }
      // Recording Blocker Fix: reflect the actual runtime provider from real
      // metadata — never a hardcoded "Fake Provider" claim.
      if (providerStatus?.runtime_mode === 'real' && providerStatus.llm?.model) {
        return {
          tone: 'info',
          title: '分析完成',
          body: `结果来自真实后端（${providerLabel(providerStatus)}，已启用真实模型推理）。关键结论仍需人工复核，不代表真实空域判断或飞行审批。`,
        }
      }
      return {
        tone: 'info',
        title: '分析完成',
        body: '结果来自真实后端分析引擎。关键结论仍需人工复核，不代表真实空域判断或飞行审批。',
      }
    case 'waiting_for_human':
      return {
        tone: 'warning',
        title: '待人工确认',
        body: '部分结论需要人工复核确认。本结果未经真实政策专项评测，仅供辅助分析，不构成最终结论。',
      }
    case 'needs_more_information':
      return {
        tone: 'warning',
        title: '信息不足，未得出确定性结论',
        body: '证据不足以判定相关冲突，系统已按诚实边界回避，并未得出“未发现冲突”的结论。请补充作业坐标、起降点等信息后重新分析。',
      }
    case 'manual_intervention_required':
      return {
        tone: 'danger',
        title: '需人工介入',
        body: '分析触发需要人工介入的条件，请交由专业人员处理后再继续。',
      }
    case 'failed':
      return {
        tone: 'danger',
        title: '分析执行失败',
        body: errorCode
          ? `后端返回错误码：${errorCode}。请检查服务状态或输入后重试。`
          : '分析未能完成，请稍后重试或检查服务状态。',
      }
  }
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return <h3 className="ws-section-title">{children}</h3>
}
