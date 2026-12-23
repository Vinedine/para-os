// The para-close-status mod, run by tools/check.py with `claude plugin test` from a copy of
// the mod, so base/ ships only what a vault receives. Each hook here stands for the engine.

import { expect, mock, test } from 'claude-code/testing'

const BAND = {
  plugin: 'para-close-status',
  component: 'AbovePrompt',
  props: { hasSurvey: false, isWorking: false, maxRows: 10, bodyColumns: 300, scroll: { offset: 0, bodyRows: 10 }, view: {} },
} as const

const VAULT = 'C:/vault'
const START = Date.UTC(2026, 10, 2, 9, 0)

function card(level: string, signals: Record<string, string>) {
  const s: Record<string, { level: string }> = {}
  for (const [k, v] of Object.entries(signals)) s[k] = { level: v }
  return JSON.stringify({ health: { level, signals: s } })
}

// The world beneath the mod: a vault folder, its triage/, git or not, and the scan.
function world(on: any, opts: { git: string | null; prefix?: string; triage: number; folders?: Record<string, string[]>; scan: string | null }) {
  const clock = mock.clock(on, { now: START + 60000 })
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('session.cwd', () => ({ value: VAULT }))
  on('session.usage', () => ({ value: { startedAt: START } }))
  on('tool.register', () => ({ value: {} }))
  on('tool.call', () => ({ result: {} }))
  on('turn.complete', (_: any, e: any) => ({ text: e.text }))
  on('fs.list', (_: any, e: any) => {
    const entry = (name: string, kind: string) => ({ name, kind, path: `${e.path}/${name}` })
    const folder = Object.entries(opts.folders ?? {}).find(([name]) => e.path.replace(/\\/g, '/').endsWith(`/triage/${name}`))
    if (folder) return { value: folder[1].map((name) => entry(name, 'file')) }
    const items = Array.from({ length: opts.triage }, (_, i) => entry(`item ${i}.md`, 'file'))
    return { value: [...items, ...Object.keys(opts.folders ?? {}).map((name) => entry(name, 'dir'))] }
  })
  const runs: string[][] = []
  on('process.run', (_: any, e: any) => {
    runs.push(e.argv)
    const out = (stdout: string, exitCode = 0) => ({ value: { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } })
    if (e.argv[0] === 'git' && e.argv[1] === 'rev-parse') return out(`${opts.prefix ?? ''}\n`)
    if (e.argv[0] === 'git') return opts.git === null ? out('', 128) : out(opts.git)
    return opts.scan === null ? out('', 1) : out(opts.scan)
  })
  return { clock, runs }
}

async function band($: any) {
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  const t = await ui.find({ type: 'Text', text: /^(Not yet|Can close)/ })
  await ui.unmount()
  return t?.text
}

test('a vault without git: no files text, triage, health with its flags', async ($, on) => {
  const { clock, runs } = world(on, { git: null, triage: 22, scan: card('watch', { last_edit: 'ok', triage: 'ok', deep_clean: 'watch', template: 'ok', waits: 'ok', auto_triage: 'watch' }) })
  await $.session.start({ cwd: VAULT, surface: 'desktop', isInteractive: true } as any)
  await clock.advance(5)
  // The scan is the daily brief's own, found beside the mod in its skills folder.
  expect(runs.some((a) => a[0] === 'py' && (a[2] ?? '').endsWith('/para-daily-brief/scripts/brief_scan.py') && a.includes('--vault'))).toBe(true)
  expect(await band($)).toBe('Not yet · open 1m · 22 in triage · health watch (deep clean) · Claude: waiting for a reply')
})

test('a git vault: this session\'s uncommitted edit shows, and clears the verdict only when gone', async ($, on) => {
  const w = { git: ' M notes.md\0?? other.md\0', triage: 0, scan: card('ok', { last_edit: 'ok', triage: 'ok', deep_clean: 'ok', template: 'ok', waits: 'ok' }) }
  const { clock } = world(on, w)
  await $.session.start({ cwd: VAULT, surface: 'desktop', isInteractive: true } as any)
  await clock.advance(5)
  await $.turn.complete({ answer: 'Done.\n\nClose: ready', text: 'Done.\n\nClose: ready', reason: 'end_turn' } as any)
  expect(await band($)).toBe('Can close · open 1m · health ok · Claude: ready')
  await $.tool.call({ tool: 'Edit', file_path: `${VAULT}/notes.md`, old_string: 'a', new_string: 'b' } as any)
  expect(await band($)).toBe('Not yet · 1 edited, not committed · open 1m · health ok · Claude: ready')
})

test('a question right before Close: ready keeps the band at not yet; one answered or quoted in the reply does not', async ($, on) => {
  const { clock } = world(on, { git: '', triage: 0, scan: card('ok', { last_edit: 'ok', triage: 'ok', deep_clean: 'ok', template: 'ok', waits: 'ok' }) })
  await $.session.start({ cwd: VAULT, surface: 'desktop', isInteractive: true } as any)
  await clock.advance(5)
  const reply = async (answer: string) => {
    await $.turn.complete({ answer, text: answer, reason: 'end_turn' } as any)
    return band($)
  }
  const open = 'Not yet · open 1m · health ok · Claude: not yet: a question is open'
  const ready = 'Can close · open 1m · health ok · Claude: ready'
  expect(await reply('Drafted.\n\nShall I send it?\n\nClose: ready')).toBe(open)
  expect(await reply('Drafted.\n\n**Shall I send it?**\n\n**Close: ready**')).toBe(open)
  expect(await reply('Is it sent (yes, or not yet)?\r\n\r\nClose: ready')).toBe(open)
  expect(await reply('Shall I send it?\n\n---\n\nClose: ready')).toBe(open)
  expect(await reply('Why did it fail? The path was wrong.\n\nFixed.\n\nClose: ready')).toBe(ready)
  expect(await reply('Saved:\n\n```\nCould you confirm the date?\n```\n\nClose: ready')).toBe(ready)
  expect(await reply('Saved:\n\n> Could you confirm the date?\n\nClose: ready')).toBe(ready)
  expect(await reply('The draft ends "Could you confirm the date?"\n\nClose: ready')).toBe(ready)
})

test('a vault below its repo root: git names paths from the root, and the edit still shows', async ($, on) => {
  const w = { git: ' M vault/notes.md\0 M elsewhere.md\0', prefix: 'vault/', triage: 0, scan: card('ok', { last_edit: 'ok', triage: 'ok', deep_clean: 'ok', template: 'ok', waits: 'ok' }) }
  const { clock } = world(on, w)
  await $.session.start({ cwd: VAULT, surface: 'desktop', isInteractive: true } as any)
  await clock.advance(5)
  await $.turn.complete({ answer: 'Close: ready', text: 'Close: ready', reason: 'end_turn' } as any)
  await $.tool.call({ tool: 'Edit', file_path: `${VAULT}/notes.md`, old_string: 'a', new_string: 'b' } as any)
  expect(await band($)).toBe('Not yet · 1 edited, not committed · open 1m · health ok · Claude: ready')
})

test('a folder in triage counts as one item, unless it holds only a system file', async ($, on) => {
  const { clock } = world(on, { git: null, triage: 1, folders: { scans: ['a.pdf', 'b.pdf'], empty: ['desktop.ini'] }, scan: card('ok', { last_edit: 'ok', triage: 'ok', deep_clean: 'ok', template: 'ok', waits: 'ok' }) })
  await $.session.start({ cwd: VAULT, surface: 'desktop', isInteractive: true } as any)
  await clock.advance(5)
  expect(await band($)).toContain('2 in triage')
})

test('a scan that fails reads unknown, never healthy', async ($, on) => {
  const { clock } = world(on, { git: '', triage: 3, scan: null })
  await $.session.start({ cwd: VAULT, surface: 'desktop', isInteractive: true } as any)
  await clock.advance(5)
  await $.turn.complete({ answer: 'Working on it.\nClose: not yet, the draft is only in chat', text: '', reason: 'end_turn' } as any)
  expect(await band($)).toBe('Not yet · open 1m · 3 in triage · health unknown (scan failed) · Claude: not yet: the draft is only in chat')
})
