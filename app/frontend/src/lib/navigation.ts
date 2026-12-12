export type PageId =
  | 'overview'
  | 'brand'
  | 'research'
  | 'studio'
  | 'editorial'
  | 'activity'
  | 'quality'
  | 'settings'

export type NavGroup = 'workspace' | 'monitor' | 'system'

export type WorkflowKey = 'brand' | 'research' | 'studio_write' | 'studio_check' | 'editorial'

export type NavItem = {
  id: PageId
  group: NavGroup
  label: string
  title: string
  lead: string
  breadcrumb: string
  ucTags: string[]
}

export const NAV_GROUP_LABELS: Record<NavGroup, string> = {
  workspace: 'Không gian làm việc',
  monitor: 'Theo dõi & cải thiện',
  system: 'Hệ thống',
}

export const NAV_ITEMS: readonly NavItem[] = [
  {
    id: 'overview',
    group: 'workspace',
    label: 'Tổng quan',
    title: 'Tổng quan tòa soạn Skyveil',
    lead: 'Theo dõi bài viết chờ duyệt, quy tắc thương hiệu đang hiệu lực và tình trạng vận hành nội dung GEO.',
    breadcrumb: 'Tổng quan',
    ucTags: [],
  },
  {
    id: 'brand',
    group: 'workspace',
    label: 'Thương hiệu',
    title: 'Hồ sơ thương hiệu & Bộ câu hỏi khách hàng',
    lead: 'Chuẩn hóa brief thương hiệu, xây dựng bộ câu hỏi người dùng hay hỏi AI và quản lý quy tắc giọng văn dài hạn.',
    breadcrumb: 'Thương hiệu',
    ucTags: ['UC-01 · K1', 'UC-09 Memory · K4'],
  },
  {
    id: 'research',
    group: 'workspace',
    label: 'Nghiên cứu',
    title: 'Nghiên cứu nguồn tin & Kho tri thức',
    lead: 'Thu thập tài liệu từ danh sách nguồn tin cậy, lọc bẫy chỉ dẫn AI và tổng hợp câu trả lời có trích dẫn.',
    breadcrumb: 'Nghiên cứu',
    ucTags: ['UC-02 · K2 · K3 · K8'],
  },
  {
    id: 'studio',
    group: 'workspace',
    label: 'Soạn bài',
    title: 'Tòa soạn nội dung GEO & Kiểm chứng sự thật',
    lead: 'Lập dàn ý chuẩn GEO, viết bài theo giọng thương hiệu Skyveil và kiểm định độc lập từng khẳng định số liệu.',
    breadcrumb: 'Tòa soạn / Soạn bài',
    ucTags: ['UC-03 · K1 · K2', 'UC-04 · K3 · K6 · K7'],
  },
  {
    id: 'editorial',
    group: 'workspace',
    label: 'Kế hoạch & Duyệt bài',
    title: 'Kế hoạch biên tập 4 tuần & Hàng chờ duyệt',
    lead: 'Điều phối tự động lịch 8 bài viết theo tuần, kiểm chứng đa tác nhân và dừng tại cổng phê duyệt của biên tập viên.',
    breadcrumb: 'Kế hoạch & Duyệt bài',
    ucTags: ['UC-09 · K4 · K5'],
  },
  {
    id: 'activity',
    group: 'monitor',
    label: 'Nhật ký hoạt động',
    title: 'Nhật ký hoạt động & Truy vết trích dẫn',
    lead: 'Xem lại toàn bộ phiên xử lý, tra ngược từng câu trích dẫn về chunk nguồn và mở lại phiên đang tạm dừng.',
    breadcrumb: 'Nhật ký hoạt động',
    ucTags: ['Trace · HR-05 · K8'],
  },
  {
    id: 'quality',
    group: 'monitor',
    label: 'Chất lượng & An toàn',
    title: 'Kiểm soát chất lượng & Lá chắn an toàn',
    lead: 'Theo dõi tỉ lệ đạt tiêu chuẩn nội dung, 7 kịch bản phòng thủ tấn công và đối chiếu cải thiện giữa các phiên bản.',
    breadcrumb: 'Chất lượng & An toàn',
    ucTags: ['Eval & Security · K7 · K8'],
  },
  {
    id: 'settings',
    group: 'system',
    label: 'Cấu hình & Quy chuẩn',
    title: 'Quy chuẩn vận hành & Chính sách bảo vệ',
    lead: 'Tổng hợp các lớp kiểm soát nguồn tin, bảo vệ dữ liệu cá nhân, phân quyền tác nhân và chế độ trình diễn.',
    breadcrumb: 'Cấu hình & Quy chuẩn',
    ucTags: ['Governance · K8'],
  },
] as const

export const VALID_PAGE_IDS = new Set<string>(NAV_ITEMS.map((item) => item.id))

export const UC_BUSINESS_META: Record<
  string,
  { label: string; page: PageId; subTab?: string; workflow: WorkflowKey; badge: string }
> = {
  uc01: {
    label: 'Phân tích thương hiệu',
    page: 'brand',
    subTab: 'brief',
    workflow: 'brand',
    badge: 'UC-01',
  },
  uc02: {
    label: 'Nghiên cứu nguồn tin',
    page: 'research',
    subTab: 'run',
    workflow: 'research',
    badge: 'UC-02',
  },
  uc03: {
    label: 'Soạn bài GEO',
    page: 'studio',
    subTab: 'write',
    workflow: 'studio_write',
    badge: 'UC-03',
  },
  uc04: {
    label: 'Kiểm chứng sự thật',
    page: 'studio',
    subTab: 'check',
    workflow: 'studio_check',
    badge: 'UC-04',
  },
  uc09: {
    label: 'Chiến dịch 4 tuần',
    page: 'editorial',
    subTab: 'calendar',
    workflow: 'editorial',
    badge: 'UC-09',
  },
}

const RUN_ID_RE = /^[0-9a-f]{32}$/

export type ParsedHashRoute = {
  page: PageId
  subTab: string | null
  runId: string | null
}

export function parseHashRoute(hash: string): ParsedHashRoute {
  const cleaned = hash.replace(/^#\/?/, '').trim()
  if (!cleaned) return { page: 'overview', subTab: null, runId: null }

  const [rawPage, rawQuery = ''] = cleaned.split('?')
  const page: PageId = VALID_PAGE_IDS.has(rawPage) ? (rawPage as PageId) : 'overview'
  const params = new URLSearchParams(rawQuery)
  const subTab = params.get('tab')?.trim() || null
  const rawRun = params.get('run')?.trim().toLowerCase() || ''
  const runId = RUN_ID_RE.test(rawRun) ? rawRun : null
  return { page, subTab, runId }
}

export function formatHashRoute(
  page: PageId,
  opts?: { subTab?: string | null; runId?: string | null },
): string {
  const params = new URLSearchParams()
  if (opts?.subTab) params.set('tab', opts.subTab)
  if (opts?.runId && RUN_ID_RE.test(opts.runId.toLowerCase())) {
    params.set('run', opts.runId.toLowerCase())
  }
  const qs = params.toString()
  return qs ? `#${page}?${qs}` : `#${page}`
}

export function countPendingApprovals(runs: Array<{ uc: string; status: string }>): number {
  return runs.filter((r) => r.uc === 'uc09' && r.status === 'awaiting_approval').length
}

export function getNavItem(page: PageId): NavItem {
  return NAV_ITEMS.find((item) => item.id === page) ?? NAV_ITEMS[0]
}
