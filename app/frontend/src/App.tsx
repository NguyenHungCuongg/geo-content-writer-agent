import { AppShell } from './components/AppShell'
import { ActivityPage } from './pages/ActivityPage'
import { BrandPage } from './pages/BrandPage'
import { EditorialPage } from './pages/EditorialPage'
import { OverviewPage } from './pages/OverviewPage'
import { QualityPage } from './pages/QualityPage'
import { ResearchPage } from './pages/ResearchPage'
import { SettingsPage } from './pages/SettingsPage'
import { StudioPage } from './pages/StudioPage'
import { useWorkspace } from './state/workspaceContext'
import { WorkspaceProvider } from './state/WorkspaceProvider'

function ActivePage() {
  const { page } = useWorkspace()
  switch (page) {
    case 'brand':
      return <BrandPage />
    case 'research':
      return <ResearchPage />
    case 'studio':
      return <StudioPage />
    case 'editorial':
      return <EditorialPage />
    case 'activity':
      return <ActivityPage />
    case 'quality':
      return <QualityPage />
    case 'settings':
      return <SettingsPage />
    case 'overview':
    default:
      return <OverviewPage />
  }
}

export default function App() {
  return (
    <WorkspaceProvider>
      <AppShell>
        <ActivePage />
      </AppShell>
    </WorkspaceProvider>
  )
}
