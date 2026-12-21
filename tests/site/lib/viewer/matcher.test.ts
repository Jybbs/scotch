import { describe, expect, it, vi } from 'vitest'

import { Store }                          from '../../../../docs/.vitepress/lib/games/crate/scotch.js'
import { loadReader }                     from '../../../../docs/.vitepress/lib/games/readers.ts'
import { Matcher }                        from '../../../../docs/.vitepress/lib/viewer/matcher.ts'
import { ORIGIN, bucket, module, viewer } from '../../common/store.ts'

vi.mock(import('../../../../docs/.vitepress/lib/games/readers.ts'), async original => {
  const readers = await original()
  return { ...readers, loadReader: vi.fn<typeof readers.loadReader>(readers.loadReader) }
})

describe('Matcher', () => {
  it('matches the game a text carries, opening the store once across submissions', async () => {
    const { fetch, requests } = bucket()
    const matcher             = new Matcher({ fetch, module, origin: ORIGIN })
    const first               = await matcher.submit('viewer.pgn', viewer)
    await matcher.submit('viewer.pgn', viewer)
    expect(first.matches?.match(0).stored?.headers.White).toBe('Kasparov, Gary')
    expect(first.matches?.match(0).submitted.moves.slice(0, 3)).toEqual(['Nf3', 'Nf6', 'c4'])
    expect(requests.filter(request => request.endsWith('manifest.json'))).toHaveLength(1)
  })

  it.each([
    ['a text holding no game', '', 'Found no game in the pasted game'],
    [
      'a text holding several games',
      '1. e4 *\n\n[White "A"]\n\n1. d4 *',
      'Found several games in the pasted game, so paste one game'
    ],
    [
      'an illegal move',
      '1. e4 e5 2. Ke3 *',
      'Found problems in the game in the pasted game:\n'
      + 'illegal san: \'Ke3\' in rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2'
    ],
    [
      'a variant other than standard chess',
      '[Variant "Atomic"]\n\n1. e4 *',
      'Found problems in the game in the pasted game:\nunsupported variant: Atomic'
    ]
  ])('reports %s as the command line reports it', async (_, text, problem) => {
    const matcher = new Matcher({ fetch: bucket().fetch, module, origin: ORIGIN })
    expect(await matcher.submit('the pasted game', text)).toEqual({ problem })
  })

})

describe('Matcher losing what it reads from', () => {
  it('reports a store request failing with a value other than an error by that value', async () => {
    const { fetch } = bucket()
    vi.mocked(fetch).mockRejectedValueOnce('offline')
    expect(await new Matcher({ fetch, module, origin: ORIGIN }).submit('viewer.pgn', viewer))
      .toEqual({ problem: 'Cannot reach the store: offline' })
  })

  it('reports a store it cannot reach, then opens it again on the next submission', async () => {
    const { fetch } = bucket()
    const matcher   = new Matcher({ fetch, module, origin: ORIGIN })
    vi.mocked(fetch).mockRejectedValueOnce(new TypeError('Failed to fetch'))
    expect(await matcher.submit('viewer.pgn', viewer)).toEqual({ problem: 'Cannot reach the store: Failed to fetch' })
    expect((await matcher.submit('viewer.pgn', viewer)).matches?.ties).toHaveLength(1)
  })

  it('reads the manifest again when the store disappears after the head request', async () => {
    using disposed = vi.spyOn(Store.prototype, Symbol.dispose)
    const source  = bucket()
    const fetch   = vi.fn<typeof globalThis.fetch>()
      .mockImplementation(source.fetch)
      .mockImplementationOnce(source.fetch)
      .mockImplementationOnce(source.fetch)
      .mockResolvedValueOnce(new Response(null, { status: 404 }))
    const matcher = new Matcher({ fetch, module, origin: ORIGIN })
    const failed  = await Promise.all([matcher.submit('viewer.pgn', viewer), matcher.submit('viewer.pgn', viewer)])
    expect(failed.every(answer => answer.problem?.includes('404'))).toBe(true)
    expect(disposed).toHaveBeenCalledTimes(1)
    expect((await matcher.submit('viewer.pgn', viewer)).matches?.match(0).stored?.headers.White)
      .toBe('Kasparov, Gary')
    expect(source.requests.filter(request => request.endsWith('manifest.json'))).toHaveLength(2)
  })

  it('reports a reader it cannot load, then loads it again on the next submission', async () => {
    const matcher = new Matcher({ fetch: bucket().fetch, module, origin: ORIGIN })
    vi.mocked(loadReader).mockRejectedValueOnce(new TypeError('Failed to fetch'))
    expect(await matcher.submit('viewer.pgn', viewer)).toEqual({ problem: 'Cannot load the reader: Failed to fetch' })
    expect((await matcher.submit('viewer.pgn', viewer)).matches?.ties).toHaveLength(1)
  })

  it('reports a game whose text the reader throws on', async () => {
    const matcher = new Matcher({ fetch: bucket().fetch, module, origin: ORIGIN })
    vi.mocked(loadReader).mockResolvedValueOnce(() => {
      throw new WebAssembly.RuntimeError('unreachable')
    })
    expect(await matcher.submit('viewer.pgn', viewer)).toEqual({ problem: 'Cannot read viewer.pgn: unreachable' })
  })
})

describe('Matcher sharing an open store', () => {
  it.each([
    ['one matcher', 0], ['two matchers', 1]
  ] as const)('preserves lazy moves across a concurrent failure with %s', async (_, index) => {
    const source   = bucket()
    const options  = { fetch: source.fetch, module, origin: ORIGIN }
    const matchers = [new Matcher(options), new Matcher(options)] as const
    using best     = vi.spyOn(Store.prototype, 'best').mockImplementationOnce(() => { throw new Error('lost') })
    const answers  = await Promise.all([matchers[0].submit('one', viewer), matchers[index].submit('two', viewer)])
    expect(answers.filter(answer => answer.problem?.includes('lost'))).toHaveLength(1)
    expect(answers.find(answer => answer.matches)?.matches?.match(0).stored?.headers.White).toBe('Kasparov, Gary')
    expect(source.requests.filter(request => request.endsWith('manifest.json'))).toHaveLength(1)
    expect(best).toHaveBeenCalled()
  })
})
