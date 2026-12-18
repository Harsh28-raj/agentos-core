import { useQuery } from '@tanstack/react-query'
import { useCallback, useLayoutEffect } from 'react'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'
import { chooseRadial, hideRadial, type RadialTarget } from '../../lib/tauri'
import { useDarkTheme } from '../../theme/useDarkTheme'
import { extensionKeys } from '../extensions/queries'
import { RadialMenu } from './RadialMenu'
import { primaryRadialSlices, radialSlices, type SlicePanel } from './slices'

/** The window is hidden most of the time: no polling, the list is re-read when the menu takes focus. */
const EXTENSIONS_STALE_MS = 60_000

/** Root of the radial menu window (SPEC-P6.1): a transparent page with the ring centred in it. */
export function RadialRoot({ panels }: { panels: readonly SlicePanel[] }) {
  useDarkTheme()
  const { client } = useApi()
  const extensions = useQuery({
    queryKey: extensionKeys.list,
    queryFn: () => requireClient(client).extensions.list(),
    enabled: Boolean(client),
    staleTime: EXTENSIONS_STALE_MS,
  })
  const slices = primaryRadialSlices(panels)
  const alternateSlices = radialSlices(panels, extensions.data?.extensions)

  useLayoutEffect(() => {
    document.documentElement.classList.add('floating-window')
    return () => document.documentElement.classList.remove('floating-window')
  }, [])

  const choose = useCallback((target: RadialTarget) => void chooseRadial(target), [])
  const close = useCallback(() => void hideRadial(), [])
  return (
    <div className="flex h-full items-center justify-center">
      <RadialMenu slices={slices} alternateSlices={alternateSlices} onChoose={choose} onOpenMain={() => choose({ panel: 'home' })} onClose={close} />
    </div>
  )
}
