// The live half of a published page (para-shared/pages.md); `fill_page` in paraos_pages.py puts it into the page.
// The page shows the copy the last run wrote to the artifact's database. Installed as an app on the computer that
// holds the vaults, it follows the files there instead: it reads those files only, and writes nothing.
//   line                     where its messages go: an element holding a span and a button
//   skill                    the skill whose run brings the data
//   built(data)              when the data was built, in ms
//   reader(fs)               a function resolving to the files' data, or to null while nothing moved since its last call
//   follows                  whether to ask for access to those files; an app that has it reads them either way
//   show(data, here, copy)   draws it: `here` when it came from the files, `copy` the last run's data, or null
const followPage = ({line, skill, built, reader, follows, show}) => {
  const EVERY = 5000;
  let files = null, copy = null;
  // one line for both sources, each clearing only its own words: the files' come first
  const said = {files: [], copy: []};
  const say = (from, ...words) => {
    said[from] = words;
    const [text, label, act] = said.files[0] ? said.files : said.copy, b = line.querySelector('button');
    line.hidden = !text; line.querySelector('span').textContent = text || '';
    b.hidden = !label; b.textContent = label || ''; b.onclick = act || null;
  };
  // the newer of the two; whichever it is, the copy has nothing left to report
  const draw = () => {
    const here = Boolean(files) && (!copy || built(files) >= built(copy));
    say('copy');
    show(here ? files : copy, here, copy);
  };

  const unpack = async (gz) => {
    const bytes = new Blob([Uint8Array.from(atob(gz), (c) => c.charCodeAt(0))]);
    return JSON.parse(await new Response(bytes.stream().pipeThrough(new DecompressionStream('gzip'))).text());
  };
  const followCopy = async () => {
    const report = (text) => { if (!files && !copy) say('copy', text); };
    const db = await window.claude.use('db');
    if (!db) return report('The data could not be reached. Sign in to claude.ai to see it.');
    const slow = setTimeout(() => report('The data has not arrived yet. Still trying.'), 10000);
    const failed = (e) => { clearTimeout(slow); report('The data could not be read: ' + e.message); };
    db.doc('page/data').onSnapshot((snap) => {
      if (!snap.exists) { if (!snap.metadata.fromCache) { clearTimeout(slow); report('No data yet: the next run of ' + skill + ' brings it.'); } return; }
      unpack(snap.data().gz).then((data) => {
        clearTimeout(slow);
        if (!copy || built(data) > built(copy)) { copy = data; draw(); }
      }).catch(failed);
    }, failed);
  };

  const followFiles = async (fs) => {
    let read = reader(fs);
    for (;;) {
      try {
        const data = await read();
        if (data) { files = data; draw(); }
        say('files');
      } catch (e) {
        const why = String(e && e.message || e);
        if (why.startsWith('EPERM')) return connect();
        if (why.startsWith('ENOENT')) {
          read = reader(fs);
          if (files && copy) { files = null; draw(); }
          say('files', 'This computer holds no data for this page' + (copy ? ', so this is the last run\'s copy.' : '.'));
        }  // anything else is a file caught half written: the next round reads it whole
      }
      await new Promise((r) => setTimeout(r, EVERY));
    }
  };
  const connect = async () => {
    const desktop = await window.claude.use('desktop');
    if (!desktop || !desktop.fs) return;
    const access = desktop.permissions, state = await access.state('full-access');
    if (state === 'granted') return followFiles(desktop.fs);
    if (!follows && (state === 'prompt' || state === 'denied')) return;
    if (state === 'prompt') return say('files', 'You are looking at the last run\'s copy, not at the files on this computer. To follow them, the app needs full access: there is no read-only choice, and it only reads its own data files.',
      'Follow this computer', () => access.request(['full-access']).then(connect, connect));
    if (state === 'denied') return say('files', 'You are looking at the last run\'s copy: file access is turned off for this app.', 'Change permissions', () => access.manage().then(connect, connect));
    setTimeout(connect, 3000);
  };

  if (!window.claude) return say('copy', 'This page shows its data on claude.ai and in its installed app.');
  followCopy().catch((e) => say('copy', 'The data could not be read: ' + e.message));
  connect().catch(() => {});
};
// the data in the local page of the vault `name`, from that page's text. The file is named for the vault's folder, so it
// may be that of another vault whose folder has the same name: that one counts as no file
const pageData = (text, name) => {
  const data = JSON.parse(/<script id="data" type="application\/json">([\s\S]*?)<\/script>/.exec(text)[1]);
  if (data.name !== name) throw new Error('ENOENT: the page is of another vault');
  return data;
};

// ---- the business's logo, beside the title and as the installed app's icon

// where a logo's drawing stands in its picture, and the ground its tile takes: the picture's own where its four corners
// hold one colour, white where they are clear, dark under a logo that is itself near white, none under a badge, which
// fills the tile. A picture with no ground (a photo) is left whole
const logoBox = (px, w, h) => {
  const last = (w * h - 1) * 4, gap = (i, j, k) => Math.abs(px[i + k] - px[j + k]);
  // a step under 24 is a smoothed edge or a JPEG's noise
  const like = (i, j) => (px[i + 3] < 16 && px[j + 3] < 16) || Math.max(gap(i, j, 0), gap(i, j, 1), gap(i, j, 2), gap(i, j, 3)) < 24;
  const whole = {x: 0, y: 0, w, h, ground: '#fff', pad: false};
  if (![(w - 1) * 4, last - (w - 1) * 4, last].every((c) => like(c, 0))) return whole;
  let left = w, right = -1, top = h, bottom = -1, drawn = 0, light = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4;
    if (like(i, 0)) continue;
    drawn++; light += Math.min(px[i], px[i + 1], px[i + 2]);
    if (x < left) left = x; if (x > right) right = x;
    if (y < top) top = y; if (y > bottom) bottom = y;
  }
  if (!drawn) return whole;
  const box = {x: left, y: top, w: right - left + 1, h: bottom - top + 1}, clear = px[3] < 16;
  const badge = drawn > box.w * box.h * 0.9;
  return {...box, pad: !badge, ground: !clear ? `rgb(${px[0]},${px[1]},${px[2]})` : badge ? null : light / drawn > 230 ? '#20242b' : '#fff'};
};
// the logo on a tile with rounded corners, as wide as the logo up to `widest` times its height
const logoTile = (image, widest) => {
  const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.round(w); c.height = Math.round(h); return [c, c.getContext('2d')]; };
  // an svg may come with no size of its own: it is then drawn in a square, and trimmed like any other
  const wide = image.naturalWidth || 1, high = image.naturalHeight || 1, k = 512 / Math.max(wide, high);
  const [from, read] = canvas(wide * k, high * k);
  read.drawImage(image, 0, 0, from.width, from.height);
  const box = logoBox(read.getImageData(0, 0, from.width, from.height).data, from.width, from.height);
  const SIZE = 256, pad = box.pad ? 28 : 0;
  const [tile, draw] = canvas(pad * 2 + (SIZE - pad * 2) * Math.min(Math.max(box.w / box.h, 1), widest), SIZE);
  draw.beginPath(); draw.roundRect(0, 0, tile.width, SIZE, 56); draw.clip();
  if (box.ground) { draw.fillStyle = box.ground; draw.fillRect(0, 0, tile.width, SIZE); }
  const s = Math.min((tile.width - pad * 2) / box.w, (SIZE - pad * 2) / box.h), w = box.w * s, h = box.h * s;
  draw.drawImage(from, box.x, box.y, box.w, box.h, (tile.width - w) / 2, (SIZE - h) / 2, w, h);
  return {url: tile.toDataURL('image/png'), ratio: tile.width / SIZE};
};
// the page's `.logo` elements take the tile from the root's style, which a page drawn again keeps
const showLogo = async (src) => {
  if (!src) return;
  const image = new Image();
  image.src = src;
  await image.decode();
  const {url, ratio} = logoTile(image, 4), root = document.documentElement;
  root.style.setProperty('--logo', `url("${url}")`); root.style.setProperty('--logo-ratio', ratio);
  root.dataset.logo = '';
  const desktop = window.claude && await window.claude.use('desktop');
  if (desktop && desktop.app) await desktop.app.dock.setIcon(logoTile(image, 1).url);
};

// ---- the offer to install the page as an app: `box` holds a span, the `.do` button and the `.later` button; `follows`
// says whether the app has files to follow
const offerInstall = async (box, follows) => {
  const KEY = 'paraos-install-later', WAIT = 14 * 864e5;
  const [text, act, later] = ['span', '.do', '.later'].map((q) => box.querySelector(q));
  const say = (words, button) => { text.textContent = words; act.hidden = !button; box.hidden = false; };
  try { if (Date.now() - Number(localStorage.getItem(KEY)) < WAIT) return; } catch (e) { /* no storage: offer it */ }
  later.onclick = () => { box.hidden = true; try { localStorage.setItem(KEY, Date.now()); } catch (e) { /* back on the next visit */ } };
  const desktop = window.claude && await window.claude.use('desktop');
  const state = desktop && desktop.install && await desktop.install.state();
  if (state === 'available') {
    say('As an app it has its own window and icon' + (follows ? ', and follows your files where they are on this computer.' : '.'), true);
    const done = (answer) => {
      if (answer === 'cancelled') return;
      say(answer === 'installed' ? 'Claude is installing it. Open it from your apps' + (follows ? ' and press Follow this computer there.' : '.')
        : 'Claude could not install it from here. In the Claude desktop app, choose Install as app in this page\'s menu.', false);
    };
    act.onclick = () => desktop.install.request().then(done, done);
  } else if (state === 'unavailable' && !desktop.fs && window.matchMedia('(hover: hover) and (pointer: fine)').matches) {
    say('Open this page in the Claude desktop app to install it as an app, with its own window and icon' + (follows ? ', that follows the files on your computer.' : '.'), false);
  }
};
