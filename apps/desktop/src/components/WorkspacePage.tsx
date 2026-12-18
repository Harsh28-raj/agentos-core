/* The frame of every destination page (SPEC-P1.10d): one column whose glass cards arrive in a short stagger, like
   Home's. With reduced motion the cards are simply there. */
import { motion, useReducedMotion } from 'motion/react'
import type { ReactNode } from 'react'

import { PAGE_VARIANTS } from './cardMotion'
import { cx } from './ui'

interface WorkspacePageProps {
  /** Extra layout classes, e.g. a container query or the chat grid. */
  readonly className?: string
  readonly children: ReactNode
}

export function WorkspacePage({ className, children }: WorkspacePageProps) {
  const reducedMotion = useReducedMotion()
  return (
    <motion.div className={cx('workspace-page', className)} variants={PAGE_VARIANTS}
                initial={reducedMotion ? false : 'hidden'} animate="shown">
      {children}
    </motion.div>
  )
}
