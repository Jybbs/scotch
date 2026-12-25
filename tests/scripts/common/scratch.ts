import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { onTestFinished } from 'vitest'

/**
 * Makes a folder under the system's temporary folder whose name opens on
 * `prefix`, removing it once the test finishes.
 */
export const scratchOf = async (prefix: string) => {
  const folder = await mkdtemp(join(tmpdir(), prefix))
  onTestFinished(() => rm(folder, { force: true, recursive: true }))
  return folder
}
