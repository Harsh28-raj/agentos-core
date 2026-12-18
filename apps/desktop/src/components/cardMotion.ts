/* The entrance shared by destination cards (SPEC-P1.10d): WorkspacePage drives the `hidden` → `shown` labels and
   every glass card, stat tile and hero header rises into place in a short stagger. */
import type { Variants } from 'motion/react'

const EASE_OUT = [0.2, 0, 0, 1] as const
const ARRIVE_S = 0.38
const ARRIVE_PX = 14
/** Cards inside a card (the hero's stat tiles) follow it in one by one. */
const INNER_STAGGER_S = 0.05
const INNER_DELAY_S = 0.1
const PAGE_STAGGER_S = 0.055

export const PAGE_VARIANTS: Variants = {
  hidden: {},
  shown: { transition: { staggerChildren: PAGE_STAGGER_S } },
}

export const CARD_VARIANTS: Variants = {
  hidden: { opacity: 0, y: ARRIVE_PX },
  shown: {
    opacity: 1,
    y: 0,
    transition: { duration: ARRIVE_S, ease: EASE_OUT, staggerChildren: INNER_STAGGER_S, delayChildren: INNER_DELAY_S },
  },
}
