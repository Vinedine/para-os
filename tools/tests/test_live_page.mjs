// Tests for para-shared's live-page.js: which of its two sources a live page shows, what its line says, the logo's tile and the install offer.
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

const { pageData, logoBox } = new Function(SOURCE + '\nreturn { pageData, logoBox };')();

async function open({ access = 'granted', db = true, app = true, claude = true, file = null, follows = true } = {}) {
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
    follows, reader: (fs) => { let last = null; return async () => { const d = await fs.read(); if (d === last) return null; last = d; return d; }; },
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

test('a page last built where no file is kept asks for no access, and an app that has it follows on', async () => {
  const on = await open({ follows: false, file: { built: 10 } }); assert.deepEqual(on.shown, { built: 10, here: true, copy: null });
  const p = await open({ follows: false, access: 'prompt' });
  await p.arrive({ built: 5 }); assert.deepEqual(p.shown, { built: 5, here: false, copy: 5 });
  await p.wait(3000); await p.wait(5000);
  assert.equal(p.text(), ''); assert.equal(p.reads, 0);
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

// ------------------------------------------------------------------------------------------- the logo and the install

// a picture from rows of letters: a space is clear, the rest is the colour under that letter
const COLOURS = { ' ': [0, 0, 0, 0], k: [20, 20, 20, 255], w: [255, 255, 255, 255], b: [246, 243, 238, 255], g: [0, 120, 60, 255] };
const boxOf = (...rows) => logoBox(Uint8ClampedArray.from(rows.flatMap((r) => [...r].flatMap((c) => COLOURS[c]))), rows[0].length, rows.length);

test('a logo is trimmed to what it draws, and set on white or on its own ground', () => {
  assert.deepEqual(boxOf('      ', '  k   ', '  kk  ', '      '), { x: 2, y: 1, w: 2, h: 2, ground: '#fff', pad: true });
  assert.deepEqual(boxOf('bbbbb', 'bbkbb', 'bkbbb', 'bbbbb'), { x: 1, y: 1, w: 2, h: 2, ground: 'rgb(246,243,238)', pad: true });
});

test('a near-white logo is set on a dark ground', () => {
  assert.equal(boxOf('    ', ' w  ', '  w ', '    ').ground, '#20242b');
});

test('a badge fills the icon to its edges, and a picture with no ground of its own is left whole', () => {
  assert.deepEqual(boxOf('    ', ' gg ', ' gg ', '    '), { x: 1, y: 1, w: 2, h: 2, ground: null, pad: false });
  assert.deepEqual(boxOf('kg', 'wb'), { x: 0, y: 0, w: 2, h: 2, ground: '#fff', pad: false });
  assert.deepEqual(boxOf('  ', '  '), { x: 0, y: 0, w: 2, h: 2, ground: '#fff', pad: false });
});

async function offer({ state = 'available', answer = 'installed', app = true, fs = false, computer = true, later = null, follows = true } = {}) {
  const part = () => ({ hidden: false, textContent: '' });
  const parts = { span: part(), '.do': part(), '.later': part() }, kept = { 'paraos-install-later': later };
  const box = { hidden: true, querySelector: (q) => parts[q] }, page = { box, parts, kept, asked: 0 };
  const desktop = { ...(fs && { fs: {} }), install: { state: async () => state, request: async () => { page.asked++; if (answer === 'throws') throw new Error('EPERM: no click'); return answer; } } };
  const window = { claude: { use: async () => (app ? desktop : null) }, matchMedia: () => ({ matches: computer }) };
  const storage = { getItem: (k) => kept[k], setItem: (k, v) => { kept[k] = v; } };
  await new Function('window', 'localStorage', SOURCE + '\nreturn offerInstall;')(window, storage)(box, follows);
  return page;
}

test('the install is offered with a button where Claude can do it', async () => {
  const p = await offer();
  assert.equal(p.box.hidden, false); assert.equal(p.parts['.do'].hidden, false);
  await p.parts['.do'].onclick();
  assert.equal(p.asked, 1); assert.equal(p.parts['.do'].hidden, true); assert.match(p.parts.span.textContent, /Follow this computer/);
});

test('the offer says that the app follows files only where it does', async () => {
  for (const follows of [true, false]) {
    const p = await offer({ follows }), said = [p.parts.span.textContent];
    await p.parts['.do'].onclick(); said.push(p.parts.span.textContent);
    said.push((await offer({ follows, state: 'unavailable' })).parts.span.textContent);
    for (const text of said) assert.equal(/follow/i.test(text), follows, text);
  }
});

test('a no keeps the button, and an install that cannot be done from here says where', async () => {
  const no = await offer({ answer: 'cancelled' }); await no.parts['.do'].onclick();
  assert.equal(no.parts['.do'].hidden, false); assert.equal(no.box.hidden, false);
  for (const answer of ['failed', 'unavailable', 'throws']) {
    const p = await offer({ answer }); await p.parts['.do'].onclick();
    assert.equal(p.parts['.do'].hidden, true); assert.match(p.parts.span.textContent, /in this page's menu/);
  }
});

test('a browser on a computer says where to install it, with no button', async () => {
  const p = await offer({ state: 'unavailable' });
  assert.equal(p.box.hidden, false); assert.equal(p.parts['.do'].hidden, true); assert.match(p.parts.span.textContent, /Claude desktop app/);
});

test('nothing is offered once installed, in the app, on a phone, or where no app can be had', async () => {
  for (const how of [{ state: 'installed' }, { state: 'unavailable', fs: true }, { state: 'unavailable', computer: false }, { app: false }])
    assert.equal((await offer(how)).box.hidden, true);
});

test('Not now hides the offer for two weeks', async () => {
  const p = await offer(); p.parts['.later'].onclick();
  assert.equal(p.box.hidden, true);
  assert.equal((await offer({ later: p.kept['paraos-install-later'] })).box.hidden, true);
  assert.equal((await offer({ later: Date.now() - 15 * 864e5 })).box.hidden, false);
});

async function brand(src, { app = true, broken = false, size = [400, 100] } = {}) {
  const page = { style: {}, icon: null, failed: false };
  const root = { style: { setProperty: (k, v) => { page.style[k] = v; } }, dataset: {} };
  // a drawing far wider than it is high, every other pixel of it clear
  const pixels = (w, h) => {
    const px = new Uint8ClampedArray(w * h * 4);
    for (let y = h / 4; y < h * 3 / 4; y++) for (let x = 2 + y % 2; x < w - 2; x += 2) px.set([20, 20, 20, 255], (y * w + x) * 4);
    return px;
  };
  const context = { getImageData: (x, y, w, h) => { if (!(w > 0 && h > 0)) throw new Error("empty"); return { data: pixels(w, h) }; } };
  for (const f of ['drawImage', 'beginPath', 'roundRect', 'clip', 'fillRect']) context[f] = () => {};
  const document = { documentElement: root, createElement: () => ({ getContext: () => context, toDataURL() { return `${this.width}x${this.height}`; } }) };
  class Image { naturalWidth = size[0]; naturalHeight = size[1]; async decode() { if (broken) throw new Error('not a picture'); } }
  const window = { claude: { use: async () => (app ? { app: { dock: { setIcon: async (u) => { page.icon = u; } } } } : { install: {} }) } };
  await new Function('window', 'document', 'Image', SOURCE + '\nreturn showLogo;')(window, document, Image)(src).catch(() => { page.failed = true; });
  return { ...page, shown: 'logo' in root.dataset };
}

test('a wide logo stands wide beside the title, and square as the app\'s icon', async () => {
  assert.deepEqual(await brand('data:x'), { style: { '--logo': 'url("856x256")', '--logo-ratio': 856 / 256 }, icon: '256x256', failed: false, shown: true });
});

test('outside the app no icon is set, and with no logo or one that cannot be drawn the page is as it was', async () => {
  assert.equal((await brand('data:x', { app: false })).icon, null);
  assert.deepEqual(await brand(null), { style: {}, icon: null, failed: false, shown: false });
  assert.deepEqual(await brand('data:x', { broken: true }), { style: {}, icon: null, failed: true, shown: false });
});

test('an svg that a browser gives no size of its own is drawn all the same', async () => {
  const p = await brand('data:x', { size: [0, 0] });
  assert.equal(p.failed, false); assert.equal(p.shown, true); assert.equal(p.icon, '256x256');
});
