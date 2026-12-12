import { useState } from 'react'
import type { ReactNode } from 'react'
import {
  BookIcon,
  BrandIcon,
  BrandMark,
  ChartIcon,
  ChevronLeftIcon,
  ClipboardCheckIcon,
  HistoryIcon,
  HomeIcon,
  LockIcon,
  MenuIcon,
  PenIcon,
  SettingsIcon,
} from '../Icons'
import { getNavItem, NAV_GROUP_LABELS, NAV_ITEMS } from '../lib/navigation'
import type { NavGroup, PageId, WorkflowKey } from '../lib/navigation'
import { useWorkspace } from '../state/workspaceContext'

const NAV_ICONS: Record<PageId, ReactNode> = {
  overview: <HomeIcon />,
  brand: <BrandIcon />,
  research: <BookIcon />,
  studio: <PenIcon />,
  editorial: <ClipboardCheckIcon />,
  activity: <HistoryIcon />,
  quality: <ChartIcon />,
  settings: <SettingsIcon />,
}

const PAGE_WORKFLOWS: Partial<Record<PageId, WorkflowKey[]>> = {
  brand: ['brand'],
  research: ['research'],
  studio: ['studio_write', 'studio_check'],
  editorial: ['editorial'],
}

const GROUPS: NavGroup[] = ['workspace', 'monitor', 'system']

export function AppShell({ children }: { children: ReactNode }) {
  const {
    page,
    navigate,
    showUcBadges,
    setShowUcBadges,
    pendingApprovalCount,
    streams,
  } = useWorkspace()
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)

  const currentNav = getNavItem(page)

  // Determine overall live status for the topbar pill
  const allStreams = Object.entries(streams) as Array<[WorkflowKey, (typeof streams)[WorkflowKey]]>
  const runningEntry = allStreams.find(([, s]) => s.status === 'running')
  const awaitingEntry = allStreams.find(([, s]) => s.status === 'awaiting_approval')

  function handleSelectPage(next: PageId) {
    navigate(next)
    setMobileOpen(false)
  }

  return (
    <div
      className={`shell${collapsed ? ' shell--collapsed' : ''}${mobileOpen ? ' shell--mobile-open' : ''}`}
    >
      <a className="skip" href="#main">
        Chuyển tới nội dung chính
      </a>

      <div
        className="sidebar-backdrop"
        aria-hidden="true"
        onClick={() => setMobileOpen(false)}
      />

      <aside className="sidebar" aria-label="Điều hướng ứng dụng Skyveil Studio">
        <div className="sidebar__head">
          <a
            href="#overview"
            className="brand-lockup"
            onClick={(e) => {
              e.preventDefault()
              handleSelectPage('overview')
            }}
          >
            <BrandMark />
            <div className="brand-lockup__text">
              <div className="brand-lockup__name">
                Skyveil <span>Studio</span>
              </div>
              <div className="brand-lockup__tag">Nội dung GEO có căn cứ</div>
            </div>
          </a>
          <button
            type="button"
            className="sidebar__collapse-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng'}
            title={collapsed ? 'Mở rộng' : 'Thu gọn'}
          >
            <ChevronLeftIcon />
          </button>
        </div>

        <nav className="sidebar__nav">
          {GROUPS.map((group) => {
            const items = NAV_ITEMS.filter((item) => item.group === group)
            return (
              <div key={group} className="sidebar__group">
                <div className="sidebar__group-label">{NAV_GROUP_LABELS[group]}</div>
                {items.map((item) => {
                  const isActive = page === item.id
                  const wfKeys = PAGE_WORKFLOWS[item.id] ?? []
                  const isRunningHere = wfKeys.some((k) => streams[k].status === 'running')
                  const badgeCount = item.id === 'editorial' ? pendingApprovalCount : 0
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className="sidebar__item"
                      aria-current={isActive ? 'page' : undefined}
                      title={collapsed ? item.label : undefined}
                      onClick={() => handleSelectPage(item.id)}
                    >
                      {NAV_ICONS[item.id]}
                      <span className="sidebar__item-label">{item.label}</span>
                      {isRunningHere && (
                        <span
                          className="sidebar__dot"
                          title="Đang xử lý tác vụ"
                          aria-label="Đang xử lý"
                        />
                      )}
                      {badgeCount > 0 && (
                        <span
                          className="sidebar__badge"
                          title={`${badgeCount} phiên đang chờ duyệt`}
                        >
                          {badgeCount}
                        </span>
                      )}
                    </button>
                  )
                })}
              </div>
            )
          })}
        </nav>

        <div className="sidebar__footer">
          <label className="uc-toggle" title="Hiện mã UC-01..UC-09 và mảng K1..K8 phục vụ trình diễn">
            <span>Hiện ánh xạ UC</span>
            <input
              type="checkbox"
              checked={showUcBadges}
              onChange={(e) => setShowUcBadges(e.target.checked)}
            />
          </label>
        </div>
      </aside>

      <div className="shell__body">
        <header className="topbar">
          <div className="topbar__left">
            <button
              type="button"
              className="mobile-menu-btn"
              onClick={() => setMobileOpen((o) => !o)}
              aria-label="Mở menu điều hướng"
            >
              <MenuIcon />
            </button>
            <nav className="breadcrumb" aria-label="Vị trí hiện tại">
              <span className="breadcrumb__brand">Skyveil</span>
              <span className="breadcrumb__sep" aria-hidden="true">
                /
              </span>
              <span className="breadcrumb__current">{currentNav.breadcrumb}</span>
            </nav>
          </div>

          <div className="topbar__right">
            {runningEntry ? (
              <div className="run-pill run-pill--running" role="status" aria-live="polite">
                <span className="status-dot status-dot--running" aria-hidden="true" />
                <span>Đang xử lý</span>
                {runningEntry[1].runId && (
                  <code className="num">{runningEntry[1].runId.slice(0, 8)}</code>
                )}
              </div>
            ) : awaitingEntry || pendingApprovalCount > 0 ? (
              <button
                type="button"
                className="run-pill run-pill--awaiting_approval"
                style={{ cursor: 'pointer' }}
                onClick={() => navigate('editorial', { subTab: 'approvals' })}
              >
                <LockIcon width={13} height={13} />
                <span>
                  {pendingApprovalCount > 0
                    ? `${pendingApprovalCount} bài chờ duyệt`
                    : 'Đang chờ duyệt'}
                </span>
              </button>
            ) : (
              <div className="run-pill" role="status">
                <span className="status-dot" aria-hidden="true" />
                <span>Sẵn sàng</span>
              </div>
            )}
          </div>
        </header>

        <main id="main" className="app-main">
          {children}
        </main>
      </div>
    </div>
  )
}
