// granola.js - pull recent Granola meetings (enhanced notes + transcript) into a vault's triage/.
// para-os-integration: granola 2027.01.01 - see CHANGELOG.md; /para-upgrade reports drift against this line.
// Drop this file in <vault>/resources/scripts/ and run it there. By default every recent meeting is
// written to THIS vault's triage/ as a dated Markdown note, ready for /para-triage to file.
//   node granola.js            # DRY RUN: shows what it would write, writes nothing in a vault
//   node granola.js --write    # actually create the notes
//   node granola.js --days 14  # override the 30-day look-back window
//
// This file holds nothing vault-specific: the routing table lives in granola.config.json beside it,
// credentials in ~/.paraos/secrets/, and the vault is derived from this copy's own path. So an
// installed copy re-syncs by straight file copy - never edit this script to configure a vault.
//
// Auth: reads ~/.paraos/secrets/granola.json (run granola-auth-init.js once to create it).
// The sync refreshes the access token itself and writes the rotated token back.
// See integrations/granola/README.md for setup, prerequisites, and the multi-vault routing config.

const fs = require("fs");
const os = require("os");
const path = require("path");

// Integration state lives under ~/.paraos (override with PARAOS_HOME); see ~/.paraos/README.md.
// USERPROFILE is unset off Windows, where homedir() is the same folder.
const PARAOS_HOME = process.env.PARAOS_HOME || path.join(process.env.USERPROFILE || os.homedir(), ".paraos");
const AUTH = path.join(PARAOS_HOME, "secrets", "granola.json");
// The dedup ledger is the only record that a meeting was imported once /para-triage has filed
// its note, so it lives in the vault it wrote to (ledgerPath) and syncs with it: a second
// machine then never imports the same meeting again. LEGACY is where older copies kept it, per
// machine: read and merged, never written.
const LEDGER = path.join("resources", "scripts", "granola.synced.json");
const LEGACY = [path.join(PARAOS_HOME, "data", "granola", "synced.json"),
                path.join(PARAOS_HOME, "cache", "granola", "synced.json")];
// A file saved with a byte-order mark (some Windows editors write one) is still JSON.
const readJson = f => JSON.parse(fs.readFileSync(f, "utf8").replace(/^\uFEFF/, ""));
// A meeting with no enhanced notes yet is HELD (not written, not ledgered, retried next run) while
// it is this recent: Granola generates the notes after the call ends. Past this, no notes means
// none are coming, and the note is written without them rather than held forever.
const HOLD_HOURS = 24;

const WRITE = process.argv.includes("--write");
const ALL = process.argv.includes("--all"); // multi-vault: write every routed vault, not just this one
// A --days that is not a whole number of days would list nothing and still exit 0, a run that
// reports success having looked at no meetings. Stop instead.
const DAYS = (() => {
  const i = process.argv.indexOf("--days");
  if (i < 0) return 30;
  const n = Number(process.argv[i + 1]);
  if (!Number.isInteger(n) || n < 1) {
    console.error(`--days needs a whole number of days (got ${JSON.stringify(process.argv[i + 1] ?? "")}).`);
    process.exit(1);
  }
  return n;
})();
const VAULT_ARG = (() => { const i = process.argv.indexOf("--vault"); return i > -1 ? process.argv[i + 1] : null; })(); // target-vault override

// This copy lives in <vault>/resources/scripts/, so the vault root is two levels up.
const VAULT_ROOT = path.resolve(__dirname, "..", "..");
const VAULT_NAME = path.basename(VAULT_ROOT);
const PARENT = path.dirname(VAULT_ROOT); // shared parent of sibling vaults (multi-vault mode)

// ─── this vault's config, in granola.config.json beside this script. Never secret. ──────────
// Absent or empty = single-vault mode: every meeting lands in THIS vault's triage/.
//   { "meetings_subdir": "triage",
//     "route": { "Acme": "acme-client", "Home": "family", "Side": "side-project" } }
// `route` fans meetings out across sibling vaults by title prefix - a meeting titled
// "Acme - Kickoff" goes to the sibling "acme-client" vault. Sibling vaults must share one
// parent directory. Prefixes match case-insensitively, so "ACME - Kickoff" routes on "Acme".
//
// Use "." for THIS vault:  { "route": { "Client": "." } }  - one vault, but only these prefixes.
// That is the third shape, and the one a client-tenant vault needs: single-vault mode takes
// EVERY meeting, which would put other clients' calls in this library, while naming this
// vault's own folder is machine-local and breaks on the next machine (see resolveSelf below).
const VAULT_CONFIG = path.join(__dirname, "granola.config.json");
const CONFIG = (() => {
  if (!fs.existsSync(VAULT_CONFIG)) return {};
  let parsed;
  try {
    parsed = readJson(VAULT_CONFIG);
  } catch (e) {
    // Never fall through to {}: an unreadable config silently means single-vault mode, which
    // writes every other vault's meetings into this one. Stop instead.
    console.error(`granola.config.json is present but unreadable: ${e.message}`);
    console.error(`  ${VAULT_CONFIG}`);
    process.exit(1);
  }
  // Valid JSON of the wrong shape (an array, a string, a bare number...) is exactly as
  // dangerous as malformed JSON: CONFIG.route would silently resolve to undefined, ROUTE
  // would fall back to {}, and every other vault's meetings would land in this one.
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    console.error(`granola.config.json must be a JSON object (got ${parsed === null ? "null" : Array.isArray(parsed) ? "an array" : typeof parsed}).`);
    console.error(`  ${VAULT_CONFIG}`);
    process.exit(1);
  }
  // Anyone who can write in the vault can change this file, so what it names stays inside:
  // never a drive, a root, another computer or `..`.
  const leaves = f => typeof f !== "string" || f.includes(":") || /^[\\/]/.test(f)
    || f.split(/[\\/]/).some(p => p !== "." && /^[ .]*\.[ .]*$/.test(p));
  const stop = why => { console.error(`granola.config.json: ${why}\n  ${VAULT_CONFIG}`); process.exit(1); };
  if (leaves(parsed.meetings_subdir || "triage")) stop('"meetings_subdir" must be a folder inside the vault.');
  for (const t of Object.values(parsed.route || {})) {
    if (t !== "." && (leaves(t) || t.startsWith(".") || /[\\/]/.test(t) || !t.replace(/[ .]/g, ""))) {
      stop(`a route names one vault beside this one, or ".", not ${JSON.stringify(t)}.`);
    }
  }
  return parsed;
})();

const MEETINGS_SUBDIR = CONFIG.meetings_subdir || "triage";
const ROUTE = CONFIG.route || {};
const MULTI = Object.keys(ROUTE).length > 0;
// "." resolves to the vault this copy lives in, so no route value has to name it literally.
// A vault's folder name is machine-local: a sync client names a folder in ITS OWN display
// language. granola.config.json is version-controlled and syncs to the whole team, so a
// literal name is correct on at most one machine and, worse,
// fails by silent skip on the rest (resolveDest returns {skip:true}, which prints nothing).
// Name a folder only for a genuine sibling vault; use "." for this one.
const SELF = ".";
const resolveSelf = v => (v === SELF ? VAULT_NAME : v);
const ROUTE_CI = Object.fromEntries(Object.entries(ROUTE).map(([k, v]) => [k.toLowerCase(), resolveSelf(v)]));
const ONLY_VAULT = resolveSelf(VAULT_ARG) || (ALL ? null : VAULT_NAME); // in multi-vault mode, default to this vault

// A target naming neither this vault nor an existing sibling is a typo or another machine's
// folder name. Those meetings then vanish through the silent multi-vault skip, which is right
// for another vault's meeting and wrong here: it is indistinguishable from having none. Warn
// once at startup instead. Not fatal - a sibling vault may legitimately not be synced here.
// Iterates ROUTE, not ROUTE_CI: the lowercased key is an internal detail, and quoting it back
// would name a string the user cannot find in the file they are being asked to edit.
for (const [prefix, target] of Object.entries(ROUTE)) {
  const vault = ROUTE_CI[prefix.toLowerCase()];
  if (vault === VAULT_NAME || fs.existsSync(path.join(PARENT, vault))) continue;
  console.error(`! route "${prefix}" -> "${target}": no vault of that name beside this one, and it is `
    + `not this vault ("${VAULT_NAME}"). Meetings with that prefix will be skipped silently. `
    + `Use "." to mean this vault; a literal folder name only works on a machine that spells it that way.`);
}

// `--vault X` fails the same silent way when nothing routes to X: every meeting takes the skip
// above, the summary files them under "other vaults", and the run reports success having
// written nothing. A named target is an explicit ask, so it gets an explicit answer rather
// than a no-op - the call outlook.py makes for --account, and why this exits where an
// unresolvable route only warns (a route may name a sibling this machine has not synced;
// a typed-out --vault cannot).
if (VAULT_ARG) {
  const targets = [...new Set([VAULT_NAME, ...Object.values(ROUTE_CI)])].sort();
  if (!MULTI) {
    console.error(`! --vault "${VAULT_ARG}" ignored: granola.config.json has no "route", so every `
      + `meeting goes to this vault ("${VAULT_NAME}").`);
  } else if (!targets.includes(ONLY_VAULT)) {
    console.error(`! --vault "${VAULT_ARG}": nothing routes there, so the run would write nothing. `
      + `This config routes to: ${targets.join(", ")}. Use "." for this vault ("${VAULT_NAME}").`);
    process.exit(1);
  }
}

const H = t => ({ "Authorization": "Bearer " + t, "Content-Type": "application/json", "User-Agent": "Granola/6.0.0", "X-Client-Version": "6.0.0" });
const exp = t => JSON.parse(Buffer.from(t.split(".")[1], "base64").toString()).exp;

async function token() {
  if (!fs.existsSync(AUTH)) throw new Error(`no Granola sign-in at ${AUTH}: run granola-auth-init.js once`);
  const a = readJson(AUTH);
  if (a.access_token && (a.access_expires || exp(a.access_token)) > Math.floor(Date.now() / 1000) + 30) return a.access_token;
  const r = await fetch("https://api.workos.com/user_management/authenticate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ grant_type: "refresh_token", client_id: a.client_id, refresh_token: a.refresh_token }) });
  // Status first: a refusal need not be JSON (a proxy's HTML 502), and parsing it first
  // would report a parse error with the status lost.
  if (!r.ok) throw new Error("refresh failed " + r.status + (r.status < 500 ? ": run granola-auth-init.js again" : ""));
  const j = await r.json();
  a.access_token = j.access_token; if (j.refresh_token) a.refresh_token = j.refresh_token; a.access_expires = exp(a.access_token);
  // Atomic, and with the secret's own permissions: a torn write here loses the rotated refresh
  // token, and the old one is already spent.
  writeAtomic(AUTH, JSON.stringify(a, null, 2), fs.statSync(AUTH).mode & 0o777); return a.access_token;
}
async function post(p, t, b) {
  const r = await fetch("https://api.granola.ai" + p, { method: "POST", headers: H(t), body: JSON.stringify(b || {}) });
  const txt = await r.text(); let j = null; try { j = JSON.parse(txt); } catch {}
  return { s: r.status, ok: r.status >= 200 && r.status < 300, j, txt };
}

// Temp file beside the target, then rename: a run that dies mid-write leaves the old file or none,
// never a partial one that the next run takes as already written. Matches pocket.py's write_atomic.
function writeAtomic(file, text, mode) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = path.join(path.dirname(file), `.${path.basename(file)}.${process.pid}.tmp`);
  try {
    fs.writeFileSync(tmp, text, mode === undefined ? undefined : { mode });
    fs.renameSync(tmp, file);
  } catch (e) {
    try { fs.unlinkSync(tmp); } catch {}
    throw e;
  }
}

const readLedger = f => fs.existsSync(f) ? readJson(f) : {};
// One join serves this vault and every sibling, as in resolveDest.
const ledgerPath = vault => path.join(PARENT, vault, LEDGER);
// The legacy machine ledgers, then the ledger of each vault this run may write to.
const loadLedger = vaults => Object.assign({}, ...[...LEGACY, ...vaults.map(ledgerPath)].map(readLedger));
// Add one entry to the ledger of the vault the note went to, carrying in that vault's entries from
// the legacy ledgers. Another copy or machine may write it meanwhile, so re-read and merge rather
// than write back what this run loaded. Matches pocket.py's record.
function record(id, dest, vault) {
  const inVault = f => { const rel = path.relative(path.join(PARENT, vault), f); return !rel.startsWith("..") && !path.isAbsolute(rel); };
  const carried = LEGACY.map(readLedger).flatMap(Object.entries).filter(([, f]) => typeof f === "string" && inVault(f));
  const ledger = { ...Object.fromEntries(carried), ...readLedger(ledgerPath(vault)), [id]: dest };
  writeAtomic(ledgerPath(vault), JSON.stringify(ledger, null, 2));
}

// ---- ProseMirror -> Markdown ----
function marks(text, ms) {
  if (!ms) return text;
  for (const m of ms) { if (m.type === "bold" || m.type === "strong") text = `**${text}**`; else if (m.type === "italic" || m.type === "em") text = `*${text}*`; else if (m.type === "code") text = "`" + text + "`"; }
  return text;
}
function inline(node) {
  if (!node) return "";
  if (node.type === "text") return marks(node.text || "", node.marks);
  if (node.type === "hardBreak") return "\n";
  return (node.content || []).map(inline).join("");
}
function pmToMd(node, depth = 0, number = null) {
  if (!node) return "";
  const kids = node.content || [];
  switch (node.type) {
    case "doc": return kids.map(k => pmToMd(k)).join("\n").replace(/\n{3,}/g, "\n\n").trim();
    case "heading": return "#".repeat(Math.min(6, (node.attrs && node.attrs.level) || 2)) + " " + kids.map(inline).join("");
    case "paragraph": return kids.map(inline).join("");
    case "bulletList": return kids.map(li => pmToMd(li, depth)).join("\n");
    case "orderedList": return kids.map((li, i) => pmToMd(li, depth, i + 1)).join("\n");
    case "listItem": {
      const bullet = "  ".repeat(depth) + (number ? `${number}. ` : "- ");
      const parts = kids.map(k => (k.type === "bulletList" || k.type === "orderedList") ? pmToMd(k, depth + 1) : pmToMd(k, depth));
      return bullet + parts.join("\n").replace(/^\n/, "");
    }
    case "blockquote": return kids.map(k => "> " + pmToMd(k, depth)).join("\n");
    default: return kids.map(k => pmToMd(k, depth)).join("\n");
  }
}

function transcriptMd(segs) {
  if (!Array.isArray(segs) || !segs.length) return "";
  const lines = []; let curSpk = null, buf = [];
  const flush = () => { if (buf.length) lines.push((curSpk ? `**${curSpk}:** ` : "") + buf.join(" ")); buf = []; };
  for (const s of segs) {
    const spk = s.detected_speaker_name || s.speaker || (s.source === "microphone" ? "Me" : "Them");
    if (spk !== curSpk) { flush(); curSpk = spk; }
    if (s.text) buf.push(s.text.trim());
  }
  flush();
  return lines.join("\n\n");
}

// Illegal characters, and those a shell expands or takes for a quote, become a space rather than nothing, so "Q3/Q4 plan" stays two words
// instead of welding into "Q3Q4". Leading/trailing spaces and dots go: Windows strips both,
// so a name ending in one does not round-trip. Matches outlook.py's safe_title.
const TRIM_EDGES = /^[ .]+|[ .]+$/g;
const sanitize = s => String(s ?? "").replace(/[\\/:*?"<>|$`\u201c-\u201e\x00-\x1f]/g, " ")
  .replace(/\s+/g, " ").replace(TRIM_EDGES, "").slice(0, 80).replace(TRIM_EDGES, "");

// Renumber panel heading levels to consecutive, starting at ### so they nest under "## Summary".
function demote(md, base = 3) {
  const levels = [...md.matchAll(/^(#{1,6}) /gm)].map(m => m[1].length);
  if (!levels.length) return md;
  const uniq = [...new Set(levels)].sort((a, b) => a - b);
  const map = new Map(uniq.map((l, i) => [l, Math.min(6, base + i)]));
  return md.replace(/^(#{1,6}) /gm, (_, h) => "#".repeat(map.get(h.length)) + " ");
}

// When the meeting happened, in local time: `created_at` is UTC, so slicing it would date a
// meeting just after local midnight by the previous day. Matches pocket.py's recorded_at.
function localTime(iso) {
  const t = new Date(iso);
  const p = n => String(n).padStart(2, "0");
  const date = `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())}`;
  return { date, stamp: `${date} ${p(t.getHours())}:${p(t.getMinutes())}`,
           clock: `${p(t.getHours())}:${p(t.getMinutes())}:${p(t.getSeconds())}` };
}

// The images among a meeting's attachments (the screen captures Granola takes while a screen is
// shared), in the order they were taken: local time as a heading, Granola's description of the
// screen as text, and the picture embedded from its link. Linked, not downloaded: a long screen
// share carries a couple of hundred frames of about 1 MB each. The link is a content hash, so a
// repeated frame is listed once.
const capturedAt = a => Date.parse((a.screen_share_context || {}).captured_at) || Infinity;
function screenshotsOf(attachments) {
  if (!Array.isArray(attachments)) return [];
  const seen = new Set();
  return attachments.filter(a => a && a.type === "image" && typeof a.url === "string"
    && /^https:\/\/\S+$/.test(a.url) && !seen.has(a.url) && seen.add(a.url))
    .sort((a, b) => (capturedAt(a) - capturedAt(b)) || 0); // stable: one with no capture time keeps its place, last
}
function screenshotsMd(shots) {
  return shots.map((a, i) => {
    const ctx = a.screen_share_context || {};
    const label = Number.isFinite(capturedAt(a)) ? localTime(ctx.captured_at).clock : `Image ${i + 1}`;
    const desc = String(ctx.description || "").replace(/\s+/g, " ").trim();
    const url = a.url.replace(/\(/g, "%28").replace(/\)/g, "%29");
    return [`### ${label}`, desc, `![Screenshot ${label}](${url})`].filter(Boolean).join("\n\n");
  }).join("\n\n");
}

// The granola_id in a note's front-matter, or null when the file has none or cannot be read.
function noteId(file) {
  try {
    const line = fs.readFileSync(file, "utf8").split("\n", 15).find(l => l.startsWith("granola_id:"));
    return line ? line.slice("granola_id:".length).trim() : null;
  } catch { return null; }
}

// [path, alreadyWritten]. Meetings sharing a date and title get an id suffix, the first six
// characters, then the whole id, then a counter, each taken only when the file there is absent
// or carries this meeting's id. Matches pocket.py's pick_path.
function pickPath(dir, date, desc, id) {
  const base = `${date.replace(/-/g, "")} ${desc}`, full = sanitize(id);
  for (let i = 0; ; i++) {
    const suffix = ["", ` (${String(id).slice(0, 6)})`, ` (${full})`][i] ?? ` (${full} ${i - 1})`;
    const p = path.join(dir, `${base}${suffix}.md`);
    if (!fs.existsSync(p)) return [p, false];
    if (noteId(p) === String(id)) return [p, true];
  }
}

// Decide which vault (and folder) a meeting belongs to.
// Single-vault mode (ROUTE empty): everything into this vault. Multi-vault: by title prefix.
function resolveDest(d) {
  const { date } = localTime(d.created_at);
  if (!MULTI) {
    return { vault: VAULT_NAME, dir: path.join(VAULT_ROOT, MEETINGS_SUBDIR), date, desc: sanitize(d.title) || "untitled" };
  }
  const m = String(d.title || "").match(/^\s*([A-Za-z0-9]+)\s*-/);
  const prefix = m && m[1];
  const vault = prefix && ROUTE_CI[prefix.toLowerCase()];
  if (!vault) return { unrouted: true, prefix: prefix || "none" };
  if (ONLY_VAULT && vault !== ONLY_VAULT) return { skip: true };
  const desc = sanitize(String(d.title).replace(/^\s*[A-Za-z0-9]+\s*-\s*/, "")) || sanitize(d.title);
  // One join serves this vault and every sibling: PARENT is dirname(VAULT_ROOT) and VAULT_NAME
  // is basename(VAULT_ROOT), so joining them back is VAULT_ROOT, and a rename moves both.
  return { vault, dir: path.join(PARENT, vault, MEETINGS_SUBDIR), date, desc };
}

async function main() {
  const t = await token();
  const state = loadLedger([...new Set([VAULT_NAME, ...Object.values(ROUTE_CI)])]);
  const cutoff = Date.now() - DAYS * 86400000;

  // recent documents. A failed page stops the run: listing nothing reads exactly like a quiet month.
  const docs = [];
  const PAGE = 100, MAX_DOCS = 500;
  let capped = true;
  for (let off = 0; off < MAX_DOCS; off += PAGE) {
    const r = await post("/v2/get-documents", t, { limit: PAGE, offset: off });
    if (!r.ok) throw new Error(`could not list Granola documents (HTTP ${r.s}), nothing written`);
    const b = (r.j && r.j.docs) || []; docs.push(...b);
    if (b.length < PAGE || new Date(b[b.length - 1].created_at).getTime() < cutoff) { capped = false; break; }
  }
  if (capped) console.error(`! listing stopped at ${MAX_DOCS} documents; meetings older than the last one listed `
    + `are not synced this run. Use a shorter --days window.`);
  const recent = docs.filter(d => new Date(d.created_at).getTime() >= cutoff && !d.deleted_at);
  console.log(`${WRITE ? "WRITE" : "DRY RUN"} · last ${DAYS} days · ${recent.length} meetings${MULTI ? ` · routing ${ONLY_VAULT ? "-> " + ONLY_VAULT : "all vaults"}` : ""}\n`);

  let written = 0, recorded = 0, skipped = 0, unrouted = 0, elsewhere = 0, held = 0, failed = 0;
  for (const d of recent.sort((a, b) => new Date(b.created_at) - new Date(a.created_at))) {
    const r = resolveDest(d);
    const when = localTime(d.created_at);
    const label = `${when.date}  ${String(d.title || "(untitled)").slice(0, 34).padEnd(35)}`;

    // Multi-vault filter: another vault's meeting. Still silent per meeting - naming
    // them one by one is noise - but counted, so the closing line adds up to the
    // header's meeting count. Without that, a run that dropped everything reads
    // exactly like a run that had nothing to do, which is how a misrouted config
    // hides: 30 meetings scanned, 0 written, 0 unrouted, success.
    if (r.skip) { elsewhere++; continue; }
    if (r.unrouted) { console.log("  ??  " + label + "-> UNROUTED (prefix: " + r.prefix + ")"); unrouted++; continue; }

    const [dest, exists] = pickPath(r.dir, r.date, r.desc, d.id);
    const fname = path.basename(dest);
    if (state[d.id]) { console.log("  ==  " + label + "-> " + r.vault + "/" + MEETINGS_SUBDIR + " (exists, skip)"); skipped++; continue; }
    if (exists) {
      // This meeting's note, written by a run that stopped before ledgering it: ledger it now, or
      // it is imported again once /para-triage files the note out of this folder.
      console.log(`  ==  ${label}-> ${r.vault}/${MEETINGS_SUBDIR}/${fname} (exists, ${WRITE ? "recorded" : "would record"})`);
      if (WRITE) record(d.id, dest, r.vault);
      recorded++;
      continue;
    }

    // enhanced notes (the "Summary" panel Granola generates). A failed fetch (429, 5xx, an expired
    // token) is not "no notes": nothing is written or ledgered, so the next run retries it.
    const pr = await post("/v1/get-document-panels", t, { document_id: d.id });
    if (!pr.ok) { console.log(`  xx  ${label}FAILED (notes: HTTP ${pr.s}) - retried next run`); failed++; continue; }
    const panels = Array.isArray(pr.j) ? pr.j : ((pr.j && (pr.j.panels || pr.j.document_panels)) || []);
    const summary = panels.find(p => /summary/i.test(p.title || "")) || panels[0];
    const render = c => !c ? "" : (typeof c === "string" ? c.trim() : pmToMd(c));
    let minutes = "";
    if (summary) for (const c of [summary.content, summary.original_content, summary.content_json]) { minutes = render(c); if (minutes) break; }
    if (minutes) minutes = demote(minutes);
    if (!minutes && Date.now() - new Date(d.created_at).getTime() < HOLD_HOURS * 3600000) {
      console.log(`  ..  ${label}HELD, no enhanced notes yet - retried next run`); held++; continue;
    }

    // transcript
    const tr = await post("/v1/get-document-transcript", t, { document_id: d.id });
    if (!tr.ok) { console.log(`  xx  ${label}FAILED (transcript: HTTP ${tr.s}) - retried next run`); failed++; continue; }
    const segs = Array.isArray(tr.j) ? tr.j : (tr.j && tr.j.transcript) || [];
    const transcript = transcriptMd(segs);
    const shots = screenshotsOf(d.attachments);
    const screenshots = screenshotsMd(shots);

    const peopleArr = Array.isArray(d.people) ? d.people : (d.people && typeof d.people === "object" ? Object.values(d.people) : []);
    const people = peopleArr.map(p => (p && (p.name || p.email)) || null).filter(Boolean).join(", ");
    const title = String(d.title || "(untitled)");
    const md = [
      "---",
      `title: ${JSON.stringify(title)}`, // quoted: a colon in a title breaks YAML. Matches pocket.py.
      `date: ${r.date}`,
      `granola_id: ${d.id}`,
      `source: granola`,
      people ? `attendees: ${JSON.stringify(people)}` : null,
      "---",
      "",
      `# ${title.replace(/\s+/g, " ").trim()}`,
      `_${when.stamp}_`,
      "",
      "## Summary",
      minutes || "_(no enhanced notes available)_",
      "",
      ...(screenshots ? ["## Screenshots", screenshots, ""] : []),
      "## Transcript",
      transcript || "_(no transcript available)_",
      "",
    ].filter(x => x !== null).join("\n");

    console.log(`  ${WRITE ? "->" : "+ "}  ${label}-> ${r.vault}/${MEETINGS_SUBDIR}/${fname}  [min ${minutes.length}c · tr ${transcript.length}c${shots.length ? ` · shots ${shots.length}` : ""}]`);
    if (WRITE) {
      writeAtomic(dest, md);
      record(d.id, dest, r.vault);
    }
    written++;
  }

  console.log(`\n${WRITE ? "wrote" : "would write"}: ${written}${recorded ? ` · ${WRITE ? "recorded" : "would record"}: ${recorded}` : ""} · skipped(exists): ${skipped} · held: ${held} · failed: ${failed}${MULTI ? ` · unrouted: ${unrouted} · other vaults: ${elsewhere}` : ""}`);
  if (!WRITE) console.log("Re-run with --write to create the files.");
}
// Run only when invoked directly, so the test suite can require() the pure helpers below
// without firing a sync. Behaviour under `node granola.js` is unchanged.
// A failed run exits non-zero, so a scheduled run that synced nothing cannot pass for one that had nothing to do.
if (require.main === module) main().catch(e => { console.error("[x]", e.message); process.exitCode = 1; });

module.exports = { marks, inline, pmToMd, transcriptMd, screenshotsOf, screenshotsMd, sanitize, demote, resolveDest, readJson };
