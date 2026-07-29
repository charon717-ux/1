export function BoundaryNotice({ compact = false }: { compact?: boolean }) {
  return (
    <aside className={compact ? 'boundary boundary--compact' : 'boundary'} aria-label="项目边界">
      <strong>公开与合成数据演示</strong>
      <p>
        本系统输出仅供辅助分析，不构成真实空域判断、飞行审批、安全保证、采购建议或政府正式决策。
        禁止上传国家秘密、工作秘密、敏感个人信息、未公开空域信息和未经授权的内部文件。
      </p>
    </aside>
  )
}
