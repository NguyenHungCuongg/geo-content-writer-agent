import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { fetchRuns, fetchWorkspaceConfig, watchRun } from '../api'
import type { PromptSet, RunSummary, WorkspaceConfig } from '../api'
import {
  countPendingApprovals,
  formatHashRoute,
  parseHashRoute,
  UC_BUSINESS_META,
} from '../lib/navigation'
import type { PageId, WorkflowKey } from '../lib/navigation'
import {
  INITIAL_STREAMS,
  WorkspaceContext,
} from './workspaceContext'
import type {
  ActivePromptSet,
  NavigateOptions,
  ResearchSeed,
  WorkflowStreamState,
} from './workspaceContext'

const UC_BADGES_STORAGE_KEY = 'skyveil.showUcBadges'

function readSavedUcBadges(): boolean {
  try {
    return window.localStorage.getItem(UC_BADGES_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const initialRoute = useMemo(() => parseHashRoute(window.location.hash), [])
  const [page, setPage] = useState<PageId>(initialRoute.page)
  const [subTab, setSubTab] = useState<string | null>(initialRoute.subTab)

  const [showUcBadges, setShowUcBadgesState] = useState<boolean>(readSavedUcBadges)
  const [config, setConfig] = useState<WorkspaceConfig | null>(null)
  const [configError, setConfigError] = useState<string | null>(null)

  const [runs, setRuns] = useState<RunSummary[]>([])
  const [loadingRuns, setLoadingRuns] = useState(false)
  const [runsError, setRunsError] = useState<string | null>(null)

  const [streams, setStreams] = useState<Record<WorkflowKey, WorkflowStreamState>>(INITIAL_STREAMS)
  const [activePromptSet, setActivePromptSet] = useState<ActivePromptSet | null>(null)
  const [researchSeed, setResearchSeed] = useState<ResearchSeed | null>(null)
  const [memoryVersion, setMemoryVersion] = useState(0)

  const closersRef = useRef<Partial<Record<WorkflowKey, () => void>>>({})

  const setShowUcBadges = useCallback((value: boolean) => {
    setShowUcBadgesState(value)
    try {
      window.localStorage.setItem(UC_BADGES_STORAGE_KEY, value ? 'true' : 'false')
    } catch {
      // ignore storage errors in restricted contexts
    }
  }, [])

  const bumpMemoryVersion = useCallback(() => {
    setMemoryVersion((v) => v + 1)
  }, [])

  const refreshRuns = useCallback(async () => {
    setLoadingRuns(true)
    try {
      const list = await fetchRuns()
      setRuns(list)
      setRunsError(null)
    } catch (err) {
      setRunsError((err as Error).message)
    } finally {
      setLoadingRuns(false)
    }
  }, [])

  const updateStream = useCallback(
    (workflow: WorkflowKey, updater: (prev: WorkflowStreamState) => WorkflowStreamState) => {
      setStreams((prev) => ({ ...prev, [workflow]: updater(prev[workflow]) }))
    },
    [],
  )

  const attachWorkflowStream = useCallback(
    (workflow: WorkflowKey, runId: string, opts?: { reset?: boolean }) => {
      closersRef.current[workflow]?.()
      closersRef.current[workflow] = undefined

      updateStream(workflow, (prev) => ({
        runId,
        status: 'running',
        events: opts?.reset ? [] : prev.events,
        notice: null,
      }))

      let seenNode = workflow === 'editorial'
      closersRef.current[workflow] = watchRun(
        runId,
        (event) => {
          if (event.event === 'node' || event.uc === 'uc09') seenNode = true

          updateStream(workflow, (prev) => {
            if (prev.runId !== runId) return prev
            let nextStatus = prev.status
            if (event.event === 'decision' && event.action === 'await_approval') {
              nextStatus = 'awaiting_approval'
            } else if (event.event === 'output') {
              if (!seenNode || event.uc === 'uc09' || 'calendar' in event) {
                nextStatus = 'done'
              }
            } else if (event.event === 'error') {
              nextStatus = 'failed'
            }
            return {
              ...prev,
              status: nextStatus,
              events: [...prev.events, event],
            }
          })

          if (event.event === 'decision' && event.action === 'brand_memory_saved') {
            setMemoryVersion((v) => v + 1)
          }
          if (event.event === 'output' && event.prompt_set) {
            const ps = event.prompt_set as PromptSet
            setActivePromptSet({
              set: ps,
              runId,
              topic: ps.prompts[0]?.topic || '',
            })
          }
          if (
            event.event === 'error' ||
            (event.event === 'decision' && event.action === 'await_approval') ||
            (event.event === 'output' && (!seenNode || event.uc === 'uc09' || 'calendar' in event))
          ) {
            void refreshRuns()
          }
        },
        () => {
          updateStream(workflow, (prev) =>
            prev.runId === runId
              ? { ...prev, status: 'failed', notice: `Mất kết nối tới phiên ${runId.slice(0, 8)}.` }
              : prev,
          )
        },
      )
    },
    [refreshRuns, updateStream],
  )

  const startWorkflowRun = useCallback(
    async (workflow: WorkflowKey, starter: () => Promise<string>): Promise<string | null> => {
      closersRef.current[workflow]?.()
      closersRef.current[workflow] = undefined
      updateStream(workflow, () => ({
        runId: null,
        status: 'running',
        events: [],
        notice: null,
      }))
      try {
        const id = await starter()
        attachWorkflowStream(workflow, id, { reset: true })
        void refreshRuns()
        return id
      } catch (err) {
        updateStream(workflow, (prev) => ({
          ...prev,
          status: 'failed',
          notice: (err as Error).message,
        }))
        return null
      }
    },
    [attachWorkflowStream, refreshRuns, updateStream],
  )

  const clearWorkflowNotice = useCallback(
    (workflow: WorkflowKey) => {
      updateStream(workflow, (prev) => ({ ...prev, notice: null }))
    },
    [updateStream],
  )

  const navigate = useCallback((nextPage: PageId, opts?: NavigateOptions) => {
    const nextSubTab = opts?.subTab ?? null
    setPage(nextPage)
    setSubTab(nextSubTab)
    const nextHash = formatHashRoute(nextPage, { subTab: nextSubTab, runId: opts?.runId })
    if (window.location.hash !== nextHash) {
      window.location.hash = nextHash
    }
  }, [])

  const openHistoricalRun = useCallback(
    (item: RunSummary) => {
      const meta = UC_BUSINESS_META[item.uc] ?? UC_BUSINESS_META.uc01
      const targetSubTab =
        item.uc === 'uc09' && item.status === 'awaiting_approval' ? 'approvals' : meta.subTab
      navigate(meta.page, { subTab: targetSubTab, runId: item.run_id })
      attachWorkflowStream(meta.workflow, item.run_id, { reset: true })
    },
    [attachWorkflowStream, navigate],
  )

  const sendToResearch = useCallback(
    (topic: string, questions: string[]) => {
      setResearchSeed({
        id: Date.now(),
        topic,
        questions: questions.filter((q) => q.trim()).slice(0, 6),
      })
      navigate('research', { subTab: 'run' })
    },
    [navigate],
  )

  const sendToStudio = useCallback(
    (promptSet: PromptSet, runId: string, topic?: string) => {
      setActivePromptSet({
        set: promptSet,
        runId,
        topic: topic || promptSet.prompts[0]?.topic || '',
      })
      navigate('studio', { subTab: 'write' })
    },
    [navigate],
  )

  // Cleanup SSE streams on unmount
  useEffect(() => {
    const closers = closersRef.current
    return () => {
      for (const close of Object.values(closers)) {
        close?.()
      }
    }
  }, [])

  // Initial load of workspace config & runs history
  useEffect(() => {
    let cancelled = false
    async function bootstrapConfig() {
      try {
        const cfg = await fetchWorkspaceConfig()
        if (!cancelled) {
          setConfig(cfg)
          setConfigError(null)
        }
      } catch (err) {
        if (!cancelled) setConfigError((err as Error).message)
      }
    }
    async function bootstrapRuns() {
      try {
        const list = await fetchRuns()
        if (!cancelled) {
          setRuns(list)
          setRunsError(null)
        }
      } catch (err) {
        if (!cancelled) setRunsError((err as Error).message)
      }
    }
    void bootstrapConfig()
    void bootstrapRuns()
    return () => {
      cancelled = true
    }
  }, [])

  // Restore deep-linked runId from initial hash if present
  useEffect(() => {
    const deepRunId = initialRoute.runId
    if (!deepRunId) return
    const mapPageToWorkflow: Partial<Record<PageId, WorkflowKey>> = {
      brand: 'brand',
      research: 'research',
      studio: initialRoute.subTab === 'check' ? 'studio_check' : 'studio_write',
      editorial: 'editorial',
    }
    const wf = mapPageToWorkflow[initialRoute.page]
    if (!wf) return
    let cancelled = false
    queueMicrotask(() => {
      if (!cancelled) attachWorkflowStream(wf, deepRunId, { reset: true })
    })
    return () => {
      cancelled = true
    }
  }, [attachWorkflowStream, initialRoute])

  // Sync browser Back/Forward hash navigation
  useEffect(() => {
    function onHashChange() {
      const parsed = parseHashRoute(window.location.hash)
      setPage(parsed.page)
      setSubTab(parsed.subTab)
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  const pendingApprovalCount = useMemo(() => countPendingApprovals(runs), [runs])

  const value = useMemo(
    () => ({
      page,
      subTab,
      navigate,
      showUcBadges,
      setShowUcBadges,
      config,
      configError,
      runs,
      loadingRuns,
      runsError,
      pendingApprovalCount,
      refreshRuns,
      streams,
      attachWorkflowStream,
      startWorkflowRun,
      clearWorkflowNotice,
      openHistoricalRun,
      activePromptSet,
      setActivePromptSet,
      researchSeed,
      sendToResearch,
      sendToStudio,
      memoryVersion,
      bumpMemoryVersion,
    }),
    [
      page,
      subTab,
      navigate,
      showUcBadges,
      setShowUcBadges,
      config,
      configError,
      runs,
      loadingRuns,
      runsError,
      pendingApprovalCount,
      refreshRuns,
      streams,
      attachWorkflowStream,
      startWorkflowRun,
      clearWorkflowNotice,
      openHistoricalRun,
      activePromptSet,
      researchSeed,
      sendToResearch,
      sendToStudio,
      memoryVersion,
      bumpMemoryVersion,
    ],
  )

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>
}
