// @vitest-environment happy-dom
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import disk from '../../../../../docs/.vitepress/lib/rendered/disk.json' with { type: 'json' }
import rendered from '../../../../../docs/.vitepress/lib/rendered/commands.json' with { type: 'json' }

import { Commands } from '../../../../../docs/.vitepress/theme/components/data/commands.ts'
import { pressed } from '../../../common/keys.ts'

/**
 * Lists the text of each mark the grid draws, row by row.
 */
const MARKS = rendered.commands.flatMap(({ noun, verb }) => {
  const name = `scotch ${verb} ${noun}`
  return rendered.files.flatMap((file) =>
    [
      ...[file.writer].filter((writer) => writer === name).map(() => 'writes'),
      ...file.readers.filter((reader) => reader === name).map(() => 'reads')
    ].map((kind) => `${name} ${kind} ${file.path.replace('.cache/data/', '')}`)
  )
})

/**
 * Reads the label of each reading beneath the grid.
 */
function readings(grid: ReturnType<typeof mount>): string[] {
  return grid.findAll('dl dt').map((label) => label.text())
}

describe('Commands', () => {
  it('draws a row per command under its verb and a mark where it writes or reads a file', () => {
    const grid = mount(Commands)
    expect(grid.findAll('tbody th[scope="row"]')).toHaveLength(rendered.commands.length)
    expect(grid.findAll('td[data-kind="writes"]')).toHaveLength(rendered.files.length)
    expect(grid.findAll('td[data-kind="reads"]')).toHaveLength(rendered.files.reduce((total, file) => total + file.readers.length, 0))
    expect(grid.findAll('td[data-kind] span').map((mark) => mark.text())).toEqual(MARKS)
    const folders = [...new Set(rendered.files.map(({ path }) => /^\.cache\/data\/(\w+\/)/u.exec(path)![1]!))]
    expect(grid.findAll('thead th[scope=colgroup]').map((folder) => folder.text())).toEqual(
      folders.map((folder) => `${folder}${disk[folder as keyof typeof disk]}`)
    )
  })

  it('lights the rows a verb tab picks and moves between the tabs by the arrow keys', async () => {
    const grid = mount(Commands, { attachTo: document.body })
    const tabs = grid.findAll('[role="tab"]')
    await tabs[3]!.trigger('click')
    expect(grid.findAll('tbody[data-in]')).toHaveLength(1)
    const label = tabs[3]!.text().toLowerCase()
    const verb = rendered.commands.find((each) => label.includes(each.verb))!.verb
    expect(grid.find('dl dd').text()).toBe(String(rendered.commands.filter((each) => each.verb === verb).length))
    expect(await pressed(tabs[3]!.element, 'ArrowRight')).toBe(true)
    expect(document.activeElement?.textContent).toContain('show')
    expect(await pressed(tabs[4]!.element, 'a')).toBe(false)
    grid.unmount()
  })

  it.each([
    { aim: 'thead th[scope=col]', read: ['File', 'Written by', 'Read by', 'Folder'] },
    { aim: 'td[data-kind]', read: ['Command', 'File', 'Does', 'Folder'] },
    { aim: 'tbody th[scope="row"]', read: ['Command', 'Writes', 'Reads', 'Touches'] }
  ])('reads out what $aim names while the pointer rests on it', async ({ aim, read }) => {
    const grid = mount(Commands)
    await grid.get(aim).trigger('pointerenter')
    expect(readings(grid)).toEqual(read)
    expect(grid.findAll('[data-on]').length).toBeGreaterThan(0)
    await grid.get(aim).trigger('pointerleave')
    expect(readings(grid)).toEqual(['Commands', 'Writes', 'Reads', 'Touches'])
  })

  it('reads out the header the focus rests on until it leaves', async () => {
    const grid = mount(Commands)
    await grid.get('thead th[scope=col]').trigger('focus')
    expect(readings(grid)).toEqual(['File', 'Written by', 'Read by', 'Folder'])
    await grid.get('thead th[scope=col]').trigger('blur')
    expect(readings(grid)).toEqual(['Commands', 'Writes', 'Reads', 'Touches'])
  })
})
