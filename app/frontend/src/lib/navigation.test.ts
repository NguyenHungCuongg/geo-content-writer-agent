import assert from 'node:assert/strict'
import test from 'node:test'
import {
  countPendingApprovals,
  formatHashRoute,
  getConfigHealthNotice,
  parseHashRoute,
  reconcileRunStatus,
  resolveDeepLinkAction,
  resolveStudioView,
  UC_BUSINESS_META,
} from './navigation.ts'
import { deriveProgressStages, describeEventMeta, getActiveRuntimeWarning } from './events.ts'
import { filterPrompts, pickInitialPromptIds, togglePromptSelection } from './prompts.ts'

test('parseHashRoute falls back to overview on empty or unknown hash', () => {
  assert.deepEqual(parseHashRoute(''), { page: 'overview', subTab: null, runId: null })
  assert.deepEqual(parseHashRoute('#unknown'), { page: 'overview', subTab: null, runId: null })
})

test('formatHashRoute and parseHashRoute round-trip page, subTab and runId', () => {
  const runId = 'a'.repeat(32)
  const hash = formatHashRoute('editorial', { subTab: 'approvals', runId })
  assert.equal(hash, `#editorial?tab=approvals&run=${runId}`)
  assert.deepEqual(parseHashRoute(hash), {
    page: 'editorial',
    subTab: 'approvals',
    runId,
  })
})

test('parseHashRoute ignores malformed runId in hash', () => {
  assert.deepEqual(parseHashRoute('#studio?tab=check&run=../../etc'), {
    page: 'studio',
    subTab: 'check',
    runId: null,
  })
})

test('UC_BUSINESS_META maps all 5 UCs to business pages', () => {
  assert.equal(UC_BUSINESS_META.uc01.page, 'brand')
  assert.equal(UC_BUSINESS_META.uc02.page, 'research')
  assert.equal(UC_BUSINESS_META.uc03.page, 'studio')
  assert.equal(UC_BUSINESS_META.uc04.page, 'studio')
  assert.equal(UC_BUSINESS_META.uc09.page, 'editorial')
})

test('countPendingApprovals counts only uc09 awaiting_approval runs', () => {
  assert.equal(
    countPendingApprovals([
      { uc: 'uc09', status: 'awaiting_approval' },
      { uc: 'uc09', status: 'done' },
      { uc: 'uc03', status: 'awaiting_approval' },
    ]),
    1,
  )
})

test('deriveProgressStages tracks studio_write outline and article completion', () => {
  const stages = deriveProgressStages(
    'studio_write',
    [
      { ts: 't0', run_id: 'r1', event: 'input', topic: 'mái tôn', prompts: [{}] },
      { ts: 't1', run_id: 'r1', event: 'decision', action: 'outline_ready', h2: ['A', 'B'] },
      { ts: 't2', run_id: 'r1', event: 'output', article: { citations: [{ n: 1 }] } },
    ],
    'done',
  )
  assert.ok(stages.length >= 3)
  assert.ok(stages.every((s) => s.status === 'done'))
})

test('deriveProgressStages marks approval stage warning when editorial awaits approval', () => {
  const stages = deriveProgressStages(
    'editorial',
    [
      { ts: 't0', run_id: 'r1', event: 'decision', action: 'calendar_planned', total_items: 8, weeks: [1, 2, 3, 4] },
      { ts: 't1', run_id: 'r1', event: 'node', name: 'research', status: 'done', item_id: 'art-01' },
      { ts: 't2', run_id: 'r1', event: 'node', name: 'write', status: 'done', item_id: 'art-01' },
      { ts: 't3', run_id: 'r1', event: 'node', name: 'fact_check', status: 'done', item_id: 'art-01' },
      { ts: 't4', run_id: 'r1', event: 'decision', action: 'await_approval', item_id: 'art-01', title: 'Bài 1', blocking: 1 },
    ],
    'awaiting_approval',
  )
  const approvalStage = stages.find((s) => s.id === 'approve')
  assert.equal(approvalStage?.status, 'warning')
})

test('describeEventMeta formats await_approval clearly', () => {
  const meta = describeEventMeta({
    ts: 't0',
    run_id: 'r1',
    event: 'decision',
    action: 'await_approval',
    item_id: 'art-01',
    title: 'Sơn chống nóng',
    blocking: 2,
  })
  assert.equal(meta.tone, 'warning')
  assert.match(meta.text, /art-01/)
})

test('resolveStudioView targets studio_check trace and rail during 1-click fact-check after UC-03', () => {
  const writeId = '1'.repeat(32)
  const checkId = '2'.repeat(32)

  // User is in write mode, clicked 1-click Fact-check -> canvasTab is factcheck
  const duringCheck = resolveStudioView({
    mode: 'write',
    canvasTab: 'factcheck',
    traceTarget: 'studio_check',
    writeRunId: writeId,
    checkRunId: checkId,
    hasArticle: true,
    hasReport: false,
  })
  assert.equal(duringCheck.railWorkflow, 'studio_check')
  assert.equal(duringCheck.activeTraceRunId, checkId)

  // User opens Trace while inspecting fact-check -> must show checkId, NOT writeId
  const onTrace = resolveStudioView({
    mode: 'write',
    canvasTab: 'trace',
    traceTarget: 'studio_check',
    writeRunId: writeId,
    checkRunId: checkId,
    hasArticle: true,
    hasReport: true,
  })
  assert.equal(onTrace.activeTraceRunId, checkId)
  assert.equal(onTrace.closeTraceTab, 'factcheck')

  // Closing Trace in standalone check mode returns to factcheck, not empty article
  const standaloneCheck = resolveStudioView({
    mode: 'check',
    canvasTab: 'trace',
    traceTarget: 'studio_check',
    writeRunId: null,
    checkRunId: checkId,
    hasArticle: false,
    hasReport: true,
  })
  assert.equal(standaloneCheck.closeTraceTab, 'factcheck')
})

test('resolveDeepLinkAction replays runId on hashchange when workflow is not yet attached', () => {
  const runId = 'b'.repeat(32)
  assert.deepEqual(
    resolveDeepLinkAction(`#editorial?tab=approvals&run=${runId}`, {
      brand: null,
      research: null,
      studio_write: null,
      studio_check: null,
      editorial: null,
    }),
    { workflow: 'editorial', runId },
  )
  assert.equal(
    resolveDeepLinkAction(`#editorial?tab=approvals&run=${runId}`, {
      brand: null,
      research: null,
      studio_write: null,
      studio_check: null,
      editorial: runId,
    }),
    null,
  )
  assert.deepEqual(
    resolveDeepLinkAction(`#studio?tab=check&run=${runId}`, {
      brand: null,
      research: null,
      studio_write: null,
      studio_check: null,
      editorial: null,
    }),
    { workflow: 'studio_check', runId },
  )
})

test('reconcileRunStatus optimistically updates awaiting_approval so badge count never races', () => {
  const runId = 'c'.repeat(32)
  const initial = [{ run_id: runId, uc: 'uc09', status: 'running', created_at: '2026-12-12T00:00:00Z' }]
  const updated = reconcileRunStatus(initial, runId, 'uc09', 'awaiting_approval')
  assert.equal(countPendingApprovals(updated), 1)

  const inserted = reconcileRunStatus([], runId, 'uc09', 'awaiting_approval')
  assert.equal(countPendingApprovals(inserted), 1)
  assert.equal(inserted[0].run_id, runId)
})

test('getConfigHealthNotice surfaces configError and empty allowlist explicitly', () => {
  assert.deepEqual(
    getConfigHealthNotice('Backend offline', { A: [], B: [], C: [] }),
    { kind: 'error', message: 'Backend offline' },
  )
  assert.equal(
    getConfigHealthNotice(null, { A: [], B: [], C: [] })?.kind,
    'empty_allowlist',
  )
  assert.equal(
    getConfigHealthNotice(null, { A: ['moc.gov.vn'], B: [], C: [] }),
    null,
  )
})

test('describeEventMeta formats llm_retry and stall_warning as warnings', () => {
  const retryMeta = describeEventMeta({
    ts: 't0',
    run_id: 'r1',
    event: 'decision',
    action: 'llm_retry',
    source: 'llm',
    code: 429,
    attempt: 1,
    max_retries: 3,
    wait_s: 37,
    message: 'lỗi 429: rate limit',
  })
  assert.equal(retryMeta.tone, 'warning')
  assert.equal(retryMeta.icon, 'refresh')
  assert.match(retryMeta.text, /429/)
  assert.match(retryMeta.text, /37/)

  const stallMeta = describeEventMeta({
    ts: 't1',
    run_id: 'r1',
    event: 'decision',
    action: 'stall_warning',
    idle_seconds: 45,
    message: 'Phiên chạy chưa có phản hồi mới sau 45 giây.',
  })
  assert.equal(stallMeta.tone, 'warning')
  assert.equal(stallMeta.icon, 'alert')
  assert.match(stallMeta.text, /45/)
})

test('getActiveRuntimeWarning surfaces latest retry/stall while running and clears after progress or terminal status', () => {
  const retryEvt = {
    ts: 't1',
    run_id: 'r1',
    event: 'decision',
    action: 'llm_retry',
    code: 429,
    attempt: 1,
    max_retries: 3,
    wait_s: 30,
  }
  const active = getActiveRuntimeWarning([retryEvt], 'running')
  assert.equal(active?.kind, 'retry')
  assert.match(active?.message ?? '', /30/)

  const stallEvt = {
    ts: 't1',
    run_id: 'r1',
    event: 'decision',
    action: 'stall_warning',
    idle_seconds: 45,
    message: 'Chưa có phản hồi sau 45 giây.',
  }
  const activeStall = getActiveRuntimeWarning([stallEvt], 'running')
  assert.equal(activeStall?.kind, 'stall')
  assert.match(activeStall?.message ?? '', /45/)

  const progressEvt = {
    ts: 't2',
    run_id: 'r1',
    event: 'llm_call',
    model: 'gemini',
    input_tokens: 10,
    output_tokens: 5,
  }
  assert.equal(getActiveRuntimeWarning([retryEvt, progressEvt], 'running'), null)
  assert.equal(getActiveRuntimeWarning([retryEvt], 'done'), null)
  assert.equal(getActiveRuntimeWarning([retryEvt], 'failed'), null)
  assert.equal(getActiveRuntimeWarning([stallEvt], 'awaiting_approval'), null)
})

test('filterPrompts filters by intent and case-insensitive text query', () => {
  const sample = [
    { id: 'p1', text: 'Sơn chống nóng mái tôn có giảm 15 độ không?', intent: 'informational' as const, topic: 'mái tôn', persona: 'A', keywords: [], mentions_brand: false },
    { id: 'p2', text: 'So sánh Skyveil và Nimbara loại nào tốt hơn?', intent: 'commercial' as const, topic: 'so sánh', persona: 'A', keywords: [], mentions_brand: false },
    { id: 'p3', text: 'Mua sơn chống nóng mái tôn ở đâu?', intent: 'transactional' as const, topic: 'mái tôn', persona: 'A', keywords: [], mentions_brand: false },
  ]
  assert.deepEqual(filterPrompts(sample, 'all', '').map((p) => p.id), ['p1', 'p2', 'p3'])
  assert.deepEqual(filterPrompts(sample, 'commercial', '').map((p) => p.id), ['p2'])
  assert.deepEqual(filterPrompts(sample, 'all', 'MÁI TÔN').map((p) => p.id), ['p1', 'p3'])
  assert.deepEqual(filterPrompts(sample, 'transactional', 'mái tôn').map((p) => p.id), ['p3'])
})

test('togglePromptSelection adds up to maxCount and removes existing ids', () => {
  assert.deepEqual(togglePromptSelection(['p1', 'p2'], 'p3', 3), ['p1', 'p2', 'p3'])
  assert.deepEqual(togglePromptSelection(['p1', 'p2', 'p3'], 'p4', 3), ['p1', 'p2', 'p3'])
  assert.deepEqual(togglePromptSelection(['p1', 'p2', 'p3'], 'p2', 3), ['p1', 'p3'])
})

test('pickInitialPromptIds preserves matching questions or falls back to defaultCount', () => {
  const sample = [
    { id: 'p1', text: 'Câu 1', intent: 'informational' as const, topic: 't', persona: 'A', keywords: [], mentions_brand: false },
    { id: 'p2', text: 'Câu 2', intent: 'informational' as const, topic: 't', persona: 'A', keywords: [], mentions_brand: false },
    { id: 'p3', text: 'Câu 3', intent: 'commercial' as const, topic: 't', persona: 'A', keywords: [], mentions_brand: false },
    { id: 'p4', text: 'Câu 4', intent: 'commercial' as const, topic: 't', persona: 'A', keywords: [], mentions_brand: false },
    { id: 'p5', text: 'Câu 5', intent: 'transactional' as const, topic: 't', persona: 'A', keywords: [], mentions_brand: false },
  ]
  assert.deepEqual(pickInitialPromptIds(sample, ['Câu 2', 'Câu 4'], 4, 8), ['p2', 'p4'])
  assert.deepEqual(pickInitialPromptIds(sample, ['Câu mặc định khác'], 4, 8), ['p1', 'p2', 'p3', 'p4'])
})
