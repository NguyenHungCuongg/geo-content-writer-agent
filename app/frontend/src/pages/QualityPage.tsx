import { UcBadge } from '../components/UcBadge'
import { EvalDashboard } from '../EvalDashboard'
import { getNavItem } from '../lib/navigation'

export function QualityPage() {
  const nav = getNavItem('quality')

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            <UcBadge code="Eval & Security" k="K7 · K8" />
          </div>
          <p className="lead">{nav.lead}</p>
        </div>
      </div>

      <EvalDashboard />
    </div>
  )
}
