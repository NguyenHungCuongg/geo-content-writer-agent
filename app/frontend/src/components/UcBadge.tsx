import { useWorkspace } from '../state/workspaceContext'

export function UcBadge({ code, k }: { code: string; k?: string }) {
  const { showUcBadges } = useWorkspace()
  if (!showUcBadges) return null
  return (
    <span className="uc-chip" title="Chế độ ánh xạ tiêu chí học phần SE373">
      {code}
      {k ? ` · ${k}` : ''}
    </span>
  )
}
