import '@testing-library/jest-dom/vitest'

import { cleanup } from '@testing-library/react'
import { MotionGlobalConfig } from 'motion/react'
import { afterEach } from 'vitest'

import { mockMatchMedia } from './matchMedia'

afterEach(cleanup)

mockMatchMedia(false)

// jsdom has no element scrolling; the chat list scrolls itself to the newest message.
Element.prototype.scrollTo = function scrollTo() {}

// Animations finish instantly in unit tests (exit transitions would otherwise keep old panels mounted).
MotionGlobalConfig.skipAnimations = true
