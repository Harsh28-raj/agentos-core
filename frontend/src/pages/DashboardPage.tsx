import { useCallback, useState } from 'react'
import { ChatPanel } from '../components/dashboard/ChatPanel'
import { ToolStatus } from '../components/dashboard/ToolStatus'
import { TaskBoard } from '../components/dashboard/TaskBoard'
import { MemoryViewer } from '../components/dashboard/MemoryViewer'
import { useAuth } from '../hooks/useAuth'
import { useThreadLogs } from '../hooks/useDashboardData'

const threadStorageKey = (userId: string) => `agentos_thread_${userId}`

function newThreadId() {
  return `t_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
}

export default function DashboardPage() {
  const { user } = useAuth()
  const storageKey = threadStorageKey(user?.id ?? 'anonymous')
  const [threadId, setThreadId] = useState(() => localStorage.getItem(storageKey) || 'default')
  const [refreshKey, setRefreshKey] = useState(0)
  const { logs, error } = useThreadLogs(threadId, refreshKey)

  const startNewThread = useCallback(() => {
    const id = newThreadId()
    localStorage.setItem(storageKey, id)
    setThreadId(id)
  }, [storageKey])

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), [])

  return (
    // Desktop: fills the shell exactly, every panel scrolls inside itself. Mobile: panels stack.
    <div className="h-full w-full">
      <div className="grid grid-cols-1 gap-4 lg:h-full lg:grid-cols-12">
        <div className="flex h-[78vh] min-h-[480px] flex-col lg:col-span-8 lg:h-full lg:min-h-0 xl:col-span-9">
          <ChatPanel threadId={threadId} onNewThread={startNewThread} onActivity={refresh} />
        </div>
        <aside className="flex flex-col gap-4 lg:col-span-4 lg:min-h-0 xl:col-span-3" aria-label="Tools and activity">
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
    </div>
  )
}
