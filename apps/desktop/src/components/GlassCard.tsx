/* The glass surface of destination pages (SPEC-P1.10d): Home's masked neon edge, a brighter edge on hover and a
   short rise when the page staggers its cards in (see WorkspacePage). Outside a WorkspacePage it renders still. */
import { type HTMLMotionProps, motion } from 'motion/react'

import { CARD_VARIANTS } from './cardMotion'
import { cx } from './ui'

export function GlassCard({ className, ...props }: HTMLMotionProps<'section'>) {
  return <motion.section variants={CARD_VARIANTS} className={cx('glass-panel glass-card', className)} {...props} />
}
