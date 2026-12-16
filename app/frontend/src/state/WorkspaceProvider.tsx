import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { fetchRuns, fetchWorkspaceConfig, watchRun } from '../api'
import type { PromptSet, RunSummary, WorkspaceConfig } from '../api'
import {
  countPendingApprovals,
  formatHashRoute,
  parseHashRoute,
  reconcileRunStatus,
  resolveDeepLinkAction,
  UC_BUSINESS_META,
  WORKFLOW_TO_UC,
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
  const attachedRunIdsRef = useRef<Record<WorkflowKey, string | null>>({
    brand: null,
    research: null,
    studio_write: null,
    studio_check: null,
    editorial: null,
  })
  const timersRef = useRef<Set<ReturnType<typeof setTimeout>>>(new Set())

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

  const scheduleRefreshRuns = useCallback(() => {
    void refreshRuns()
    const timer = setTimeout(() => {
      timersRef.current.delete(timer)
      void refreshRuns()
    }, 800)
    timersRef.current.add(timer)
  }, [refreshRuns])

  const attachWorkflowStream = useCallback(
    (workflow: WorkflowKey, runId: string, opts?: { reset?: boolean }) => {
      closersRef.current[workflow]?.()
      closersRef.current[workflow] = undefined
      attachedRunIdsRef.current[workflow] = runId

      updateStream(workflow, (prev) => ({
        runId,
        status: 'running',
        events: opts?.reset ? [] : prev.events,
        notice: null,
        stallNotice: null,
      }))

      let seenNode = workflow === 'editorial'
      closersRef.current[workflow] = watchRun(
        runId,
        (event) => {
          if (event.event === 'node' || event.uc === 'uc09') seenNode = true

          let terminalOrPauseStatus: 'awaiting_approval' | 'done' | 'failed' | null = null
          if (event.event === 'decision' && event.action === 'await_approval') {
            terminalOrPauseStatus = 'awaiting_approval'
          } else if (event.event === 'output') {
            if (!seenNode || event.uc === 'uc09' || 'calendar' in event) {
              terminalOrPauseStatus = 'done'
            }
          } else if (event.event === 'error') {
            terminalOrPauseStatus = 'failed'
          }

          updateStream(workflow, (prev) => {
            if (prev.runId !== runId) return prev
            return {
              ...prev,
              status: terminalOrPauseStatus ?? prev.status,
              events: [...prev.events, event],
              stallNotice: null,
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
          if (terminalOrPauseStatus) {
            const uc = WORKFLOW_TO_UC[workflow]
            setRuns((prev) => reconcileRunStatus(prev, runId, uc, terminalOrPauseStatus))
            scheduleRefreshRuns()
          }
        },
        () => {
          updateStream(workflow, (prev) =>
            prev.runId === runId
              ? {
                  ...prev,
                  status: 'failed',
                  notice: `Mất kết nối tới phiên ${runId.slice(0, 8)}.`,
                  stallNotice: null,
                }
              : prev,
          )
        },
        {
          stallTimeoutMs: 90_000,
          onStall: (idleMs) => {
            const idleSec = Math.round(idleMs / 1000)
            updateStream(workflow, (prev) =>
              prev.runId === runId && prev.status === 'running'
                ? {
                    ...prev,
                    stallNotice: `Chưa nhận tín hiệu từ máy chủ trong ${idleSec} giây. Phiên có thể đang bị nghẽn hoặc chờ API.`,
                  }
                : prev,
            )
          },
        },
      )
    },
    [scheduleRefreshRuns, updateStream],
  )

  const startWorkflowRun = useCallback(
    async (workflow: WorkflowKey, starter: () => Promise<string>): Promise<string | null> => {
      closersRef.current[workflow]?.()
      closersRef.current[workflow] = undefined
      attachedRunIdsRef.current[workflow] = null
      updateStream(workflow, () => ({
        runId: null,
        status: 'running',
        events: [],
        notice: null,
        stallNotice: null,
      }))
      try {
        const id = await starter()
        const current = parseHashRoute(window.location.hash)
        const nextHash = formatHashRoute(current.page, { subTab: current.subTab, runId: id })
        if (window.location.hash !== nextHash) {
          window.history.replaceState(null, '', nextHash)
        }
        attachWorkflowStream(workflow, id, { reset: true })
        setRuns((prev) => reconcileRunStatus(prev, id, WORKFLOW_TO_UC[workflow], 'running'))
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

  // Cleanup SSE streams and timers on unmount
  useEffect(() => {
    const closers = closersRef.current
    const timers = timersRef.current
    return () => {
      for (const close of Object.values(closers)) {
        close?.()
      }
      for (const t of timers) {
        clearTimeout(t)
      }
      timers.clear()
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
    const action = resolveDeepLinkAction(window.location.hash, attachedRunIdsRef.current)
    if (!action) return
    let cancelled = false
    queueMicrotask(() => {
      if (!cancelled) attachWorkflowStream(action.workflow, action.runId, { reset: true })
    })
    return () => {
      cancelled = true
    }
  }, [attachWorkflowStream])

  // Sync browser Back/Forward hash navigation (including ?run= trace replay)
  useEffect(() => {
    function onHashChange() {
      const parsed = parseHashRoute(window.location.hash)
      setPage(parsed.page)
      setSubTab(parsed.subTab)
      const action = resolveDeepLinkAction(window.location.hash, attachedRunIdsRef.current)
      if (action) {
        attachWorkflowStream(action.workflow, action.runId, { reset: true })
      }
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [attachWorkflowStream])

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
