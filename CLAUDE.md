# taste – rules for Claude Code

Public repo `marcvidalmoreno/taste`. Commit with Marc's personal git identity, no Claude attribution.
`taste/` is a separate **private** repo (`marcvidalmoreno/taste-private`, ignored here; Marc, 23 Nov 2026): styles,
`taste.json`, Gem instructions. Style changes are committed and pushed there (`git -C taste ...`) with an entry in
`taste/README.md`'s changelog; never copy style text (prompts, prefer/avoid lines) into public files or commit
messages. Images stay local (`generated/`, `taste/data/`), backed up by Google Drive.

## How Marc works: the app is the interface (Marc, 21 Nov 2026)
- Marc gives feedback in the web app, in the element where he feels it (thumbs, remix, change the style,
  suggestions). Claude and Codex do the rest behind the scenes. Motto: tech out of sight.
- Recurring taste feedback (ratings, remix, style changes) lives in the app, in the element where he feels it;
  never give him tech steps (marking, saving, running scripts).
- A one-off decision that blocks the work: one question in chat, with the images or options visible and my pick
  as the first button. Build an app element only when the same decision will come back (Marc, 25 Nov 2026).
- Start the app with /launch-localhost (own console window), never with preview_start: the server must outlive
  the session (Marc, 23 Nov 2026).

## Pushing (Marc, 13 Nov 2026)
- Pushes to `origin/main` are automatic in this repo and in `taste/`: no need to ask.
- Before every push, check the staged diff for private data (other people's images, anything under
  `taste/data/`, `generated/codex/`, ratings, names, paths to personal folders). Never force-push.
- Several sessions share this checkout: commit with `git commit -- <your files>` and check
  `git diff --cached --name-only` right before, so another session's staged work never rides along (Marc, 23 Nov 2026).

## Who owns what
- Claude Code owns the taste: `taste/styles/*.json`, reading ratings, proposing edits. Style edits need
  Marc's OK once per set: propose all of them together, one OK applies the whole set (Marc, 15 Nov 2026); then rerun `scripts/build_taste.py` (never hand-edit `taste/taste.json`).
- Codex CLI generates images (`scripts/codex_run.py`, one fresh `codex exec` per image) and, for the web app,
  writes subjects and prompt rewrites (`scripts/codex_text.py`, read-only; Marc, 21 Nov 2026). It never edits
  taste files and never reads the notes for Claude.
- Marc can change a style from the web app ("Change the style", Marc, 21 Nov 2026): Codex proposes (read-only),
  Marc applies in the page; that apply is his OK. The app rewrites the style file, runs `build_taste.py` and logs
  before / after in `generated/codex/style-edits.json` and commits, merges and pushes
  each change to `taste/` by itself (`scripts/style_save.py`; Marc, 29 Dec 2026), with a generic message
  ("App: <style> – changed") and no style text. Never commit those edits by hand. `taste/README.md`'s changelog is for
  edits Claude makes or reviews. If the header says "Style backup needs Claude": join the two versions in `taste/`,
  asking Marc which words win. The public README gets no style text.
- Distil runs in the web app too (Codex proposes per style, Marc applies; 21 Nov 2026). "Distil my ratings" in chat
  still works the old way, and when Codex proposals miss what the images show, that is the moment to offer it
  (parked options 2 and 3: the "taste – distil automation" doc).
- "Process my app notes": `scripts/notes.py` lists the notes Marc left in the web app; look at what each points
  at, propose the style edits as one set, apply after his OK, then answer each with `notes.py done <id> "..."`.
- Files are the hand-off: images, `generated/codex/runs.csv`, `generated/codex/ratings.csv` (all git-ignored).

## UX review (Marc, 28 Dec 2026)
"UX review" (or "UX review of my usage") in a Claude Code session here is the one start. It is training for Marc's work
as well as upkeep (Marc, 31 Dec 2026). His part: say it, name his own top 3, and pick A or B on a board. A friction
he feels goes in the app as a Note for Claude, not a session.
1. **Open work first:** build the open entries in `ux-audit/handoff/TO-CODE.md` (chosen designs) before new evidence.
2. **Evidence:** `scripts/ux_report.py --json` (`--days N` if Marc names a period; link `generated/ux/report.html`)
   and his app notes (`scripts/notes.py`); name in chat the 1–3 flows worth a look.
3. **Findings:** first ask Marc for his own top 3 frictions in those flows, and wait. Then run the `ux-audit` skill on
   those flows only, on a fake-data copy: `ux-audit/findings.json`, top-5 screenshots, an entry in `TO-CHAT.md`. Show
   where his top 3 and the findings agree and differ.
4. **Design options:** Claude chat (Cowork or Design) makes the boards, Marc picks there, the chat answers in `TO-CODE.md`
   with a **Marc picked:** line. A recommendation is not a pick: if the line is missing, ask him before building.
5. **Build:** the `new-feature` skill, one finding per run; set its mailbox entry to `done` with the commit.
6. **Verify:** `new-feature`'s checks, then the capture and axe again on that flow (`ux-audit/run_audit.py --flows <flow>
   --out ux-audit/raw/recheck-<date>`). Only then add `"status": "closed"`, the commit and a `recheck` line in `findings.json`.

## Codex runs
- The app tries failed images again by itself, by reason, then uses a laptop model (`auto_retry()` in `scripts/app.py`;
  Marc, 2 Jan 2027). Runs Claude starts from chat: one attempt and one recovery per failure, then stop and report.
  Don't view each image: one contact sheet
  (`scripts/sheet.py`) per batch.
- Ask Marc before anything that would use a large share of the Codex allowance (see "Allowance" in the README).
- Each run ends with a link to the batch folder and the rating command.

## Public gallery (taste-gallery, 23 Nov 2026)
- `../taste-gallery` holds the public site (`docs/`) and a slimmed starter kit (`kit/`). The site syncs by itself
  (`scripts/gallery_sync.py`, from post-commit hooks and the app's Publish button); reinstall the hooks with
  `gallery_sync.py --install-hooks` if they go missing.
- While live updates are on (`scripts/gallery_sync.py --switch on|off`), each sync also deploys `public/` to Vercel
  with the CLI and reads the live site back; only images Marc published go there.
- When `scripts/build_taste.py` or `scripts/pack.py` change, bring the same change to `taste-gallery/kit/scripts/`
  in the same session if it applies (a hook notes it in `generated/kit-update-needed.md`). The kit never holds
  Marc's styles.

## Every change
An undo line in the reply and a changelog entry in the README.
A change to the web app that adds, removes or renames something Marc can see or do also updates the in-app
Guide (`app/guide.html`, its section and "Last updated" date) in the same commit (Marc, 21 Nov 2026).
`app/about.html` holds the why, not features.
Run `.venv/Scripts/python -I scripts/e2e.py --working` (about 2 min, fake data, nothing real touched) before committing a change to `app/` or `scripts/`; the check also runs after each commit, and a failing result is printed when a session starts: fix it first.
A change that adds or changes something Marc can do in the app adds or updates its test in `tests/e2e/` in the same commit, and names it in `tests/e2e/coverage.json`; the pre-commit coverage guard blocks a write route or page with no entry (Marc, 27 Nov 2026).
