import { useEffect, useState } from 'react'
import { Lightbulb, Loader2, PartyPopper } from 'lucide-react'
import { chatService } from '../../services/chatService'
import type { UsagePeriod, WasteSummary } from '../../types'
import { fmtUsd } from './format'

const MAX_SHOWN = 5

/** "Where you could save": waste insights from GET /usage/waste (vision §3.5 Level 2). Amounts are upper bounds,
 *  so they're always phrased as "up to". Text uses text tokens only; no chart. Loads on its own so a slow or failed
 *  request never blocks the spending numbers above it. */
export default function WasteCard({ period }: { period: UsagePeriod }) {
  const [data, setData] = useState<WasteSummary | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    chatService
      .usageWaste(period)
      .then((d) => !cancelled && (setData(d), setError('')))
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : 'Could not load savings tips'))
    return () => {
      cancelled = true
    }
  }, [period])

  return (
    <section aria-labelledby="waste-title" className="rounded-xl border border-line bg-surface p-4 shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="waste-title" className="flex items-center gap-2 font-display text-sm font-bold text-fg">
          <Lightbulb size={15} className="text-fg-subtle" aria-hidden="true" /> Where you could save
        </h3>
        {data && data.wasted_usd > 0 && (
          <p className="text-sm text-fg-muted">
            up to <span className="font-semibold text-fg">{fmtUsd(data.wasted_usd)}</span> of {fmtUsd(data.spent_usd)}
            {' '}({Math.round(data.share * 100)}%)
          </p>
        )}
      </div>

      {error && <p role="alert" className="mt-3 text-sm text-fg-muted">{error}</p>}
      {!data && !error && (
        <p className="mt-3 flex items-center gap-2 text-sm text-fg-muted" role="status">
          <Loader2 size={14} className="animate-spin" aria-hidden="true" /> Looking for savings…
        </p>
      )}

      {data && data.insights.length === 0 && (
        <p className="mt-3 flex items-center gap-2 text-sm text-fg-muted">
          <PartyPopper size={15} className="text-accent-text" aria-hidden="true" />
          Nothing to flag in this period: no oversized sessions, unused caches or big models on small jobs.
        </p>
      )}

      {data && data.insights.length > 0 && (
        <>
          <ol className="mt-3 divide-y divide-line">
            {data.insights.slice(0, MAX_SHOWN).map((i, idx, shown) => (
              <li key={`${i.detector}-${i.scope}`} className="py-3 first:pt-0">
                <div className="flex items-start justify-between gap-3">
                  <p className="text-sm font-semibold text-fg">{i.title}</p>
                  <p className="shrink-0 font-mono text-sm text-fg-muted">up to {fmtUsd(i.wasted_usd)}</p>
                </div>
                <p className="mt-0.5 text-xs text-fg-muted">{i.evidence}</p>
                {/* The same fix applies to every finding of a kind: show it once, under the first */}
                {shown.findIndex((x) => x.detector === i.detector) === idx && (
                  <p className="mt-1.5 text-xs text-fg">
                    <span className="font-semibold text-accent-text">Fix: </span>
                    {i.fix}
                  </p>
                )}
              </li>
            ))}
          </ol>
          {(data.insights.length > MAX_SHOWN || data.more > 0) && (
            <p className="mt-1 text-xs text-fg-subtle">
              + {data.insights.length - MAX_SHOWN + data.more} smaller findings
            </p>
          )}
          {data.note && <p className="mt-2 text-xs text-fg-subtle">{data.note}</p>}
        </>
      )}
    </section>
  )
}
