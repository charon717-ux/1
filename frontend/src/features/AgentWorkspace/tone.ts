export type Tone = 'neutral' | 'success' | 'warning' | 'danger' | 'info'

export function toneClass(tone: Tone): string {
  switch (tone) {
    case 'success':
      return 'status--success'
    case 'warning':
      return 'status--warning'
    case 'danger':
      return 'status--danger'
    default:
      return 'status--neutral'
  }
}
