import assert from 'node:assert/strict'
import test from 'node:test'
import {
  countPendingApprovals,
  formatHashRoute,
  parseHashRoute,
  UC_BUSINESS_META,
} from './navigation.ts'
import { deriveProgressStages, describeEventMeta } from './events.ts'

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
