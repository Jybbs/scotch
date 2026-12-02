import { disableAutoUnmount } from '@vue/test-utils'
import { afterAll }           from 'vitest'

/** Turns auto-unmount off after each file, since `@vue/test-utils` throws on turning it on while it is already on and a shared worker runs several files in one module registry. */
afterAll(disableAutoUnmount)
