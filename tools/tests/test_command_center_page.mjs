// Tests for the Command Center page's own drawing: the card a clicked part of the map opens, the list of what ran by itself, and its dark colours.
//
//     node --test tools/tests/test_command_center_page.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const PAGE = readFileSync(new URL('../../multi-vault/para-command-center/scripts/command-center.html', import.meta.url), 'utf8');
const SOURCE = PAGE.match(/^function renderPanel\([\s\S]*?^}$/m)[0];
const make = (tag, cls, text) => ({ tag, text, kids: [], append(...kids) { this.kids.push(...kids); }, replaceChildren() { this.kids = []; } });
const renderPanel = new Function('make', 'parseDetail', 'HUB_ID', SOURCE + '\nreturn renderPanel;')(make, () => ({}), '');
const texts = (node, tag) => node.kids.flatMap((k) => [...(k.tag === tag ? [k.text] : []), ...texts(k, tag)]);

test('every row of a mailbox card says where its threads went', () => {
  const flow = (kind, dest, count) => ({ address: 'A@x.test', kind, dest, count });
  const panel = make('div');
  renderPanel(panel, { id: 'box:a@x.test', kind: 'mailbox', label: 'Mail', ref: 'a@x.test' }, { nb: new Map([['box:a@x.test', []]]), byId: new Map(),
    flows: [flow('vault', 'alpha', 4), flow('unrouted', '', 5), flow('excluded', '', 12), { ...flow('vault', 'omega', 9), address: 'b@x.test' }] });
  assert.deepEqual(texts(panel, 'li'), ['Excluded: 12', 'No vault: 5', 'alpha: 4']);
});

test('what ran by itself says what was done, with a key for each kind of it', () => {
  const EXECUTOR = readFileSync(new URL('../../base/.claude/skills/para-triage/scripts/auto_execute.py', import.meta.url), 'utf8');
  const APPROVAL = readFileSync(new URL('../../base/.claude/skills/para-triage/references/approval.md', import.meta.url), 'utf8');
  const actions = ['File it', 'Update existing', 'Add action', ...new Set(APPROVAL.match(/(Delete|Dismiss) \([a-z ]+\)/g))];
  for (const name of actions.slice(0, 3)) assert.ok(EXECUTOR.includes(`"${name}"`), name);
  const row = (action, more) => ({ date: '2026-03-10', time: '08:00', vault: 'alpha', item: 'a.md', action, reason: '', filed: '', kept: '', lines: [], undone: false, prompt: '', ...more });
  const data = [...actions.map((a) => row(a)), row('Dismiss (noise)'), row('Delete (duplicate)', { kept: 'areas/x/a.md', undone: true }), row('Something new'),
    row('File it', { lines: [{ page: 'p.md', text: 'One', action: 'Add action' }, { page: 'p.md', text: 'Two', action: 'Add action' }] })];
  let draw;
  new Function('make', 'dash', 'copyButton', 'dayFmt', 'asDay', PAGE.match(/^const DID = [\s\S]*?^}\);$/m)[0])(
    make, { draw: (_, fn) => { draw = fn; }, data: () => ({ status: 'ok', data }) }, () => make('button'), String, String);
  const box = make('div');
  draw(box);
  const flat = (n) => (typeof n === 'string' ? n : (n.text || '') + (n.kids || []).map(flat).join(''));
  const [key, , list] = box.kids;
  const label = (li) => li.kids[1].kids[0].text;
  const labels = list.kids.map(label);
  assert.equal(new Set(labels.slice(0, actions.length)).size, actions.length);
  assert.ok(!labels.slice(0, actions.length).some((l) => actions.includes(l)), labels.join(', '));
  assert.deepEqual(labels.slice(-3), ['Undone (removed as a duplicate)', 'Something new', 'Filed']);
  assert.match(flat(list.kids.at(-3)), /Kept: areas\/x\/a\.md/);
  assert.deepEqual(key.kids.map((li) => li.kids[0].text).sort(), labels.slice(0, actions.length).sort());
  assert.match(key.kids.map(flat).join('\n'), /^Removed as noise \(2\): .+$/m);
  assert.match(key.kids.map(flat).join('\n'), /^Removed as a duplicate \(1\): .+$/m);
  assert.match(key.kids.map(flat).join('\n'), /^Action added \(2\): .+$/m, 'an action a filed item added counts, once per item');
});

test('in dark mode the browser draws its own parts dark too, the scrollbars among them', () => {
  for (const guard of [':root:not([data-theme="light"])', ':root[data-theme="dark"]']) {
    assert.match(PAGE.split(guard + '{')[1].split('}')[0], /(^|;)color-scheme:dark(;|$)/, guard);
  }
});
