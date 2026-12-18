// The live half of a published page (para-shared/pages.md); `fill_page` in paraos_pages.py puts it into the page.
// The page shows the copy the last run wrote to the artifact's database. Installed as an app on the computer that
// holds the vaults, it follows the files there instead: it reads those files only, and writes nothing.
//   line                     where its messages go: an element holding a span and a button
//   skill                    the skill whose run brings the data
//   built(data)              when the data was built, in ms
//   reader(fs)               a function resolving to the files' data, or to null while nothing moved since its last call
//   show(data, here, copy)   draws it: `here` when it came from the files, `copy` the last run's data, or null
const followPage = ({line, skill, built, reader, show}) => {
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
