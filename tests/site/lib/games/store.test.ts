import { describe, expect, it, vi } from 'vitest'

import { loadReader }                     from '../../../../docs/.vitepress/lib/games/readers.ts'
import { Published }                      from '../../../../docs/.vitepress/lib/games/store.ts'
import { EXAMPLES }                       from '../../../../docs/.vitepress/lib/viewer/examples.ts'
import { ORIGIN, bucket, module, viewer } from '../../common/store.ts'

const read = await loadReader(module)

/**
 * Reads the one game `text` carries.
 */
function only(text: string): ReturnType<typeof read>[number] {
  const [game] = read(text)
  return game!
}

describe('Published matching a game', () => {
  it('matches the Viewer’s example game as the command line matches it', async () => {
    const { span, stored, submitted } = EXAMPLES.match
    const store                       = await Published.open(ORIGIN, bucket().fetch)
    const matches                     = await store.matches(only(viewer))
    const match                       = matches.match(0)
    expect(matches.ties).toEqual([{ headers: match.stored?.headers }])
    expect(match.span).toEqual(span)
    expect(match.ties).toBe(0)
    expect(match.submitted).toMatchObject({ moves: submitted.moves, placements: submitted.placements })
    expect(match.stored).toMatchObject({ moves: stored?.moves, placements: stored?.placements })
    expect(match.stored?.headers).toMatchObject({ Black: 'Sosonko, Gennadi', White: 'Kasparov, Gary' })
  })

  it('reads the head, then only the pieces a lookup reaches, and reads no piece twice', async () => {
    const { fetch, requests } = bucket()
    const store               = await Published.open(ORIGIN, fetch)
    await store.matches(only(viewer))
    const first = requests.length
    await store.matches(only(viewer))
    expect(requests.slice(0, 2)).toEqual([
      `${ORIGIN}/manifest.json`, `${ORIGIN}/474151645cdb4cc7.bin bytes=0-299`
    ])
    expect(first).toBeGreaterThan(2)
    expect(requests).toHaveLength(first)
  })

  it('gives each stored game tied on the longest run a match of its own', async () => {
    const start   = { length: 1, offset: 0, start: 0 }
    const store   = await Published.open(ORIGIN, bucket().fetch)
    const matches = await store.matches(only('[White "A"]\n\n*\n'))
    const tied    = matches.ties.map((_, place) => matches.match(place))
    expect(tied.map(match => match.ties)).toEqual([2, 2, 2])
    expect(tied.map(match => match.span)).toEqual([start, start, start])
    expect(tied.map(match => match.stored?.headers)).toEqual(matches.ties.map(({ headers }) => headers))
    expect(new Set(matches.ties.map(({ headers }) => headers.Date)).size).toBe(3)
  })

  it('gives one match holding no stored game where none shares a position', async () => {
    const store = await Published.open(ORIGIN, bucket().fetch)
    const game  = only('[FEN "4k3/8/8/8/8/8/8/4K2R w K - 0 1"]\n[SetUp "1"]\n\n1. Kf1 *\n')
    const alone = { headers: game.tags, moves: ['Kf1'], placements: game.placements }
    const matches = await store.matches(game)
    expect([matches.ties, matches.match(0)]).toEqual([[], { span: null, stored: null, submitted: alone, ties: 0 }])
  })
})

describe('Published as it opens', () => {
  it.each([
    {
      name    : 'a manifest it cannot find',
      origin  : `${ORIGIN}/elsewhere`,
      problem : 'The store’s manifest answered 404',
      status  : 206
    },
    {
      name    : 'a whole file for a range',
      origin  : ORIGIN,
      problem : 'The store answered 200 to a range request',
      status  : 200
    }
  ])('refuses $name', async ({ origin, problem, status }) => {
    await expect(Published.open(origin, bucket(status).fetch)).rejects.toThrow(problem)
  })
})

/**
 * Changes only the inflated block, keeping the real head, ranges and binary game piece.
 */
function damaged(fault: string) {
  const original = Response.prototype.arrayBuffer
  return vi.spyOn(Response.prototype, 'arrayBuffer').mockImplementation(async function (this: Response) {
    const bytes = await original.call(this)
    if (this.status === 206) return bytes
    const view = new DataView(bytes)
    const end = 4 + view.getUint32(0, true)
    if (fault === 'short block') return bytes.slice(0, 3)
    if (fault === 'zero length' || fault === 'oversized') {
      view.setUint32(0, fault === 'oversized' ? bytes.byteLength : 0, true)
      return bytes
    }
    if (fault === 'invalid UTF-8') {
      new Uint8Array(bytes)[end + 4] = 255
      return bytes
    }
    const good = { Result: '*' }
    const broken: Record<string, unknown> = {
      'array record'     : [good, good, []],
      'missing record'   : [good, good],
      'missing tags'     : [good, good, {}],
      'non-array'        : good,
      'non-string value' : [good, good, { ...good, White: 7 }],
      'null record'      : [good, good, null]
    }
    const text = fault === 'malformed JSON' ? '[' : JSON.stringify(broken[fault])
    return new Blob([bytes.slice(0, end), text]).arrayBuffer()
  })
}

/**
 * Adds the range metadata a server may expose to the browser.
 */
function visible(fetch: typeof globalThis.fetch): typeof globalThis.fetch {
  return async (input, init) => {
    const response = await fetch(input, init)
    const range    = new Headers(init?.headers).get('Range')
    if (range) response.headers.set('Content-Range', `${range.replace('=', ' ')}/*`)
    return response
  }
}

describe('Published validating responses', () => {
  const store = '474151645cdb4cc7.bin'

  it.each([
    null, {}, { store }, { head: 300 },
    ...['../other.bin', '/outside', '1234.bin', 'AAAAAAAAAAAAAAAA.bin', `${store}?x`]
      .map(name => ({ head: 300, store: name })),
    ...[0, -1, 1, 3.5, '300', 2 ** 32, Number.MAX_SAFE_INTEGER + 1].map(head => ({ head, store }))
  ])('refuses %j before fetching a head', async manifest => {
    const { fetch } = bucket()
    vi.mocked(fetch).mockResolvedValueOnce(Response.json(manifest))
    await expect(Published.open(ORIGIN, fetch)).rejects.toThrow('Invalid store manifest')
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it.each([
    [299, 'bytes 0-299/2150'], [301, 'bytes 0-299/2150'], [300, 'bytes 1-300/2150'], [300, 'bytes 0-298/2150'],
    [300, 'bytes 0-299/299'], [300, 'invalid']
  ] as const)('rejects a 206 with %i bytes and Content-Range %s', async (length, range) => {
    const { fetch } = bucket()
    const response = new Response(new Uint8Array(length), { status: 206 })
    response.headers.set('Content-Range', range)
    vi.mocked(fetch).mockResolvedValueOnce(Response.json({ head: 300, store })).mockResolvedValueOnce(response)
    await expect(Published.open(ORIGIN, fetch)).rejects.toThrow(/range/iu)
  })
})

describe('Published sharing and retrying reads', () => {
  it('coalesces concurrent opens and reads with visible ranges', async () => {
    const { fetch, requests } = bucket()
    const ranged = visible(fetch)
    const [first, second] = await Promise.all([Published.open(ORIGIN, ranged), Published.open(ORIGIN, ranged)])
    expect(first).toBe(second)
    const answers = await Promise.all([first.matches(only(viewer)), second.matches(only(viewer))])
    expect(answers[0].match(0).stored?.headers).toEqual(answers[1].match(0).stored?.headers)
    expect(requests).toEqual([...new Set(requests)])
  })

  it('retries a rejected shared piece on the same store', async () => {
    const { fetch } = bucket()
    const published = await Published.open(ORIGIN, fetch)
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 206 }))
    const both = await Promise.allSettled([published.matches(only(viewer)), published.matches(only(viewer))])
    expect(both.map(answer => answer.status)).toEqual(['rejected', 'rejected'])
    expect((await published.matches(only(viewer))).match(0).stored?.headers.White).toBe('Kasparov, Gary')
  })

  it.each([
    'short block', 'zero length', 'oversized', 'invalid UTF-8', 'malformed JSON', 'non-array',
    'missing record', 'null record', 'array record', 'non-string value', 'missing tags'
  ])('never caches a game piece with %s and permits retry', async fault => {
    const { fetch, requests } = bucket()
    const published = await Published.open(ORIGIN, fetch)
    using decode = damaged(fault)
    await expect(published.matches(only(viewer))).rejects.toThrow(/piece|tags|utf-8|json/iu)
    decode.mockRestore()
    const failed = requests.at(-1)
    const answer = await published.matches(only(viewer))
    expect(requests.at(-1)).toBe(failed)
    expect(requests.filter(request => request === failed)).toHaveLength(2)
    expect(answer.match(0).stored?.headers.White).toBe('Kasparov, Gary')
  })
})
