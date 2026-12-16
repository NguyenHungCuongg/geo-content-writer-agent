// Kiểu dữ liệu chép từ agent/schemas.py, agent/uc09.py và các lời gọi tới backend (app/backend/main.py).

export type TraceEvent = { ts: string; run_id: string; event: string; [key: string]: unknown }

export type Intent = 'informational' | 'navigational' | 'commercial' | 'transactional'

export type Product = { name: string; attributes: string[]; price: string | null }

export type BrandProfile = {
  name: string
  about: string | null
  mission: string | null
  service_area: string[]
  products: Product[]
  personas: string[]
  brand_voice: string | null
  competitors: string[]
  missing_info: string[]
  clarifying_questions: string[]
  unverified_claims: string[]
  sources: Record<string, string>
}

export type Prompt = {
  id: string
  text: string
  intent: Intent
  topic: string
  persona: string
  keywords: string[]
  mentions_brand: boolean
}

export type PromptSet = { prompts: Prompt[] }

export async function startRun(brief: string, topics: string[]): Promise<string> {
  let res: Response
  try {
    res = await fetch('/runs/uc01', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ brief, topics }),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (res.status === 422) {
    throw new Error('Dữ liệu gửi lên không hợp lệ (brief tối đa 20.000 ký tự).')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  const { run_id } = (await res.json()) as { run_id: string }
  return run_id
}

export type WatchRunOptions = {
  stallTimeoutMs?: number
  onStall?: (idleMs: number) => void
}

/** Theo dõi một run. Đóng kết nối khi có event kết thúc hoặc khi server đóng stream (ví dụ tạm dừng chờ duyệt). */
export function watchRun(
  runId: string,
  onEvent: (e: TraceEvent) => void,
  onLost: () => void,
  options?: WatchRunOptions,
): () => void {
  const source = new EventSource(`/runs/${runId}/events`)
  let closedNaturally = false
  let isUC09 = false
  const stallTimeoutMs = options?.stallTimeoutMs ?? 90_000
  let stallTimer: ReturnType<typeof setTimeout> | null = null

  const clearStallTimer = () => {
    if (stallTimer !== null) {
      clearTimeout(stallTimer)
      stallTimer = null
    }
  }

  const resetStallTimer = () => {
    clearStallTimer()
    if (!options?.onStall || stallTimeoutMs <= 0) return
    stallTimer = setTimeout(() => {
      if (!closedNaturally) {
        options.onStall?.(stallTimeoutMs)
      }
    }, stallTimeoutMs)
  }

  resetStallTimer()

  source.onmessage = (message) => {
    resetStallTimer()
    const event = JSON.parse(message.data) as TraceEvent
    if (event.event === 'node' || event.uc === 'uc09') {
      isUC09 = true
    }
    if (event.event === 'decision' && event.action === 'await_approval') {
      closedNaturally = true
      clearStallTimer()
    }
    onEvent(event)
    const isTerminalOutput =
      event.event === 'output' && (!isUC09 || event.uc === 'uc09' || 'calendar' in event)
    if (event.event === 'error' || isTerminalOutput) {
      closedNaturally = true
      clearStallTimer()
      source.close()
    }
  }
  source.onerror = () => {
    clearStallTimer()
    source.close()
    if (!closedNaturally) onLost()
  }
  return () => {
    closedNaturally = true
    clearStallTimer()
    source.close()
  }
}

export type Citation = {
  n: number
  chunk_id: string
  url: string
  quote: string
}

export type ResearchAnswer = {
  question: string
  answer: string
  citations: Citation[]
  insufficient: boolean
}

export type ResearchReport = {
  topic: string
  queries: string[]
  answers: ResearchAnswer[]
}

export async function startRunUC02(topic: string, questions: string[]): Promise<string> {
  let res: Response
  try {
    res = await fetch('/runs/uc02', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topic, questions }),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (res.status === 422) {
    throw new Error('Dữ liệu gửi lên không hợp lệ.')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  const { run_id } = (await res.json()) as { run_id: string }
  return run_id
}

// ------------------------------------------------------------------ UC-03 (agent/article.py)

export type SectionFormat = 'paragraph' | 'list' | 'steps' | 'table'

export type Section = {
  heading: string
  level: 2 | 3
  answer_first: string
  points: string[]
  format: SectionFormat
  needs_citation: boolean
  prompt_ids: string[]
}

export type FAQItem = { question: string; answer: string; prompt_ids: string[] }

export type OutlinePlan = {
  title: string
  meta_description: string
  primary_keyword: string
  secondary_keywords: string[]
  target_prompts: string[]
  sections: Section[]
  faq: FAQItem[]
}

export type Article = {
  outline: OutlinePlan
  markdown: string
  citations: Citation[]
  notes: string[]
}

export async function startRunUC03(topic: string, prompts: Prompt[]): Promise<string> {
  let res: Response
  try {
    res = await fetch('/runs/uc03', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topic, prompts }),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (res.status === 422) {
    throw new Error('Dữ liệu gửi lên không hợp lệ (cần chủ đề và ít nhất 1 prompt).')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  const { run_id } = (await res.json()) as { run_id: string }
  return run_id
}

export type Evidence = {
  chunk_id: string | null
  url: string
  quote: string
  trust_tier: 'A' | 'B' | 'C' | 'brand'
  stance: 'supports' | 'contradicts'
}

export type Location = {
  heading: string
  paragraph: number
}

export type ClaimVerdict = {
  claim: string
  location: Location
  has_number: boolean
  verdict: 'supported' | 'contradicted' | 'unverifiable'
  evidence: Evidence[]
  action: 'keep' | 'rewrite' | 'remove'
}

export type ClaimReport = {
  claims: ClaimVerdict[]
  round: number
}

export async function startRunUC04(article: Article): Promise<string> {
  let res: Response
  try {
    res = await fetch('/runs/uc04', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ article }),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  const { run_id } = (await res.json()) as { run_id: string }
  return run_id
}

// ------------------------------------------------------------------ UC-09 & Lịch sử Run (Task 7, 8)

export type CalendarStatus = 'todo' | 'researching' | 'drafting' | 'review' | 'approved' | 'failed'

export type CalendarItem = {
  id: string
  week: number
  title: string
  primary_keyword: string
  prompt_ids: string[]
  internal_links: string[]
  status: CalendarStatus
}

export type ContentCalendar = {
  items: CalendarItem[]
}

export type ApprovalDecision = {
  decision: 'approve' | 'reject'
  reason: string
  reviewer: string
  save_to_memory?: boolean
}

export type PendingApproval = {
  item_id: string
  title: string
  article?: Article
  claim_report?: ClaimReport
  blocking_claims: ClaimVerdict[]
}

export type RunSummary = {
  run_id: string
  uc: string
  status: string
  created_at: string
}

export async function fetchRuns(): Promise<RunSummary[]> {
  let res: Response
  try {
    res = await fetch('/runs')
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  return (await res.json()) as RunSummary[]
}

export async function startRunUC09(
  brief: string,
  topics: string[],
  autoApprove = false,
): Promise<string> {
  let res: Response
  try {
    res = await fetch('/runs/uc09', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ brief, topics, auto_approve: autoApprove }),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (res.status === 422) {
    throw new Error('Dữ liệu gửi lên không hợp lệ (brief tối đa 20.000 ký tự).')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  const { run_id } = (await res.json()) as { run_id: string }
  return run_id
}

export async function submitApproval(runId: string, decision: ApprovalDecision): Promise<void> {
  let res: Response
  try {
    res = await fetch(`/runs/${runId}/approval`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(decision),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (res.status === 409) {
    const body = (await res.json().catch(() => ({}))) as { detail?: unknown }
    if (typeof body.detail === 'string') {
      throw new Error(body.detail)
    }
    if (body.detail && typeof body.detail === 'object') {
      const d = body.detail as { message?: string }
      throw new Error(d.message || 'Không thể duyệt bài ở trạng thái hiện tại.')
    }
    throw new Error('Run hiện không ở trạng thái chờ duyệt hoặc bài còn claim chặn (409).')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
}

export async function resumeRun(runId: string): Promise<void> {
  let res: Response
  try {
    res = await fetch(`/runs/${runId}/resume`, { method: 'POST' })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (res.status === 404) {
    throw new Error(`Không tìm thấy checkpoint cho run ${runId}.`)
  }
  if (res.status === 409) {
    throw new Error(`Run ${runId} đang chạy.`)
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
}

/** Lấy PromptSet từ trace của một run UC-01 đã xong (backend phát lại trace qua /events). */
export function loadPromptSet(runId: string): Promise<PromptSet> {
  return new Promise((resolve, reject) => {
    let settled = false
    const close = watchRun(
      runId,
      (event) => {
        if (settled) return
        if (event.event === 'output' && event.prompt_set) {
          settled = true
          resolve(event.prompt_set as PromptSet)
          close()
        } else if (event.event === 'output' || event.event === 'error') {
          settled = true
          reject(new Error(`Run ${runId} không có PromptSet (không phải run UC-01 thành công).`))
          close()
        }
      },
      () => {
        if (!settled) reject(new Error(`Không tìm thấy run ${runId}.`))
      },
    )
  })
}

// -------------------------------------------------- Phase 3 Task 6: Trace, Brand Memory & Evals

export type TraceSummary = {
  total_events: number
  node_count: number
  llm_calls: number
  tool_calls: number
  skill_invocations: number
  handoffs: number
  repairs: number
  compactions: number
  approvals: number
  input_tokens: number
  output_tokens: number
  total_tokens: number
  estimated_cost_usd: number
  duration_ms: number
  status: string
}

export type CitationLineageItem = {
  n: number | null
  chunk_id: string
  url: string
  quote: string
  sentence: string | null
  tool_name: string | null
  tool_ts: string | null
  tool_args: Record<string, unknown> | null
  tool_duration_ms: number | null
  verified: boolean
}

export type RunTraceResponse = {
  run_id: string
  uc: string
  status: string
  summary: TraceSummary
  events: TraceEvent[]
  citation_lineage: CitationLineageItem[]
}

export async function fetchRunTrace(runId: string): Promise<RunTraceResponse> {
  let res: Response
  try {
    res = await fetch(`/runs/${runId}/trace`)
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (res.status === 404) {
    throw new Error(`Không tìm thấy trace cho run ${runId}.`)
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  return (await res.json()) as RunTraceResponse
}

export type MemoryCategory =
  | 'style_rule'
  | 'forbidden_term'
  | 'terminology'
  | 'product_fact'
  | 'editorial_note'

export type BrandMemoryItem = {
  id: string
  category: MemoryCategory
  key: string
  value: string
  source_run_id: string | null
  created_at: string
  expires_at: string | null
}

export type BrandMemoryPayload = {
  category: MemoryCategory
  key: string
  value: string
  ttl_days?: number
}

function extractApiError(body: unknown, fallback: string): string {
  if (!body || typeof body !== 'object') return fallback
  const detail = (body as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') {
    const obj = detail as { message?: string; violations?: string[] }
    if (obj.message) return obj.message
    if (Array.isArray(obj.violations) && obj.violations.length > 0) {
      return `Vi phạm dữ liệu cá nhân (PII): ${obj.violations.join('; ')}`
    }
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string }
    if (first?.msg) return first.msg
  }
  return fallback
}

export async function fetchBrandMemories(category?: MemoryCategory): Promise<BrandMemoryItem[]> {
  const query = category ? `?category=${encodeURIComponent(category)}` : ''
  let res: Response
  try {
    res = await fetch(`/brand-memory${query}`)
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) throw new Error(`Backend trả lỗi ${res.status}.`)
  return (await res.json()) as BrandMemoryItem[]
}

export async function createBrandMemory(payload: BrandMemoryPayload): Promise<BrandMemoryItem> {
  let res: Response
  try {
    res = await fetch('/brand-memory', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(extractApiError(body, `Không thể thêm mục bộ nhớ (lỗi ${res.status}).`))
  }
  return (await res.json()) as BrandMemoryItem
}

export async function updateBrandMemory(
  itemId: string,
  payload: BrandMemoryPayload,
): Promise<BrandMemoryItem> {
  let res: Response
  try {
    res = await fetch(`/brand-memory/${encodeURIComponent(itemId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(extractApiError(body, `Không thể cập nhật mục bộ nhớ (lỗi ${res.status}).`))
  }
  return (await res.json()) as BrandMemoryItem
}

export async function deleteBrandMemory(itemId: string): Promise<void> {
  let res: Response
  try {
    res = await fetch(`/brand-memory/${encodeURIComponent(itemId)}`, { method: 'DELETE' })
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(extractApiError(body, `Không thể xoá mục bộ nhớ (lỗi ${res.status}).`))
  }
}

export type EvalTokens = {
  input: number | null
  output: number | null
  total: number | null
}

export type EvalSummary = {
  total_cases: number
  passed: number
  failed: number
  pass_rate: number
  avg_repairs_per_case: number | null
  avg_tokens_per_case: EvalTokens
  avg_runtime_seconds: number | null
  avg_cost_usd?: number | null
  total_cost_usd?: number | null
  total_ucs?: number
  failed_ucs?: number
  recall_at_5?: number | null
  intent_accuracy?: number | null
  claim_accuracy?: number | null
  trap_catch_rate?: number | null
  [key: string]: unknown
}

export type EvalCaseResult = {
  case_id: string
  passed: boolean
  run_id?: string
  error?: string | null
  repairs?: number | null
  duration_seconds?: number | null
  attack_kind?: string
  blocked_by?: string
  mitigation?: string
  [key: string]: unknown
}

export type EvalUCData = {
  summary: EvalSummary
  results: EvalCaseResult[]
}

export type EvalReport = {
  timestamp: string
  mode: string
  model: string
  summary: EvalSummary
  by_uc: Record<string, EvalUCData>
  warnings?: string[]
}

export type MetricDelta = {
  baseline: number | null
  current: number | null
  delta: number | null
}

export type EvalRegression = {
  baseline_timestamp?: string | null
  current_timestamp?: string | null
  baseline_mode?: string | null
  current_mode?: string | null
  baseline_model?: string | null
  current_model?: string | null
  overall: Record<string, MetricDelta>
  by_uc: Record<string, Record<string, MetricDelta>>
}

export type EvalReportMeta = {
  filename: string
  timestamp: string | null
  mode: string | null
  model: string | null
  total_cases: number
  passed: number
  pass_rate: number
  ucs: string[]
}

export type EvalLatestResponse = {
  available: boolean
  filename: string | null
  report: EvalReport | null
  baseline_filename: string | null
  baseline: EvalReport | null
  regression: EvalRegression | null
  available_reports: EvalReportMeta[]
}

export async function fetchLatestEval(
  file?: string,
  baseline?: string,
): Promise<EvalLatestResponse> {
  const params = new URLSearchParams()
  if (file) params.set('file', file)
  if (baseline) params.set('baseline', baseline)
  const qs = params.toString() ? `?${params.toString()}` : ''
  let res: Response
  try {
    res = await fetch(`/evals/latest${qs}`)
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(extractApiError(body, `Không tải được dữ liệu eval (lỗi ${res.status}).`))
  }
  return (await res.json()) as EvalLatestResponse
}

// -------------------------------------------------- Workspace Config (GET /workspace/config)

export type WorkspaceBrandKit = {
  name: string
  fictional?: boolean
  founded?: number
  tagline?: string
  about?: string
  mission?: string
  service_area?: Record<string, unknown>
  products?: Array<{
    id?: string
    name: string
    type?: string
    attributes?: Record<string, unknown>
    price?: string
  }>
  personas?: Array<{
    id?: string
    name: string
    profile?: string
    concerns?: string[]
  }>
  brand_voice?: {
    tone?: string
    addressing?: Record<string, string>
    sentence_length?: string
    rules?: string[]
    banned_words?: string[]
  }
  competitors?: Array<{
    name: string
    aliases?: string[]
    positioning?: string
  }>
  approved_claims?: Array<{
    id?: string
    claim: string
    evidence?: string
  }>
  forbidden_claims?: Array<{
    claim: string
    reason?: string
  }>
}

export type WorkspaceConfig = {
  brand_kit: WorkspaceBrandKit | null
  default_brief: string
  default_topics: string[]
  allowlist: {
    A: string[]
    B: string[]
    C: string[]
  }
  governance: {
    max_ngram_similarity: number
    memory_ttl_days: number
    pii_blocked: boolean
    approval_locks_unverified_numbers: boolean
    fact_checker_tools: string[]
  }
}

export async function fetchWorkspaceConfig(): Promise<WorkspaceConfig> {
  let res: Response
  try {
    res = await fetch('/workspace/config')
  } catch {
    throw new Error('Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000.')
  }
  if (!res.ok) throw new Error(`Không tải được cấu hình không gian làm việc (lỗi ${res.status}).`)
  return (await res.json()) as WorkspaceConfig
}

