# Installing a para-os vault

The steps an agent follows when an operator pastes the Quickstart prompt from [README.md](README.md#quickstart) into a Claude Code session: set up a new vault in the session's folder from this repository, then hand over to the bootstrap interview. A person can follow them by hand too.

**Needs:** Claude Code and Python 3.9 or later. Git can wait: without it, step 2 takes the zip, and git comes in before the first `/para-upgrade`, which needs the clone.

The operator's prompt says nothing about the vault itself: Step 4's questions ask for it.

## 1. Check the folder

The session's working directory becomes the vault root. Look at it before writing anything:

- **Empty, or holding only files the operator just put there**: go on.
- **It already holds a `CLAUDE.md`**: this is an existing vault, not a new one. Stop, say so, and name `/para-upgrade` as the way to bring a vault up to date; never offer to install over it.
- **It holds anything else**: list what is there and ask whether this really is the folder for the new vault. A session started from a folder already in the Claude desktop sidebar opens *in that folder*.

## 2. Get the kit, outside the folder

Check Python first: `py -3 --version` on Windows, `python3 --version` elsewhere. Missing or older, stop and name https://www.python.org/downloads/.

Into `$PARAOS_HOME/para-os` (default `~/.paraos/para-os`), where it stays: the bootstrap offers add-ons from it and `/para-upgrade` reads it later. The kit's `stable` branch is what users get.

```bash
git clone --branch stable https://github.com/Vinedine/para-os.git ~/.paraos/para-os
```

Where it is already there, `git -C ~/.paraos/para-os pull` instead. A clone not on `stable` (`git -C ~/.paraos/para-os branch --show-current`) switches once first: `git -C ~/.paraos/para-os fetch origin`, then `git -C ~/.paraos/para-os checkout stable`.

Where git is not installed, download `https://github.com/Vinedine/para-os/archive/refs/heads/stable.zip` and extract its `para-os-stable/` folder to that path.

## 3. Copy the skeleton in

Copy everything inside the kit's `base/` folder into the vault root, **hidden items included**: the `.claude` folder (the fixed core, the `/para-*` skills, the rule files and the settings) and the `.gitignore` file. Where the folder already holds an `AGENTS.md`, never copy over it: put the kit's one line at its top, where it is not there. Leave out any `__pycache__` and `.pytest_cache` folders. Check that `.claude/skills/para-daily-brief/SKILL.md`, `.gitignore` and `bootstrap-prompt.md` arrived.

Copy `base/` alone. Nothing else in the repository is vault content: an add-on is adopted later, by name, when the vault needs one, and the example vault is there to be read, not copied.

## 4. Run the bootstrap

Read `bootstrap-prompt.md` in the vault root and follow the block below its `---` line, start to finish. Its first action is one `AskUserQuestion` call of four short choice questions (the vault's name, its purpose, the answer language, where the dashboard goes), then four open ones as a short message (what it covers, a website to read, the country, a logo). **Ask them before writing any file, and write nothing until the answers are in.** From the answers it fills `CLAUDE.md` and `README.md`, creates `projects/vault-setup/` for the rest of onboarding, and deletes itself when it is done.

## 5. Hand over

The bootstrap's [Finish](base/bootstrap-prompt.md#finish) ends on the operator's own material, filed, and a first `/para-daily-brief`. Tell them where the kit is, and that the brief is how to come back in. Where step 2 took the zip, say that `/para-upgrade` will need git installed first. If a skill is not recognised when they type it, open a new session in the same folder.

Say once where the skills live: bundled in the vault's own `.claude/skills/`. An operator who runs several vaults can move them to `~/.claude/skills/` instead, so one copy serves them all.

## Upgrading

Pull the kit (`git -C ~/.paraos/para-os pull`, after the one-time switch to `stable` in [step 2](#2-get-the-kit-outside-the-folder) where the clone is not on it), then run `/para-upgrade` in the vault, giving it that path. A kit from the zip has no `.git` to pull: once git is installed, move that folder aside and clone into its place as in step 2. [RELEASES.md](RELEASES.md) says what each revision changes and whether you need to do anything first.

## Uninstalling

Delete the vault's `.claude/para-os/` folder with the lines of `CLAUDE.md` that import it, its `.claude/skills/para-*` folders and the rule files para-os put in `.claude/rules/` (`filing.md`, `figures.md`, `writing-actions.md`, `working-preferences.md` (copy its preferences out first if you want to keep them), and any an add-on added), and optionally `~/.paraos/`, which also holds every integration's state. The vault stays ordinary Markdown files.
