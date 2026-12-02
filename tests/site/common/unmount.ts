import { disableAutoUnmount } from '@vue/test-utils'
import { afterAll }           from 'vitest'

/** Turns auto-unmount off after each file, since `@vue/test-utils` lets a module registry turn it on only once and a shared worker runs several files in one registry. */
afterAll(disableAutoUnmount)
