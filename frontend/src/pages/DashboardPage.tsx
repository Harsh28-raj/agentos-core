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
    <div className="h-full w-full text-neutral-900 dark:text-white font-mono">
      <div className="grid grid-cols-1 lg:grid-cols-10 gap-4 lg:h-full">
        <div className="lg:col-span-7 flex flex-col h-[75vh] min-h-[420px] lg:h-full lg:min-h-0">
          <ChatPanel threadId={threadId} onNewThread={startNewThread} onActivity={refresh} />
        </div>
        <div className="lg:col-span-3 flex flex-col gap-4 lg:min-h-0">
          <div className="max-h-[50vh] lg:max-h-none lg:flex-[1.3] lg:min-h-0 flex flex-col">
            <ToolStatus />
          </div>
          <div className="max-h-[40vh] lg:max-h-none lg:flex-1 lg:min-h-0 flex flex-col">
            <TaskBoard logs={logs} error={error} />
          </div>
          <div className="max-h-[40vh] lg:max-h-none lg:flex-1 lg:min-h-0 flex flex-col">
            <MemoryViewer logs={logs} error={error} />
          </div>
        </div>
      </div>
    </div>
  )
}
