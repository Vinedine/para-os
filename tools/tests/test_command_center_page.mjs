// Tests for the Command Center page's own drawing: the card a clicked part of the map opens, and its dark colours.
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

test('in dark mode the browser draws its own parts dark too, the scrollbars among them', () => {
  for (const guard of [':root:not([data-theme="light"])', ':root[data-theme="dark"]']) {
    assert.match(PAGE.split(guard + '{')[1].split('}')[0], /(^|;)color-scheme:dark(;|$)/, guard);
  }
});
