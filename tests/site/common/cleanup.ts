import { afterEach } from 'vitest'

/** Clears each case's motion choice and the page state it leaves for the next case in the file. */
afterEach(() => {
  if (typeof document === 'undefined') return
  delete document.documentElement.dataset.motion
  sessionStorage.clear()
  localStorage.clear()
})
