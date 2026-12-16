import { createContext, useContext } from 'react'
import type { PromptSet, RunSummary, TraceEvent, WorkspaceConfig } from '../api'
import type { PageId, WorkflowKey } from '../lib/navigation'

export type RunStatus = 'idle' | 'running' | 'awaiting_approval' | 'done' | 'failed'

export type WorkflowStreamState = {
  runId: string | null
  status: RunStatus
  events: TraceEvent[]
  notice: string | null
  stallNotice: string | null
}

export type ActivePromptSet = {
  set: PromptSet
  runId: string
  topic?: string
}

export type ResearchSeed = {
  id: number
  topic: string
  questions: string[]
}

export type NavigateOptions = {
  subTab?: string | null
  runId?: string | null
}

export type WorkspaceContextValue = {
  page: PageId
  subTab: string | null
  navigate: (page: PageId, opts?: NavigateOptions) => void

  showUcBadges: boolean
  setShowUcBadges: (value: boolean) => void

  config: WorkspaceConfig | null
  configError: string | null

  runs: RunSummary[]
  loadingRuns: boolean
  runsError: string | null
  pendingApprovalCount: number
  refreshRuns: () => Promise<void>

  streams: Record<WorkflowKey, WorkflowStreamState>
  attachWorkflowStream: (
    workflow: WorkflowKey,
    runId: string,
    opts?: { reset?: boolean },
  ) => void
  startWorkflowRun: (
    workflow: WorkflowKey,
    starter: () => Promise<string>,
  ) => Promise<string | null>
  clearWorkflowNotice: (workflow: WorkflowKey) => void
  openHistoricalRun: (item: RunSummary) => void

  activePromptSet: ActivePromptSet | null
  setActivePromptSet: (value: ActivePromptSet | null) => void
  researchSeed: ResearchSeed | null
  sendToResearch: (topic: string, questions: string[]) => void
  sendToStudio: (promptSet: PromptSet, runId: string, topic?: string) => void

  memoryVersion: number
  bumpMemoryVersion: () => void
}

export const INITIAL_STREAM: WorkflowStreamState = {
  runId: null,
  status: 'idle',
  events: [],
  notice: null,
  stallNotice: null,
}

export const INITIAL_STREAMS: Record<WorkflowKey, WorkflowStreamState> = {
  brand: { ...INITIAL_STREAM },
  research: { ...INITIAL_STREAM },
  studio_write: { ...INITIAL_STREAM },
  studio_check: { ...INITIAL_STREAM },
  editorial: { ...INITIAL_STREAM },
}

export const WorkspaceContext = createContext<WorkspaceContextValue | null>(null)

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext)
  if (!ctx) throw new Error('useWorkspace must be used inside WorkspaceProvider')
  return ctx
}
