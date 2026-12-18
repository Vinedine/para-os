// Tests for para-shared's live-page.js: which of its two sources a live page shows, and what its line says.
//
//     node --test tools/tests/test_live_page.mjs
//
// The script runs against a stand-in for claude.ai and the desktop app, with timers the test turns by hand. How a page
// draws the data is not run here.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const SOURCE = readFileSync(new URL('../../base/.claude/skills/para-shared/scripts/live-page.js', import.meta.url), 'utf8');
const settle = () => new Promise((r) => setTimeout(r, 100));  // unpacking the copy takes real time
const packed = async (data) => {
  const bytes = await new Response(new Blob([JSON.stringify(data)]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();
  return Buffer.from(bytes).toString('base64');
};

const pageData = new Function(SOURCE + '\nreturn pageData;')();

async function open({ access = 'granted', db = true, app = true, claude = true, file = null } = {}) {
  const timers = [], span = { textContent: '' }, button = {};
  const line = { hidden: true, querySelector: (q) => (q === 'span' ? span : button) };
  const page = { file, access, shown: null, reads: 0, line, button, text: () => (line.hidden ? '' : span.textContent) };
  let snapshot = null;
  const desktop = {
    permissions: { state: async () => page.access, request: async () => { page.access = 'granted'; }, manage: async () => { page.access = 'granted'; } },
    fs: { read: async () => { page.reads++; if (page.access !== 'granted') throw new Error('EPERM: no'); if (!page.file) throw new Error('ENOENT: none'); if (page.file === 'half') throw new Error('Unexpected end of JSON input'); return page.file; } },
  };
  const window = claude ? { claude: { use: async (what) => {
    if (what === 'desktop') return app ? desktop : null;
    return db ? { doc: (path) => { page.path = path; return { onSnapshot: (next) => { snapshot = next; } }; } } : null;
  } } } : {};
  const later = (fn, ms) => { const t = { fn, ms }; timers.push(t); return t; };
  const followPage = new Function('window', 'setTimeout', 'clearTimeout', SOURCE + '\nreturn followPage;')(
    window, later, (t) => { if (timers.includes(t)) timers.splice(timers.indexOf(t), 1); });
  followPage({ line, skill: '/a-skill', built: (d) => d.built,
    reader: (fs) => { let last = null; return async () => { const d = await fs.read(); if (d === last) return null; last = d; return d; }; },
    show: (data, here, copy) => { page.shown = { ...data, here, copy: copy && copy.built }; } });
  page.copy = async (data) => { snapshot({ exists: Boolean(data), metadata: { fromCache: false }, data: () => data }); await settle(); };
  page.arrive = async (data) => page.copy({ gz: await packed(data) });
  page.wait = async (ms) => { for (const t of timers.filter((x) => x.ms === ms)) { timers.splice(timers.indexOf(t), 1); t.fn(); } await settle(); };
  await settle();
  return page;
}

test('a browser shows the copy, and a newer one when it arrives, never an older one', async () => {
  const p = await open({ app: false });
  assert.equal(p.path, 'page/data');
  await p.arrive({ built: 5 }); assert.deepEqual(p.shown, { built: 5, here: false, copy: 5 });
  await p.arrive({ built: 7 }); assert.equal(p.shown.built, 7);
  await p.arrive({ built: 6 }); assert.equal(p.shown.built, 7);
  assert.equal(p.text(), '');
});

test('the app shows the newer of the files and the copy, and hands over the copy with the files', async () => {
  const p = await open({ file: { built: 10 } });
  assert.deepEqual(p.shown, { built: 10, here: true, copy: null });
  await p.arrive({ built: 8 }); assert.deepEqual(p.shown, { built: 10, here: true, copy: 8 });
  await p.arrive({ built: 12 }); assert.deepEqual(p.shown, { built: 12, here: false, copy: 12 });
  p.file = { built: 13 }; await p.wait(5000); assert.deepEqual(p.shown, { built: 13, here: true, copy: 12 });
});

test('a message about the copy leaves once any data is shown', async () => {
  const p = await open({ access: 'prompt', file: { built: 10 } });
  await p.copy(null);
  assert.equal(p.button.textContent, 'Follow this computer');
  p.button.onclick(); await settle();
  assert.equal(p.shown.built, 10); assert.equal(p.text(), '');
});

test('the line says why there is no data', async () => {
  const none = await open({ app: false }); await none.copy(null);
  assert.equal(none.text(), 'No data yet: the next run of /a-skill brings it.');
  const slow = await open({ app: false }); await slow.wait(10000);
  assert.match(slow.text(), /not arrived yet/);
  const bad = await open({ app: false }); await bad.copy({ gz: 'AAAA' });
  assert.match(bad.text(), /could not be read/);
  assert.match((await open({ app: false, db: false })).text(), /Sign in to claude\.ai/);
  assert.match((await open({ claude: false })).text(), /on claude\.ai and in its installed app/);
});

test('a half-written file keeps what is shown and is read again', async () => {
  const p = await open({ file: { built: 10 } });
  p.file = 'half'; await p.wait(5000); assert.equal(p.shown.built, 10); assert.equal(p.text(), '');
  p.file = { built: 11 }; await p.wait(5000); assert.equal(p.shown.built, 11);
});

test('files that are gone bring the copy back, and files that return are read again', async () => {
  const file = { built: 10 }, p = await open({ file });
  await p.arrive({ built: 8 });
  p.file = null; await p.wait(5000);
  assert.deepEqual(p.shown, { built: 8, here: false, copy: 8 });
  assert.match(p.text(), /so this is the last run's copy/);
  p.file = file; await p.wait(5000); assert.equal(p.shown.built, 10); assert.equal(p.text(), '');
});

test('a local page is read for the vault it was asked for, and another vault\'s file is no file', () => {
  const page = '<script id="data" type="application/json">{"name": "Home \\u003cb>", "tasks": []}</script>';
  assert.deepEqual(pageData(page, 'Home <b>'), { name: 'Home <b>', tasks: [] });
  assert.throws(() => pageData(page, 'Work'), /^Error: ENOENT/);
});

test('access taken away asks again, and access refused offers the permissions', async () => {
  const p = await open({ file: { built: 10 } });
  p.access = 'prompt'; await p.wait(5000); assert.equal(p.button.textContent, 'Follow this computer');
  assert.equal((await open({ access: 'denied' })).button.textContent, 'Change permissions');
});
