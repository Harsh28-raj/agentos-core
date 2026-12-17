import type { AppNotification } from 'api-client'
import { X } from 'lucide-react'

import { cx, ui } from '../../components/ui'
import { useMarkRead, useUnreadNotifications } from './queries'

/** At most this many toasts at once; the rest wait until these are read. */
const SHOWN = 3

/** Important ones first, so a routine notice never hides one; newest first within each (the API's order). */
function toastOrder(items: readonly AppNotification[]): AppNotification[] {
  return items.toSorted((a, b) => Number(b.priority === 'high') - Number(a.priority === 'high'))
}

interface Props {
  onOpen: (panelId: string) => void
}

/** Unread in-app notifications as toasts (SPEC-P5.3). Open marks read and shows the linked panel; × marks read. */
export function NotificationToasts({ onOpen }: Props) {
  const { data } = useUnreadNotifications()
  const markRead = useMarkRead()
  const shown = toastOrder(data?.notifications ?? []).slice(0, SHOWN)
  if (shown.length === 0) return null
  const open = (item: AppNotification) => {
    markRead.mutate(item.id)
    if (item.link) onOpen(item.link)
  }
  return (
    <section aria-label="Notifications" aria-live="polite" className="fixed bottom-4 right-4 z-40 flex w-80 flex-col gap-2">
      {shown.map((item) => (
        <article key={item.id}
                 className={cx('rounded-lg border bg-surface p-3 shadow-lg', item.priority === 'high' ? 'border-accent' : 'border-line')}>
          <div className="flex items-start gap-2">
            <h2 className="min-w-0 flex-1 text-sm font-semibold text-fg">
              {item.priority === 'high' && <span className="mr-1 text-accent">Important ·</span>}
              {item.title}
            </h2>
            <button type="button" className="cursor-pointer text-fg-muted hover:text-fg" aria-label={`Dismiss ${item.title}`}
                    onClick={() => markRead.mutate(item.id)}>
              <X size={14} aria-hidden />
            </button>
          </div>
          <p className="mt-1 line-clamp-2 text-xs text-fg-muted">{item.body}</p>
          {item.link && (
            <button type="button" className={cx(ui.button, ui.secondary, 'mt-2')} onClick={() => open(item)}>
              Open
            </button>
          )}
        </article>
      ))}
    </section>
  )
}
