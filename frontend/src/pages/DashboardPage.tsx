import { useCallback, useEffect, useState } from 'react'
import { PanelLeft, X } from 'lucide-react'
import { ChatPanel } from '../components/dashboard/ChatPanel'
import { ThreadSidebar } from '../components/dashboard/ThreadSidebar'
import { ToolStatus } from '../components/dashboard/ToolStatus'
import { TaskBoard } from '../components/dashboard/TaskBoard'
import { MemoryViewer } from '../components/dashboard/MemoryViewer'
import { btn } from '../components/common/ui'
import { useAuth } from '../hooks/useAuth'
import { useThreadLogs, useThreads, useUsage } from '../hooks/useDashboardData'
import { chatService } from '../services/chatService'

const threadStorageKey = (userId: string) => `agentos_thread_${userId}`

function newThreadId() {
  return `t_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
}

export default function DashboardPage() {
  const { user } = useAuth()
  const storageKey = threadStorageKey(user?.id ?? 'anonymous')
  const [threadId, setThreadId] = useState(() => localStorage.getItem(storageKey) || newThreadId())
  const [refreshKey, setRefreshKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const { logs, error } = useThreadLogs(threadId, refreshKey)
  const { threads, loaded, setThreads } = useThreads(refreshKey)
  const usage = useUsage(refreshKey)

  const openThread = useCallback(
    (id: string) => {
      localStorage.setItem(storageKey, id)
      setThreadId(id)
      setDrawerOpen(false)
    },
    [storageKey],
  )

  const startNewThread = useCallback(() => openThread(newThreadId()), [openThread])
  const refresh = useCallback(() => setRefreshKey((k) => k + 1), [])

  const renameThread = useCallback(
    async (id: string, title: string) => {
      try {
        const res = await chatService.renameThread(id, title)
        setThreads((list) => list.map((t) => (t.thread_id === id ? { ...t, title: res.title } : t)))
      } catch (err) {
        window.alert(err instanceof Error ? err.message : 'Could not rename the conversation')
      }
    },
    [setThreads],
  )

  const deleteThread = useCallback(
    async (id: string) => {
      const name = threads.find((t) => t.thread_id === id)?.title ?? 'this conversation'
      if (!window.confirm(`Delete "${name}"? This cannot be undone.`)) return
      try {
        await chatService.clear(id)
        setThreads((list) => list.filter((t) => t.thread_id !== id))
        if (id === threadId) startNewThread()
        refresh()
      } catch (err) {
        window.alert(err instanceof Error ? err.message : 'Could not delete the conversation')
      }
    },
    [threads, threadId, startNewThread, refresh, setThreads],
  )

  // Close the mobile drawer with Escape
  useEffect(() => {
    if (!drawerOpen) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setDrawerOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [drawerOpen])

  const sidebar = (
    <ThreadSidebar
      threads={threads}
      loaded={loaded}
      activeId={threadId}
      busy={busy}
      onSelect={openThread}
      onNew={startNewThread}
      onRename={renameThread}
      onDelete={deleteThread}
    />
  )

  return (
    // Desktop: three columns that fill the shell, every panel scrolls inside itself.
    // Smaller screens: conversations open in a drawer and the tool panels stack below the chat.
    <div className="h-full w-full">
      <div className="flex flex-col gap-4 lg:h-full lg:flex-row">
        <aside className="hidden w-64 shrink-0 overflow-hidden rounded-xl border border-line bg-surface shadow-sm lg:block xl:w-72">
          {sidebar}
        </aside>

        <div className="flex h-[78vh] min-h-[480px] min-w-0 flex-1 flex-col lg:h-full lg:min-h-0">
          <ChatPanel
            threadId={threadId}
            onNewThread={startNewThread}
            onActivity={refresh}
            onBusyChange={setBusy}
            usage={usage}
            leading={
              <button className={`${btn.icon} lg:hidden`} onClick={() => setDrawerOpen(true)} aria-label="Show conversations">
                <PanelLeft size={18} />
              </button>
            }
          />
        </div>

        <aside className="flex shrink-0 flex-col gap-4 lg:min-h-0 lg:w-72 xl:w-80" aria-label="Tools and activity">
          <div className="flex max-h-[60vh] flex-col lg:max-h-none lg:min-h-0 lg:flex-[1.4]">
            <ToolStatus />
          </div>
          <div className="flex max-h-[40vh] flex-col lg:max-h-none lg:min-h-0 lg:flex-1">
            <TaskBoard logs={logs} error={error} />
          </div>
          <div className="flex max-h-[40vh] flex-col lg:max-h-none lg:min-h-0 lg:flex-1">
            <MemoryViewer logs={logs} error={error} />
          </div>
        </aside>
      </div>

      {drawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Conversations">
          <button className="absolute inset-0 bg-black/40" onClick={() => setDrawerOpen(false)} aria-label="Close conversations" />
          <div className="absolute inset-y-0 left-0 flex w-[85%] max-w-xs flex-col border-r border-line bg-surface shadow-xl animate-fade-up">
            <div className="flex items-center justify-between border-b border-line px-4 py-3">
              <span className="font-display text-sm font-bold text-fg">Conversations</span>
              <button className={btn.icon} onClick={() => setDrawerOpen(false)} aria-label="Close conversations">
                <X size={18} />
              </button>
            </div>
            <div className="min-h-0 flex-1">{sidebar}</div>
          </div>
        </div>
      )}
    </div>
  )
}
