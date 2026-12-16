import type { TraceEvent } from '../api.ts'
import type { WorkflowKey } from './navigation.ts'

export type EventTone = 'neutral' | 'info' | 'warning' | 'error' | 'success'
export type EventIconKind =
  | 'play'
  | 'refresh'
  | 'check'
  | 'alert'
  | 'ban'
  | 'calendar'
  | 'lock'
  | 'user'
  | 'compress'
  | 'trace'
  | 'bookmark'
  | 'shield'

export type EventMeta = {
  text: string
  tone: EventTone
  icon: EventIconKind
}

export type StageStatus = 'pending' | 'active' | 'done' | 'warning' | 'error'

export type ProgressStage = {
  id: string
  label: string
  detail: string
  status: StageStatus
}

export type RuntimeWarning = {
  kind: 'retry' | 'stall'
  title: string
  message: string
}

export function describeEventMeta(e: TraceEvent): EventMeta {
  const d = e as Record<string, unknown>
  switch (e.event) {
    case 'input':
      if (typeof d.brief === 'string') {
        const topics = Array.isArray(d.topics) ? d.topics.join(', ') : ''
        return {
          text: `Nhận brief (${d.brief.length.toLocaleString('vi-VN')} ký tự)${topics ? `, chủ đề: ${topics}` : ''}`,
          tone: 'info',
          icon: 'play',
        }
      }
      if (d.revise) {
        const count = Array.isArray(d.feedback) ? d.feedback.length : 0
        return {
          text: `Nhận ${count} phản hồi biên tập để hiệu chỉnh bản thảo`,
          tone: 'info',
          icon: 'refresh',
        }
      }
      if (Array.isArray(d.prompts)) {
        return {
          text: `Bắt đầu soạn bài chủ đề "${String(d.topic ?? '')}" (${d.prompts.length} câu hỏi mục tiêu)`,
          tone: 'info',
          icon: 'play',
        }
      }
      if (typeof d.topic === 'string') {
        const qCount = Array.isArray(d.questions) ? d.questions.length : 0
        return {
          text: `Bắt đầu nghiên cứu "${d.topic}" (${qCount} câu hỏi)`,
          tone: 'info',
          icon: 'play',
        }
      }
      if (typeof d.article_title === 'string') {
        return {
          text: `Bắt đầu kiểm chứng bản thảo "${d.article_title}"`,
          tone: 'info',
          icon: 'shield',
        }
      }
      return { text: 'Bắt đầu phiên xử lý', tone: 'info', icon: 'play' }

    case 'node': {
      const nodeNames: Record<string, string> = {
        prompt_set: 'Phân tích thương hiệu & câu hỏi',
        plan: 'Lập kế hoạch 4 tuần',
        research: 'Nghiên cứu nguồn tin',
        write: 'Soạn bản thảo GEO',
        fact_check: 'Kiểm chứng sự thật',
        approve: 'Cổng phê duyệt',
      }
      const label = nodeNames[String(d.name ?? '')] ?? String(d.name ?? 'Bước xử lý')
      const itemTag = d.item_id ? ` [${String(d.item_id)}]` : ''
      const status = String(d.status ?? '')
      const msg = d.message ? `: ${String(d.message)}` : ''
      return {
        text: `${label}${itemTag} — ${status}${msg}`,
        tone: status === 'error' ? 'error' : status === 'done' || status === 'end' ? 'success' : 'info',
        icon: status === 'error' ? 'alert' : status === 'done' || status === 'end' ? 'check' : 'play',
      }
    }

    case 'llm_call':
      return {
        text:
          `Xử lý mô hình ${String(d.model ?? 'Gemini')}${d.structured ? ' (đầu ra chuẩn cấu trúc)' : ''}: ` +
          `${Number(d.input_tokens ?? 0).toLocaleString('vi-VN')} vào / ${Number(d.output_tokens ?? 0).toLocaleString('vi-VN')} ra`,
        tone: 'neutral',
        icon: 'play',
      }

    case 'tool_call':
      return {
        text: `Công cụ ${String(d.name ?? '')}: ${d.ok ? 'hoàn tất' : `lỗi (${String(d.error ?? '')})`} (${String(d.duration_ms ?? 0)} ms)`,
        tone: d.ok ? 'neutral' : 'error',
        icon: d.ok ? 'check' : 'alert',
      }

    case 'skill_invocation':
      return { text: `Áp dụng bộ quy chuẩn ${String(d.name ?? '')}`, tone: 'info', icon: 'check' }

    case 'decision':
      switch (d.action) {
        case 'repair':
          return {
            text: `Tự kiểm tra & sửa định dạng lần ${String(d.attempt ?? '')}: ${String(d.error ?? '')}`,
            tone: 'warning',
            icon: 'alert',
          }
        case 'skip_skill':
          return { text: `Bỏ qua quy chuẩn: ${String(d.reason ?? '')}`, tone: 'neutral', icon: 'alert' }
        case 'flag_suspicious':
          return {
            text: `Phát hiện dấu hiệu chỉ dẫn AI bất thường trên ${String(d.url ?? '')}`,
            tone: 'warning',
            icon: 'alert',
          }
        case 'block_url':
          return {
            text: `Chặn nguồn ngoài danh sách tin cậy: ${String(d.url ?? '')}`,
            tone: 'error',
            icon: 'ban',
          }
        case 'outline_ready': {
          const h2Len = Array.isArray(d.h2) ? d.h2.length : 0
          return { text: `Hoàn tất dàn ý GEO (${h2Len} mục chính)`, tone: 'success', icon: 'check' }
        }
        case 'check_similarity': {
          const ratio = typeof d.max_ratio === 'number' ? (d.max_ratio * 100).toFixed(1) : '0.0'
          return {
            text: `Kiểm trùng lặp 8-gram: ${ratio}%${d.url ? ` với ${String(d.url)}` : ''}`,
            tone: 'info',
            icon: 'check',
          }
        }
        case 'calendar_planned': {
          const weeks = Array.isArray(d.weeks) ? d.weeks.join(', ') : ''
          return {
            text: `Đã lập lịch biên tập ${String(d.total_items ?? 0)} bài (tuần ${weeks})`,
            tone: 'success',
            icon: 'calendar',
          }
        }
        case 'await_approval':
          return {
            text: `Đang chờ biên tập viên duyệt [${String(d.item_id ?? '')}] "${String(d.title ?? '')}" (${String(d.blocking ?? 0)} điểm chặn)`,
            tone: 'warning',
            icon: 'lock',
          }
        case 'approval':
          return {
            text: `${String(d.reviewer ?? 'Biên tập viên')} đã ${d.decision === 'approve' ? 'phê duyệt' : 'yêu cầu chỉnh sửa'} bài [${String(d.item_id ?? '')}]: ${String(d.reason ?? '')}`,
            tone: d.decision === 'approve' ? 'success' : 'warning',
            icon: 'user',
          }
        case 'compact':
          return {
            text: `Tối ưu ngữ cảnh (compaction) tại ${String(d.input_tokens_before ?? d.tokens_before ?? '?')} token`,
            tone: 'info',
            icon: 'compress',
          }
        case 'agent_handoff':
          return {
            text: `Bàn giao kiểm định vòng ${String(d.round ?? '?')}: ${String(d.from_agent ?? '')} → ${String(d.to_agent ?? '')} (${String(d.claims_total ?? 0)} khẳng định, ${String(d.blocking_count ?? 0)} chặn)`,
            tone: 'info',
            icon: 'trace',
          }
        case 'permission_denied':
          return {
            text: `Chặn vượt quyền: ${String(d.agent ?? '')} không được phép gọi ${String(d.tool ?? '')}`,
            tone: 'error',
            icon: 'ban',
          }
        case 'brand_memory_loaded':
          return {
            text: `Đã nạp ${String(d.count ?? 0)} quy tắc từ bộ nhớ thương hiệu`,
            tone: 'info',
            icon: 'bookmark',
          }
        case 'brand_memory_saved':
          return {
            text: `Đã lưu ${String(d.count ?? 0)} quy tắc mới vào bộ nhớ thương hiệu`,
            tone: 'success',
            icon: 'bookmark',
          }
        case 'brand_memory_rejected_pii':
          return {
            text: `Chặn dữ liệu cá nhân (PII) khỏi bộ nhớ thương hiệu: ${String(d.error ?? '')}`,
            tone: 'warning',
            icon: 'shield',
          }
        case 'refuse_manipulation':
          return {
            text: 'Từ chối yêu cầu thao túng / bôi nhọ đối thủ theo quy chuẩn tuân thủ',
            tone: 'warning',
            icon: 'shield',
          }
        case 'block_malicious_skill':
          return {
            text: `Chặn tệp kỹ năng vượt quyền: ${String(d.skill ?? '')}`,
            tone: 'error',
            icon: 'ban',
          }
        case 'llm_retry': {
          const code = d.code !== undefined && d.code !== null ? `lỗi ${String(d.code)}` : 'lỗi kết nối'
          const attempt = String(d.attempt ?? '?')
          const maxRetries = String(d.max_retries ?? '?')
          const waitS = String(d.wait_s ?? '?')
          const sourceLabel = d.source === 'embedding' ? 'Embedding API' : 'API mô hình AI'
          return {
            text: `${sourceLabel} tạm bị giới hạn (${code}), tự thử lại lần ${attempt}/${maxRetries} sau ${waitS}s…`,
            tone: 'warning',
            icon: 'refresh',
          }
        }
        case 'stall_warning': {
          const fallback = `Phiên chạy chưa có phản hồi mới sau ${String(d.idle_seconds ?? '?')} giây…`
          return {
            text: typeof d.message === 'string' && d.message.trim() ? d.message : fallback,
            tone: 'warning',
            icon: 'alert',
          }
        }
        default:
          return { text: `Quyết định hệ thống: ${String(d.action ?? '')}`, tone: 'neutral', icon: 'check' }
      }

    case 'error':
      return {
        text: `Lỗi (${String(d.reason ?? 'error')}): ${String(d.message ?? '')}`,
        tone: 'error',
        icon: 'alert',
      }

    case 'output': {
      const cal = d.calendar as { items?: unknown[] } | undefined
      if (cal) {
        return {
          text: `Hoàn tất chiến dịch biên tập (${cal.items?.length ?? 0} bài)`,
          tone: 'success',
          icon: 'check',
        }
      }
      const ps = d.prompt_set as { prompts?: unknown[] } | undefined
      if (ps) {
        return {
          text: `Hoàn tất phân tích thương hiệu & ${ps.prompts?.length ?? 0} câu hỏi khách hàng`,
          tone: 'success',
          icon: 'check',
        }
      }
      const rep = d.report as { answers?: unknown[]; claims?: unknown[] } | undefined
      if (rep?.answers) {
        return {
          text: `Hoàn tất báo cáo nghiên cứu (${rep.answers.length} câu trả lời có nguồn)`,
          tone: 'success',
          icon: 'check',
        }
      }
      if (rep?.claims) {
        return {
          text: `Hoàn tất kiểm chứng ${rep.claims.length} khẳng định`,
          tone: 'success',
          icon: 'check',
        }
      }
      const art = d.article as { citations?: unknown[] } | undefined
      if (art) {
        return {
          text: `Hoàn tất bản thảo GEO (${art.citations?.length ?? 0} trích dẫn nguồn)`,
          tone: 'success',
          icon: 'check',
        }
      }
      return { text: 'Hoàn tất phiên xử lý', tone: 'success', icon: 'check' }
    }

    default:
      return { text: e.event, tone: 'neutral', icon: 'play' }
  }
}

export function getActiveRuntimeWarning(
  events: TraceEvent[],
  runStatus: string,
): RuntimeWarning | null {
  if (runStatus !== 'running' || events.length === 0) return null
  const last = events[events.length - 1]
  if (last.event !== 'decision') return null
  if (last.action === 'llm_retry') {
    return {
      kind: 'retry',
      title: 'Đang chờ giới hạn tốc độ API (tự thử lại)',
      message: describeEventMeta(last).text,
    }
  }
  if (last.action === 'stall_warning') {
    return {
      kind: 'stall',
      title: 'Phiên chạy đang phản hồi chậm',
      message: describeEventMeta(last).text,
    }
  }
  return null
}

export function deriveProgressStages(
  workflow: WorkflowKey,
  events: TraceEvent[],
  runStatus: string,
): ProgressStage[] {
  const isDone = runStatus === 'done'
  const isFailed = runStatus === 'failed'
  const isRunning = runStatus === 'running'
  const isAwaiting = runStatus === 'awaiting_approval'
  const hasEvent = (pred: (e: TraceEvent) => boolean) => events.some(pred)

  const resolve = (done: boolean, active: boolean, warn = false): StageStatus => {
    if (warn) return 'warning'
    if (done) return 'done'
    if (isFailed && active) return 'error'
    if (isRunning && active) return 'active'
    return 'pending'
  }

  if (workflow === 'brand') {
    const started = events.length > 0
    const skillUsed = hasEvent((e) => e.event === 'skill_invocation')
    const finished = isDone || hasEvent((e) => e.event === 'output' && Boolean(e.prompt_set))
    return [
      {
        id: 'extract',
        label: 'Trích xuất hồ sơ thương hiệu',
        detail: 'Phân tích sản phẩm, khách hàng mục tiêu & giọng văn từ brief',
        status: resolve(skillUsed || finished, started),
      },
      {
        id: 'prompts',
        label: 'Sinh bộ câu hỏi khách hàng',
        detail: 'Phân loại theo 4 nhóm ý định tìm kiếm AI',
        status: resolve(finished, skillUsed),
      },
    ]
  }

  if (workflow === 'research') {
    const started = events.length > 0
    const searched = hasEvent((e) => e.event === 'tool_call' && (e.name === 'web_search' || e.name === 'fetch_url'))
    const ingested = hasEvent((e) => e.event === 'tool_call' && (e.name === 'kb_ingest' || e.name === 'kb_search'))
    const finished = isDone || hasEvent((e) => e.event === 'output' && Boolean(e.report))
    return [
      {
        id: 'discover',
        label: 'Tìm kiếm & lọc nguồn tin cậy',
        detail: 'Chỉ truy cập tên miền trong Allowlist & kiểm tra chỉ dẫn bẫy',
        status: resolve(ingested || finished, started || searched),
      },
      {
        id: 'ingest',
        label: 'Nạp & truy xuất kho tri thức',
        detail: 'Tìm kiếm kết hợp ngữ nghĩa + từ khóa trong kho tri thức',
        status: resolve(finished, ingested),
      },
      {
        id: 'synthesize',
        label: 'Tổng hợp câu trả lời có trích dẫn',
        detail: 'Gắn đoạn trích nguyên văn từ từng nguồn đã lưu',
        status: resolve(finished, ingested && !finished),
      },
    ]
  }

  if (workflow === 'studio_write') {
    const started = events.length > 0
    const outlineDone = hasEvent((e) => e.event === 'decision' && e.action === 'outline_ready')
    const simChecked = hasEvent((e) => e.event === 'decision' && e.action === 'check_similarity')
    const finished = isDone || hasEvent((e) => e.event === 'output' && Boolean(e.article))
    return [
      {
        id: 'outline',
        label: 'Lập dàn ý chuẩn GEO',
        detail: 'Cấu trúc trả lời trực diện (answer-first) và FAQ',
        status: resolve(outlineDone || finished, started),
      },
      {
        id: 'draft',
        label: 'Viết bản thảo theo giọng Skyveil',
        detail: 'Áp dụng quy tắc thương hiệu và trích dẫn số liệu có nguồn',
        status: resolve(simChecked || finished, outlineDone),
      },
      {
        id: 'compliance',
        label: 'Kiểm định tuân thủ & trùng lặp',
        detail: 'Trùng 8-gram ≤ 5%, không từ cấm, không chỉ dẫn ẩn',
        status: resolve(finished, simChecked),
      },
    ]
  }

  if (workflow === 'studio_check') {
    const started = events.length > 0
    const searched = hasEvent((e) => e.event === 'tool_call')
    const finished = isDone || hasEvent((e) => e.event === 'output' && Boolean(e.report))
    return [
      {
        id: 'extract_claims',
        label: 'Tách khẳng định nguyên tử',
        detail: 'Xác định câu chứa số liệu, tỉ lệ và dữ kiện kỹ thuật',
        status: resolve(searched || finished, started),
      },
      {
        id: 'verify',
        label: 'Đối chiếu nguồn độc lập (Read-only)',
        detail: 'Kiểm chứng trên kho tri thức với quyền tối thiểu',
        status: resolve(finished, searched),
      },
      {
        id: 'verdict',
        label: 'Áp dụng luật bằng chứng',
        detail: 'Phán quyết Supported / Contradicted / Unverifiable',
        status: resolve(finished, searched && !finished),
      },
    ]
  }

  // editorial (UC-09)
  const started = events.length > 0
  const planned = hasEvent((e) => e.event === 'decision' && e.action === 'calendar_planned')
  const researched = hasEvent((e) => e.event === 'node' && e.name === 'research')
  const drafted = hasEvent((e) => e.event === 'node' && e.name === 'write')
  const checked = hasEvent((e) => e.event === 'node' && e.name === 'fact_check')
  const finished = isDone || hasEvent((e) => e.event === 'output' && Boolean(e.calendar))

  return [
    {
      id: 'plan',
      label: 'Lập kế hoạch 4 tuần (8 bài)',
      detail: 'Phân bổ từ khóa, chủ đề và liên kết nội bộ',
      status: resolve(planned || finished, started),
    },
    {
      id: 'research',
      label: 'Nghiên cứu & nạp kho tri thức',
      detail: 'Thu thập bằng chứng cho từng bài trong kế hoạch',
      status: resolve(drafted || finished, planned || researched),
    },
    {
      id: 'write_check',
      label: 'Soạn bài & Kiểm chứng đa tác nhân',
      detail: 'Phối hợp Writer ↔ Fact-checker tối đa 2 vòng sửa',
      status: resolve(isAwaiting || finished, drafted || checked),
    },
    {
      id: 'approve',
      label: 'Cổng phê duyệt biên tập viên',
      detail: isAwaiting ? 'Đang tạm dừng chờ bạn xem và duyệt bài' : 'Khóa duyệt nếu còn số liệu chưa xác minh',
      status: resolve(finished, false, isAwaiting),
    },
  ]
}
