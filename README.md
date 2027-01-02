# taste

My visual taste, written so an image model can use it. I'm Marc, a UX designer, and I use it to make
images for my posts and wallpapers, with ChatGPT's image generation through Codex CLI or Google's Nano Banana (Gemini app, prompt packs).

![One image made from my styles](docs/sample.jpg)

*One sample made with my styles. More in the public gallery: https://taste-gallery-mu.vercel.app/*

**Live:** https://taste-gallery-mu.vercel.app/ (the public gallery; the app that makes the images runs locally).

## What's here
- `taste/` (**private**, not in this repo): the styles, `taste.json` and the Gem instructions live in a private
  repo, cloned into this folder as `taste/` so every path stays the same (since 23 Nov 2026). What they are:
- `taste/styles/`: fifteen styles (fourteen found in about 1,000 wallpapers I've saved over the years,
  each with a palette, light, composition, medium, mood, an **avoid** list, starter subjects and the uses it suits
  (Teams background, desktop, phone, post). Rebuilt on 13 Nov 2026: every image tagged by eye on contact sheets
  (subject, medium, mood, light), grouped into styles I approved one by one; palettes measured from the images; plus "Fractal worlds", added 14 Nov 2026).
- `taste/gem-instructions.md`: instructions for a Gemini Gem that uses the styles.
- `taste/taste.json`: one short prompt block per style, generated from the style files by
  `scripts/build_taste.py`. Never edited by hand.
- [`scripts/`](scripts/): `pack.py` builds a prompt pack for a post, `inbox.py` feeds a few newly liked images into
  their styles (see "Feed a style"), `ingest.py` adds a whole folder of images (see "Add a collection"), `build/` is how the styles were found (`restyle.py`: tags to style
  members, measured palettes, exemplars; the older scripts did the 8 Nov colour clustering).
  Codex route: `codex_run.py`, `variations.py`, `sheet.py`, `rate.py`, `distil.py`, `nearest.py` (below).
- [`app/`](app/) + [`scripts/app.py`](scripts/app.py): a local web app (127.0.0.1 only) to start runs (batches
  with fresh subjects, single images, remixes, variations; one queue), look at the Codex batches, mark thumbs up /
  down with a reason, remove broken images, save ratings, leave notes for Claude and see ratings per style. Plain HTML, CSS (Pico.css, vendored) and JavaScript modules; Python standard library + Pillow.
  Also read-only pages: **Gallery** (every image in justified rows, filters by style, rating and batch),
  **Styles** (every style; each has its own page with its images, recipe, versions and runs) and **About** (`app/about.html`: why,
  history, how it works, decisions, how we work).
- [`docs/how-it-works.md`](docs/how-it-works.md): how a folder of images becomes a style (thumbnails,
  numbers, clusters, tagging by eye, palettes, exemplars) and what Claude did and didn't see.
- [`docs/progress.html`](docs/progress.html): the progress page in Calma, the design system (loaded from its hosted file, so the page needs internet): **Now** (counts,
  a commits-per-week chart, latest changes, open ideas), **Reports** (every report, audit, guide and mockup, public or
  laptop only) and **History** (8 Nov to 21 Dec by week and day, copy or open in a mail app).

## How it works
1. For a post, Claude Code picks the styles that fit, writes one subject per style and runs
   `scripts/pack.py`, which writes `generated/<date>-<slug>/PROMPTS.md` plus three style references per style.
2. I paste each prompt into the Gemini app with its references (free with my Google AI plan; the Gemini API has
   no free tier for image models) and save the result next to the prompts.
3. Images I like later go into the inbox, in the folder of their style (see "Feed a style").

## Feed a style (a few new images)
For a handful of pictures now and then; a whole folder goes through "Add a collection" instead.
- The inbox has one folder per style, kept up to date by `scripts/inbox.py --setup` (a new style gets its folder
  on the next run). Drop an image in its style's folder: it joins that style as is, no guessing. Not sure? Leave
  it loose. A folder with another name = a candidate new style.
- Then: `.venv/Scripts/python -I scripts/inbox.py` (or tell Claude Code "process my inbox"). Each image is checked
  against everything ingested before, then moved (never deleted) to `taste/data/added/` and recorded in the
  `inbox` collection. Loose images land on one numbered sheet for tagging by eye.
- `scripts/build/remeasure.py <style>` re-measures a palette from all of a style's images (wallpapers, ART,
  inbox) and prints old vs new; `--write` only after my OK, then `build_taste.py`.
- The inbox can live anywhere, e.g. a synced cloud folder so I can save pictures from my phone or browser:
  `taste/data/local.json` → `{"inbox": "<path>"}` (local, git-ignored). Default: `inbox/` in the project.

## Add a collection (a folder of images I like)
The same five steps every time, for any folder: more wallpapers, an art folder, a Pinterest export.
1. **Inventory and dedupe** and 2. **triage**: one command.
   `.venv/Scripts/python -I scripts/ingest.py <folder> --name <collection>`
   It reads every image (sub-folder names are kept as a group, e.g. the artist), drops duplicates within the
   folder and against everything ingested before, and guesses the closest styles for each image. Images close to a
   style land on "fits" contact sheets for that style. Images far from every style land on "new" sheets: they're
   the candidates for new styles. Output: `taste/data/collections/<name>/` (git-ignored) with `REVIEW.md`, the
   counts and links to the numbered sheets.
3. **Tag by eye**: Claude Code reads the sheets ("new" first) and tags subject, medium, mood and light per image.
   This is the costly step in Claude usage. The triage only sees colour and composition: for a folder close to
   the existing styles, tagging the "new" sheets may be enough; for a folder of a different kind (ART, 14 Nov:
   Dubuffet, Escher and Léger landed under "japanese-print" by colour) every sheet needs tagging, with the
   sub-folders (artists) as the better hint.
4. **Propose styles**: new styles and edits to existing ones, one by one, for my OK. The tags go in
   `taste/data/collections/<name>/tags.json` (`{style: [image numbers]}`), then
   `scripts/build/collection_styles.py <name>` measures palettes and copies 8 exemplars per style, the style files
   are written, and `scripts/build_taste.py` rebuilds `taste/taste.json`.
5. **Test**: 2–3 Codex images per new style, rated in the web app; distil after ~20 ratings.

### Make your own taste
Fork the repo, create an empty `taste/styles/` folder, and run `ingest.py` on your own folder. With no styles yet, every image
goes to the "new" sheets, and Claude Code (or you) tags them and proposes your first styles. Your reference images
stay on your machine (`taste/` and `generated/` are git-ignored); keep your styles in a private repo of your own
if you like, cloned as `taste/`.

## Codex route (ChatGPT plan, no API key, no bill)
Claude Code owns the taste; Codex CLI only generates. One fresh `codex exec` per image. Images, the run log and
ratings stay on my laptop in `generated/codex/` (git-ignored). Run everything from the project root.

| Step | Command |
|---|---|
| **The web app: start runs, remix, rate, leave notes for Claude** | `.venv/Scripts/python -I scripts/app.py` → http://127.0.0.1:8777 (`--dry-run`: every run and text job spends nothing) |
| Fresh subjects or a rewritten prompt (what the web app asks Codex) | `.venv/Scripts/python -I scripts/codex_text.py subjects --style S --n 4 [--hint "..."]` or `rewrite --prompt "..." --change "..."` |
| A style edit proposal (what the web app's "Change the style" asks Codex; nothing is written) | `.venv/Scripts/python -I scripts/codex_text.py style --style S --change "..."` (add `--images a.jpg b.jpg` to shift it towards pictures, and `--widen` to only add what they bring; words then optional) |
| Notes Marc left in the web app ("process my app notes") | `.venv/Scripts/python -I scripts/notes.py`, then `notes.py done <id> "<answer>"` |
| Variations of an image I like (3, or `--n 4`) | `.venv/Scripts/python -I scripts/variations.py <image> --style S [--subject "..."]` (no `--style`: prints the top-3 guess) |
| One image from a style and subject (e.g. for a text) | `.venv/Scripts/python -I scripts/codex_run.py gen --out generated/codex/<batch> --name <name> --style <style> --subject "..." [--ratio wide\|square\|portrait] --mode text` |
| **Batch with fresh subjects, mixed looks and one wildcard per style** | Claude writes `generated/codex/<batch>/subjects.json` (`{style: [subjects]}`), then `.venv/Scripts/python -I scripts/batch.py --out generated/codex/<batch> --subjects generated/codex/<batch>/subjects.json [--styles a,b] [--dry-run]` |
| Contact sheet of a batch | `.venv/Scripts/python -I scripts/sheet.py generated/codex/<batch>` |
| How a style's next runs lean (from the thumbs) | `.venv/Scripts/python -I scripts/leaning.py <style>` |
| Rate (numbers from the sheet) | `.venv/Scripts/python -I scripts/rate.py <batch> 1=up 2=down:too-busy 3=down:dark` |
| Ratings since the last distil | `.venv/Scripts/python -I scripts/rate.py status` |
| Distil (every ~20 ratings) | In the web app: Overview → **Distil** (Codex proposes, you apply). By hand: `.venv/Scripts/python -I scripts/distil.py`, Claude proposes, `build_taste.py`, then `distil.py --mark` |
| Allowance now | `.venv/Scripts/python -I scripts/codex_run.py read` |

Variations change one thing each: palette, subject, composition (and mood with `--n 4`). The seed is attached as a
reference and the model follows it closely. Each run logs tokens, five-hour and weekly allowance (read from
Codex's session log, never typed) and the real pixel size to `generated/codex/runs.csv`.

### Allowance (measured 13 Nov 2026, ChatGPT Plus)
- Native size **1672 × 941** (16:9); the image tool has no size option. About 60 s and ~95k tokens per image
  (mostly cached context), ~116k with a reference image.
- 4 images moved the five-hour allowance from 0 to 2 % and the weekly from 33 to 33 %. Codex reports whole
  percentages, so: five-hour ≈ 0.25–0.75 % per image (≈ 130–400 per five-hour window); weekly < 0.25 % per image,
  so **at least ~400 images a week, ~1,700 a month**, if nothing else used Codex. The weekly allowance is shared with
  other Codex work, so in practice: budget 10 % of the week for images = **at least ~40 a week, ~170 a month**.
- The figure firms up as `runs.csv` grows; recompute after ~20 images.
- **Remeasured 20 Nov 2026:** 690 images in 7 days with the weekly allowance at only 35 %, so ≤ 0.05 % of the
  week per image (≥ ~2,000 a week if nothing else used Codex). 10 % of the week for images ≈ **200 a week**; the
  web app's budget warning (`WEEK_BUDGET` in `scripts/app.py`) now uses 200.
- **Remeasured 23 Nov 2026:** the week of 16–23 Nov reached 100 % of the weekly allowance (~1,000 images plus
  other Codex work); after the reset, 37 images used 4 %, so **~0.1 % of the week per image** (~1,000 a week at
  most). The cost block no longer uses a fixed image budget: it counts images since Codex's own weekly reset, measures
  % per image from `runs.csv`, and warns when a run may reach 100 %.
- **Remeasured 23 Dec 2026, after naming the model per job** (`scripts/codex_models.py`): new images run on
  `gpt-6-luna`, remixes and variations on `gpt-6.2-sol`, both at low effort, with only the image tool loaded.
  2–3 model calls per image (was 4). 18 Luna images moved neither the five-hour nor the weekly meter; 6 Sol remixes
  moved the five-hour window by 3 % (about 0.5 % each). Text credits per image: Luna ~0.05, Sol ~0.95 (before: ~1.0
  on Sol, ~2.8–3.3 on Astra). `runs.csv` and `text-runs.csv` now log `model` and `credits`; the credits leave out the
  picture itself. To try another model for images: set `TASTE_CODEX_MODEL`.

## Regression check (26 Nov 2026)
A Playwright suite (pytest-playwright, `requirements-dev.txt`) tests the whole web app after every commit, in the background.
- `.venv/Scripts/python -I scripts/e2e.py` tests the last commit (HEAD); `--working` tests the files as they are now
  (use it before committing a change to `app/` or `scripts/`); `--serve` starts the copy and prints its address so you
  can look at it; `--sabotage` and `--fake-route` break the copy on purpose to prove the suite notices.
- It unpacks `git archive HEAD app scripts tests` into a temp folder, writes invented styles, pictures, runs and ratings
  there (`tests/fixtures/make_fixtures.py`, nothing copied from the real folders), and starts the app with `--dry-run` on
  a free port from 8795 up, with a fake home folder (so `~/.taste` and `~/.codex` are not the real ones).
- `tests/e2e/`: the route guard (reads the `pages` map in `app/js/main.js`), every page, the main actions, stale state,
  widths. Takes 10–20 minutes.
- The post-commit hook (`scripts/gallery_sync.py --install-hooks` installs both hooks) runs `e2e.py --hook`: only for
  commits touching `app/`, `scripts/` or `tests/`; one run at a time, later commits are covered by one more run; results
  in `generated/e2e/` (git-ignored): `last.json`, `e2e.log`, screenshots of failures per run.
- The check runs the app with its ComfyUI and Ollama addresses pointed at a dead port (in the copy only), so no model on
  this laptop can be reached or started. It also ran into a real, small race: a read of a JSON file (for example the notes)
  that lands while the app swaps that file in can answer 500 on Windows; the tests retry that read.
- Reports: SessionStart hook (`.claude/settings.json`, `e2e.py --status`) for Claude; the chip in the app; an email
  through `send-mail.mjs` on a new break and on the fix.
- Coverage guard (27 Nov 2026), so the check does not quietly cover less as features land: `tests/e2e/coverage.json`
  names, for every write route (POST / PUT) in `scripts/app.py`, the test that clicks it, or `"skip: <why>"`.
  `scripts/coverage_guard.py` checks in a second that every write route and every page has an entry and that the named
  tests exist; the pre-commit hook runs it on commits touching `app/`, `scripts/` or `tests/` (skip once with
  `git commit --no-verify`). `tests/e2e/test_9_coverage.py` closes the loop in the full suite: every route named as
  tested was really sent during the run (the requests are recorded, `hits.json` in the run folder). On 27 Nov 2026,
  10 of 39 write routes are tested, 11 are skipped because they reach outside the laptop (Codex, Cloudflare, the public
  gallery, Explorer) and 18 say `not tested yet`: that list is the backlog.

- **20 Dec 2026** – Run now says what is happening: the row waiting for the image being made to finish reads "Starts next, once the image being made is done", and the run going has its Pause greyed out while it makes way (`app/js/job.js`, Guide). Undo: `git revert` this commit.
- **20 Dec 2026** – [`docs/progress.html`](docs/progress.html) brought up to date: 8 Nov to 20 Dec (212 commits), newest week first, what became of the 15 Nov ideas, and a link to the local usage report instead of usage numbers (the usage log stays on the laptop). Undo: `git revert` this commit.
- **20 Dec 2026** – Large view: flicking past an image no longer throws an error now and then. When the request for **How it got here** or **More like this** of the image left behind was cancelled while its answer was still arriving, `api()` turned the cancel into an empty answer, and **How it got here** saved and drew it ("Cannot read properties of undefined"). A cancel now stays a cancel (`api()` in `app/js/api.js`), and a reply with no steps is never saved (`app/js/history.js`). The regression check now names the file and line of an uncaught page error (`tests/e2e/conftest.py`). Found by `test_large_views_keep_the_header`, which failed about 1 run in 3. Undo: `git revert` this commit.
## Changelog
- **2 Jan 2027** – **The regression check's run time is right everywhere** (Marc). It takes 10–20 minutes, not 2: corrected in this README, the help and the failure message of `scripts/e2e.py` (text only, the check itself is the same). `CLAUDE.md` was corrected in `98365fd`. Undo: `git revert` this commit.
- **2 Jan 2027** – **Wallpapers: no broken picture while the small copies are made**. The page could ask for a small copy at the moment the background pass was making the same one. Windows refuses to replace a file another thread has open (`PermissionError` in `os.replace`), so the one that lost answered 404, and could also write "could not be read" over a good picture for good. Each small copy is now made, and read, by one thread at a time (`process()` and `thumb()` in `scripts/wallpapers.py`). This was the on-and-off failure of `test_rate_a_wallpaper_and_take_it_back`. New test: `test_a_small_copy_asked_for_by_many_at_once_is_made_once`. The server restarts by itself when nothing is running. Undo: `git revert` this commit.
- **2 Jan 2027** – **Retry with ChatGPT goes on by itself** (Marc). The button on Batches that retries every blocked image gave each one try and stopped. Its runs now carry `auto_tries`, so what is blocked again follows the same steps as any run: up to 4 more tries at the end of the queue (the click is the first of 5), then a model on the laptop. Left for Marc as before: a prompt that may show a minor. **Retry once** on a tile stays one try. Tests: `test_blocked_line_links_to_the_tile_and_retries_with_chatgpt`, `test_retry_with_chatgpt_goes_on_by_itself`. The server restarts by itself when nothing is running; then reload the page. Undo: `git revert` this commit.
- **2 Jan 2027** – **Automatic tries go to the end of the queue** (Marc). What a run could not make was tried again right after it, ahead of the runs that were waiting. Now `auto_retry()` in `scripts/app.py` puts every try, and the laptop run after the last one, at the end, so the other runs go on first. The tile says "Queued: trying again, 1 of 5" and the message says where the tries are. A run added later goes after the tries already waiting; ↑ Up / ↓ Down still move them. Test: `test_the_runs_that_wait_go_first`. The server restarts by itself after the current run; then reload the page. Undo: `git revert` this commit.
- **2 Jan 2027** – **Model, not Made with, where you choose it** (Marc). The row in Remix and New run is now called **Model**, a noun like its neighbours; "Made with" stays on finished images, where it is true. The messages that point to the row say so too. Tests: `test_remix_opens_calm`, `test_rarely_used_parts_are_closed_rows_that_say_their_value`. Reload the page to get it. Undo: `git revert` this commit.
- **2 Jan 2027** – **Remix of a repaired image works after an earlier repair was removed** (Marc). A repaired image's own prompt only says what to repair, so Remix, Redo and Copy for Midjourney walk back to the scene it started from. Removing a repair in the middle took its `run.json` to the Bin, and Remix said "this image has no prompt on record". `drop_emptied_batch()` in `scripts/app.py` now keeps what a removed batch was made from in `generated/codex/sources.json`, and `source_of()` reads it. Test: `test_a_repair_of_a_removed_repair_still_finds_its_scene`. Undo: `git revert` this commit; `sources.json` can stay or go.
- **2 Jan 2027** – **ComfyUI starts without a window** (Marc). `ensure_running()` in `scripts/local_run.py` asked for no window and for a detached process; Windows then drops the first, and a terminal stayed open as long as ComfyUI ran. Only "no window" is left. It counts from the next time ComfyUI starts. Undo: `git revert` this commit.
- **2 Jan 2027** – **Wallpapers, a new page** (Marc). Every picture in the wallpaper folders on Google Drive in one grid, read live and never written to, with the Gallery's thumbs. Pictures new to taste and unrated come first. A rating goes to its own file, `generated/codex/wallpaper-ratings.csv` (same columns as `ratings.csv`, which is not touched), and counts on Overview and in Suggestions for the closest style that is on, guessed by colour and layout. Codex gets words only (the why, shape and main colours), never a picture. The folders are named in the git-ignored `generated/codex/wallpaper-sources.json`; 480 px copies are made once in `generated/wallpapers/`. New: `scripts/wallpapers.py`, `app/js/wallpapers.js`. Tests: `test_8k_wallpapers.py`. Reload the page after the server restarts. Undo: `git revert` this commit.
- **2 Jan 2027** – **Blocked and failed images are tried again by themselves** (Marc). When a run from the app ends, `auto_retry()` in `scripts/app.py` queues what it could not make right after it, by reason: a blocked finished image gets up to 5 more ChatGPT tries (52 of 112 such tries worked so far), a refused prompt none (11 of 139), a timeout or unknown reason 2; then Z-Image on the laptop, or FLUX local when the image starts from another one. A usage limit keeps its automatic resume, and tries cut short by it or by Pause go on afterwards (`auto_pending` in run.json). Left alone: a prompt that may show a minor, a run where every image failed without a reason (signed out, offline), retries clicked by hand, and runs started from chat. The tile says "Trying again, 2 of 5" or "Making it with Z-Image"; only the last try reports. A retry now keeps its jobs in `.retry-jobs.json`, so it no longer overwrites what Resume needs. Tests: `test_9zc_auto_retry.py`. The server restarts by itself after the current run; then reload the page. Undo: `git revert` this commit.
- **2 Jan 2027** – **B opens Fix the body** (Marc). In the large view of a batch and of the Gallery, <kbd>B</kbd> opens the same small dialog as More → Fix the body…; the key shows in the menu and in the list of keys. Test: `test_b_opens_fix_the_body`. Reload the page to get it. Undo: `git revert` this commit.
- **2 Jan 2027** – **Remix: Ctrl + Z works in your words** (Marc). Every letter redrew the window with a new text field, and a new field has nothing to undo. The field now stays through every redraw, and an idea you click can be undone too. Test: `test_ctrl_z_works_in_your_words`. Reload the page to get it. Undo: `git revert` this commit.
- **2 Jan 2027** – **Remix: Shape names the original's shape** (Marc). **Same as the original** did not say what that was. The folded row now reads, for example, **Wide, same as the original**, the button **Same as the original (wide)**, and the line under it what the new images get (16:9, 4:5, 1:1 or Teams 1920 × 1080). Test: `test_same_as_the_original_says_which_shape`. Reload the page to get it. Undo: `git revert 2f92d12`.
- **1 Jan 2027** – **Remix: three choices on one line, always in view** (Marc). **How close to the original**, **How many images** and **What changes** now sit side by side; What changes was a row you had to open. The lines under them say what your picks mean, and One per image / Both in every image shows when Scene and Framing are both on. On a phone they stack. The tip about Adjust for colours and light moved to Scene's tooltip. Tests: `test_9w_calm_remix.py`. Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **Check: the recipe edit test waits for the new version.** Since Save shows the new words at once, the Versions list follows a moment later; the test read both together and failed on a busy laptop. The app did not change. Undo: `git revert` this commit.
- **1 Jan 2027** – **Saving a style answers the click at once** (Marc). Save on a style's page looked dead until the style was written: an old rule hid every spinner on that page. Now the button says **Saving…** with a spinner, the text is locked meanwhile, and the new words show as soon as they are saved, without waiting for the rest of the page. The same for **Restoring…**, **Applying…** in Change the style and in Suggestions (which had no signal at all), and **Undoing…** after Undo. If it fails, the button and your words come back. `busy()` in `app/js/ui.js`. Tests: `test_every_save_answers_the_click_at_once`, `test_restore_answers_the_click_at_once`. Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **Edit in Suggestions** (Marc). Each part Codex proposes on Suggestions has the same **Edit** as in Change the style: its words as text, the changes marked below, **Undo my edit** to go back. Apply saves the edited words; it waits, and says why, while a part is empty, a line is over 600 characters or nothing would change. The tick stays, and unticking or looking at another page loses nothing. While Codex is still working, the page no longer redraws under a text box you are typing in. Tests: `test_9zb_edit_suggestion.py` (also the first for `distil/run` and `distil/decide`). Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **New run: the limits panel no longer slips sideways.** The arrow beside "See the limits" stuck out up to 3 px while it turned, so for a moment the panel could scroll sideways; that is also why `test_meter_and_warning_before_a_run_that_will_not_fit` failed now and then. The arrow now stays inside its row (`app/app.css`). Test: `test_the_turning_arrow_never_widens_the_panel`. Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **Edit a style's recipe yourself** (Marc). On a style's page, **Edit** beside Recipe turns every part into text in place; Save makes one new version with Undo, Cancel can be taken back, and unsaved words stay while you look at another page. In **Change the style**, each part Codex proposes, and each line it adds from pictures, has its own **Edit** before you apply (until now you could only tick or untick it). Save and Apply wait, and say why, while a part is empty or a line is over 600 characters. Also fixed: applying a change cut any list line over 300 characters, even one you had not touched; the limit is now 600 (`LINE_MAX` in `scripts/app.py`; needs a server restart, the rest only a reload). Tests: `test_9za_edit_recipe.py`. Undo: `git revert` this commit.
- **1 Jan 2027** – **Remix: a Shape row** (Marc). A fifth folded row: **Same as the original** (as before), Wide, Teams, Portrait or Square, one for the whole remix. A shape picked on its own changes nothing else. Also fixed: FLUX and the laptop models made every remix, redo, fix and retry wide, whatever the original's shape, because the job never told them the size; each job now carries its shape (`prompt_shape()` and `image_shape()` in `scripts/app.py`). Tests: `test_shape_is_a_row_and_goes_with_the_remix`, `test_every_job_carries_its_shape`. The server must restart to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **New run is simpler** (Marc). What is rarely changed is now a closed row that says its value, as in Remix: **Subjects** (then one row per style), **Options** (wildcard, examples, name) and **Made with**. **This run** says three things: how many images, how long, and whether a limit is near; a click on that line opens the meters. Start is always in the window: pinned on the right, or in a bar at the bottom on a window under 1000 px. Gone: the page's intro, the share of the five-hour window, the images made this Codex week, the "Codex's own log" note, the line about Batches, the long hints (the shapes have tooltips, Experimental explains itself when on) and Remove on a style's card (click its chip). Test: `test_9z_simpler_new_run.py`. Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **Regression check: no more false alarms after some commits.** A commit made with a temporary git index handed that index on to the check, so the style backup tests wrote to the wrong one and eight failed (`db8bc37`). `scripts/e2e.py` now drops git's own settings before it starts. Undo: `git revert` this commit.
- **1 Jan 2027** – **A run no longer stops at blocked images** (Marc). Two blocked images in a row ended a remix, and the images after them were never tried. Now every run (batch, remix, variations) goes on to the end and leaves the blocked or failed images in the batch to retry. Only a used-up usage limit ends a run, at the first image it refuses; the rest waits for the reset as before. The message at the end says how many were blocked and why others failed, in place of "The run stopped as the repo rules say". Tests: `test_9y_run_goes_on.py`. The app restarts by itself once nothing runs; then reload the page. Undo: `git revert` this commit.
- **1 Jan 2027** – **Remix: a tooltip on Close, Loose and Wild** (Marc). Each says what the model works from (your picture, or only the prompt) and when to pick it, so you can tell before you pick. Also, a tooltip closed by a click no longer comes back when that click redraws the button under a still mouse (`app/js/tooltip.js`, everywhere). Test: `test_each_level_has_a_tooltip`. Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **Remix: your words show once** (Marc). Opening **Words and ideas** puts the cursor in the text field. A row says its value only while it is closed (all four rows), so typed words no longer show three times, and the line next to Make that repeated every choice is gone; the cost stays there, with the note that Codex looks at the picture first when an image has no prompt. Test: `test_words_open_ready_to_type_and_show_once`. Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **One tooltip for every hint** (Marc). The browser's own small box is replaced by a dark tooltip with an arrow, in the look of Bootstrap's: after a short rest of the mouse, at once along a row, and on keyboard focus too; a click or Esc closes it, and over a large picture it leaves after 4 seconds. It is placed by [Floating UI](https://floating-ui.com) 1.8.1 (MIT), kept in `app/vendor/`; `app/js/tooltip.js` reads the plain `title` attributes, so new hints need no extra code. A button that is off now shows its hint too, so it can say why. Test: `test_9x_tooltip.py`. Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – Large view: **More like this** (by colour and framing) is removed from the batch and the Gallery view (Marc). **How it got here** and its **← Previous image** stay. Gone with it: `app/js/similar.js`, `scripts/similar.py` and `GET /api/similar`; the cache `generated/codex/.look-index.json` is no longer used and can be deleted. Also fixed: **Set style** right after stepping back to an image could throw an error in **How it got here** (its saved steps were emptied before they were drawn). Reload the page to get it. Undo: `git revert` this commit.
- **1 Jan 2027** – **Remix: several levels at once** (Marc). **How close to the original** takes one level or more, such as Close and Wild; the number of images is made for each, so 4 images at two levels is 8 (times the models, as before). All levels go in one batch, side by side, with the level in each image's name; the label says "How many images of each", and the footer line, the cost, the daily-limit warning and Make count them all. With no level picked, Make waits and says why. The three are chips now, like the other pick-several choices. Reviewed prompts are written per level. `close` in `api/remix` and `api/remix/plan` is one level or a list; one level works exactly as before. Needs a server restart. Test: `test_9w_calm_remix.py` (`test_several_levels_multiply_the_images`, `test_several_levels_in_the_plan`). Guide: Remix. Undo: `git revert` this commit.
- **1 Jan 2027** – **A calmer Remix window** (Marc picked board B; UX review F-009). It showed 55 controls at once; now **How close** and **How many** are in front (opens on Close and 4 images) and **What changes**, **Move**, **Words and ideas** and **Made with** are rows that say their value, one open at a time. The footer stays in view with one line on what will be made, the cost and Make. Three levels that differ in what the model gets: **Close** sends the picture, **Loose** draws the same prompt again without it, **Wild** gives every image its own bold turn and no longer says "keep everything else" (Balanced is gone; an older request that says it counts as Close). **Scene** (was Subject) and **Framing** (was Composition) are the two changes; Palette and Light left Remix, since Adjust has them. Ideas are one flat list, 12 at random and **See more** for all 92, without colour ideas; an idea with a comma in it can now be taken out again. The tiles of "What you'll get" became the footer line. Picking a move no longer changes the level. Copy for Midjourney and the gallery read the new Wild prompt. Needs a server restart. Tests: `test_9w_calm_remix.py`, and the Remix steps of `test_2_actions.py`, `test_8f_remix_move.py`, `test_9e_flux_dev.py`, `test_9g_image_day.py`. Guide: Remix, and three recipes that described older controls. Undo: `git revert` this commit.
- **31 Dec 2026** – **Filter styles in New run no longer types backwards** (Marc: "ink" became "kni"). Each letter redraws the form, and the new field got the focus back with its cursor at the start; the redraw now puts the cursor back where it was. The search fields in Gallery, Batches and Styles were checked and never had it. Test: `test_9v_typing.py`. Reload the page to get it. Undo: `git revert` this commit.
- **31 Dec 2026** – **Copy for Midjourney** (Marc). In both large views, under **Copy prompt** (was Copy): **Short** (scene, medium, light, framing, mood, colours) and **Long** (every style note too). The prompt becomes plain description: no labels, no sentences about the seed, hex colours as words, `--ar` from the image's size, and the short, safe items of the Avoid list in `--no`. An image whose prompt never names its scene (made from a picture) gets it from the image it started from. Rules only, no AI (`scripts/midjourney.py`, `GET /api/midjourney/<batch>/<name>`, `app/js/midjourney.js`); at most 4,096 characters. Not tried in Midjourney itself. Needs a server restart. Test: `test_9u_midjourney.py`. Guide: Large view. Undo: `git revert` this commit.
- **31 Dec 2026** – **Teams, a new shape in New run** (Marc). A background to sit in front of on a call: the prompt keeps the centre and lower middle calm and puts the subject and detail at the sides and upper corners. It is saved at exactly 1920 × 1080 on every route (a plain resize; FLUX and local images also lose about 1.6% at the edges). Its wildcard changes light, mood or palette only, and Remix, Redo and Fix the body keep it a Teams image. Mixed does not include it. Undo: `git revert` this commit.
- **31 Dec 2026** – **Bigger images from FLUX and the laptop models** (Marc). Cloudflare and the local models now make wide 1344 × 768 (was 1024 × 576) and portrait 896 × 1120 (was 816 or 832 × 1024); square stays 1024 × 1024. Cloudflare bills anything up to 1 MP the same, so its free images a day do not change; a laptop image takes longer. The same prompt and seed give a different picture than before. The hourly check that FLUX is back is now counted as ~104 neurons. Undo: `git revert` this commit.
- **31 Dec 2026** – **Public history rewritten** (Marc). The private styles folder and one early prompt pack are no longer in this repo's
  past commits, so every commit has a new ID; the IDs in this file, the UX findings and two test comments were updated. No current file
  was removed. An older clone should be cloned again, not pulled. Undo: none on GitHub; a full local backup from before is kept.
- **31 Dec 2026** – **The app has a tab icon** (Marc). Four small boxes in the app's rating and switch colours on a dark tile, so its tab is easy to find among others: `app/favicon.svg`, linked in `app/index.html`. A reload is enough. Undo: `git revert` this commit.
- **31 Dec 2026** – **Change the style, with pictures: the same messages as New style** (Marc). A line under a picture that is under 256 px or past 1:6, and the message over 8 pictures names the files left out. Both dialogs now share one piece of code (`readPicture`, `pictureNote`, `toastLeftOut` in `app/js/newstyle.js`). Test: `test_change_the_style_says_what_is_small_and_what_was_left_out`. Guide: Change the style. The code went in with `71d3373` (Remix, smaller move pictures), committed at the same moment. Undo: put `app/js/newstyle.js`, `app/js/styleedit.js` and the two tests back to `9e78e3f`; reverting `71d3373` undoes the Remix change too.
- **31 Dec 2026** – **Smaller move pictures in Remix** (Marc). Each move is now a small picture beside its name, not a card with the picture on top: the 12 moves take 129 px instead of 305 on a computer, 264 instead of 588 on a phone. Test: `test_8f_remix_move.py`. Undo: put `app/app.css` and `tests/e2e/test_8f_remix_move.py` back to `9e78e3f`; reverting `71d3373` undoes "Change the style, with pictures" too.
- **31 Dec 2026** – **Fix the body… on every image** (Marc, from four app notes about broken arms and legs). Redo, fix the body shows only on thumbs-down images and makes a new picture, so a liked image with a third arm had no way to be repaired. Under More in both large views: click a common fault or type what is wrong, and one new image is made from the picture with only that part redrawn (`kind: fix` on `POST /api/run`, ChatGPT, or FLUX local while Local only is on; prompt `BODY_FIX` in `scripts/codex_run.py`, no style notes, so nothing is restyled). A later Redo or loose Remix of a repaired image starts from the scene of the original. Also: the **double exposure** idea under Anything else? in Remix is gone. Test: `tests/e2e/test_9r_fix_body.py`. Guide: Large view, Gallery. Undo: `git revert` this commit.
- **31 Dec 2026** – **Moves in Remix: seven new, four gone** (Marc). New, all worded to stay realistic: **Latent-space motion**, **Photorealism**, **Model as medium**, **Synthography**, **Neo-surrealism**, **Human in the loop**, **The counter-current**. Five come from the movements in the AI art atlas; the idea behind each is turned into something a picture can show. Removed: Hidden image, Scale play, Material swap, Double exposure (images made with them stay, and so does the "double exposure" idea under Anything else). The Dissonant figure card and the new cards have an example picture (`generated/codex/2026-12-31-moves/`, local only). Server: `REMIX_MOVES` in `scripts/app.py`; needs a server restart, which it does by itself when nothing runs or waits. Guide, tests `test_remix_with_a_move`, `test_the_new_moves_and_the_removed_ones`. Undo: `git revert` this commit.
- **31 Dec 2026** – **Nine small UX findings fixed** (UX review, F-007, F-008, F-010 to F-016). **New style from images, Fork and Merge**: an empty field says **Needed**, and the footer with the reason and the button stays in view. **New style from images**: a line under a picture that is under 256 px or past 1:6, and the message over 8 images names the files left out. **Batches**: when the list can't be read, the heading stays, the page says nothing is lost and offers **Try again**. **Words**: no folder paths or tool instructions in New run, Batches or Gallery; "Allowance not known right now" with the reason behind a click. **Contrast**: archived styles, small counts, the large view's arrows and the key hints on pressed thumbs are 4.5:1 or more, quiet by colour instead of opacity. **Screen readers and voice control**: tiles are named by the words they show; roles fixed on reference strips, quick picks and More like this. **Slow load**: the page says Loading… before the scripts arrive. Fixed as well: More like this answered with a server error when an image was removed while it was measured, and it and How it got here with a "no image" error when it had just gone (the regression check caught both). `scripts/app.py` needs a server restart, which it does by itself when nothing runs or waits. Test: `tests/e2e/test_9q_small_ux_fixes.py`. Undo: `git revert` the commit "image just removed", then `5b01927`.
- **31 Dec 2026** – **Styles page feedback** (Marc). Styles shows each style's 4 newest images beside its name (under it on a narrower window), names its columns, and **New style from images…** is the filled button. A style is **renamed** on its page (click the name; Undo in the message and in Versions): only the shown name changes (`POST /api/style/rename`). **Copy prompt** beside Recipe copies the ready prompt, of the version on screen. **All images in the gallery** sits above Note for Claude…. New run and Gallery share one style picker (`app/js/stylepicker.js`): newest created style first, or A–Z, remembered; the Gallery shows the newest 16 and the picked ones, then Show all. Fixed: the Gallery's chips were squeezed by an unused `.tag` rule. Needs a server restart, which it does by itself when nothing runs or waits. Tests: `tests/e2e/test_9p_styles_feedback.py`. Undo: `git revert` this commit (renames made with it: Undo them first, or keep them).
- **31 Dec 2026** – **UX review: Marc's 8 decisions carried out.** The review is training as well as upkeep: Marc names his own top 3 before he sees the findings, a design is built only with a "Marc picked" line, and a finding closes only after the capture and axe run again on its flow (`CLAUDE.md`). All 13 findings not marked closed were re-checked in the running app: F-006 is closed, F-013 is partly fixed, 11 are open, and F-015 goes from severity 1 to 2 (`ux-audit/findings.json`, `report.md`). `ux-audit/run_audit.py` takes `--flows`, `--widths` and `--out`. Undo: `git revert` this commit.
- **31 Dec 2026** – **Adjust…** in both large views (Marc, H-006, option B "All in sight"): basic editing of a finished picture without AI. The panel becomes sliders (Light, Colour, Palette, Crop, Finish), a divider compares with the original, and **Save as new image** makes a new image in a batch of its own (`<today>-<name>-adjusted`) with the original's style and prompt, no thumb and route `own` (no model, no allowance); the original file is only read. Palettes are the first five colours of the styles that are on, five fixed ones per picture. The preview and the saved file come from the same shaders on the graphics card (`app/js/adjust-image.js`): they differ by less than 1 level in 255, and a slider move takes 3–6 ms at 1672 × 941. Not in it yet: free crop and a layout of its own at 768 px (there the panel goes below the picture and scrolls). New: `app/js/adjust.js`, `POST /api/adjust` (`save_adjusted` in `scripts/app.py`, needs a server restart, which it does by itself). Guide: Large view. Test: `tests/e2e/test_9o_adjust.py`. Undo: `git revert` this commit (images already saved stay).
- **31 Dec 2026** – **Public gallery: restart gap closed, random order** (Marc). An update cut short by a shutdown no longer blocks the next one for 15 minutes: `scripts/gallery_sync.py` holds its lock through Windows, which drops it when the process ends, so the app updates the site when it next starts. The public gallery shows its pictures in a new random order on each visit; the large view's arrows and the style filter keep that order, and Evolution keeps time order (`docs/index.html` in `taste-gallery`). Test: `tests/e2e/test_9m_gallery_live.py`. Undo: `git revert` this commit, and the gallery's "random order" commit, then `gallery_sync.py manual`.
- **31 Dec 2026** – `CLAUDE.md`: while live updates are on, a sync also updates the live gallery site, with published images only (Marc). Undo: `git revert` this commit.
- **31 Dec 2026** – **One page per style** (Marc, layout C "Fixed rail"). `#/styles/<style>` shows one style in one place: name, On / Off, rate, buttons, palette and starting pictures stay in view on the left; examples, Up and Down, recipe, how new runs lean, versions (View, Restore, Fork from here, Undo) and runs on the right. The Styles list only lists; Back returns to the same spot and search. The **Taste page is gone** and its old links open the style's page; a style that no longer exists says so. Gone with the old history panel: the chart of 👍 per batch and the 👍 / 👎 / ★ columns of its runs. Fixed: a style's starting pictures and its lock reason went missing the second time its history was read (`scripts/app.py`, needs a server restart). New: `app/js/stylepage.js`; removed: `app/js/taste.js`. Test: `tests/e2e/test_9n_style_page.py`. Guide: Styles, A style's page. Undo: `git revert` this commit.
- **30 Dec 2026** – **The public gallery updates itself** (Marc). With live updates on (`scripts/gallery_sync.py --switch on`; off until then), each local export is also sent to the live site with the Vercel CLI and read back: it counts as live only when the site lists the same images. ◉ Published says when it was updated, or why not, with **Try again**, and names any published image that can't go up; a change made during an update or just before a restart still gets there. The site shows **only published images**: the thumbs-up examples on Evolution are gone. A subject that quotes style text now goes out without its caption instead of stopping every export, and a commit hook no longer makes the export work on the wrong git repo. Routes: `GET /api/gallery-site`, `POST /api/gallery-site/retry`. Tests: `tests/e2e/test_9m_gallery_live.py`. Guide: Gallery. Undo: `gallery_sync.py --switch off` stops the live updates; `git revert` this commit for the rest.
- **30 Dec 2026** – `CLAUDE.md`: the app commits and pushes style changes by itself; sessions no longer commit them by hand (Marc). Undo: `git revert` this commit.
- **29 Dec 2026** – Fixed: the **Guide scrolled sideways on a phone**: a long folder path in the Undo table could not break, so the table was wider than the screen (6 px at 390 px, 36 px at 360 px with Android's Roboto). Code text in the Guide's tables now wraps. `requirements-dev.txt` also lists `matplotlib`: `scripts/features.py` needs it to measure a palette from pictures, and without it the app silently keeps Codex's palette (three tests failed on a fresh install). Test: `test_no_sideways_scroll`. Undo: `git revert` this commit.
- **29 Dec 2026** – New move in Remix: **Dissonant figure** (Marc, from an article by HalfJourney Lab). The whole scene shares one rhythm and one single figure or object quietly breaks it, small and unexplained, so the eye stops there and looks for the story. It is the last card in the Move row until you pick it more often. The card shows its name alone until a `generated/codex/*-moves/dissonant-<style>.png` exists. Server: `REMIX_MOVES` in `scripts/app.py`. Guide, test `test_the_dissonant_figure_move`. Undo: `git revert` this commit.
- **29 Dec 2026** – **Style changes back themselves up** (Marc): every style change made in the app (apply, undo, restore, new, fork, merge, suggestions, pictures, On / Off) becomes one commit in the private style repo, is merged with what is new there and pushed, by itself and in the background, so Apply is as fast as before. Each commit holds only that style and a `taste.json` rebuilt from exactly the committed styles, so another session's staged or unsaved work never rides along; never a force-push. Offline or on a conflict the commits wait and nothing in the folder is touched; it tries again with the next change, at app start and every 10 minutes, and a chip in the header speaks only when it stays stuck. New: `scripts/style_save.py`, `app/js/backup.js`, `GET /api/style-backup`; Evolution and the public site leave these commits out, since the app's log already has each change. A dry run never commits. Tests: `tests/e2e/test_9l_style_backup.py` (throwaway repos). Guide: header, Behind the scenes. Undo: `git revert` this commit (commits already made in the private repo stay).
- **29 Dec 2026** – **Set style…** in both large views: an image with no style shows it where the heading said "no style". Click a style and the image has it, with every other image of the batch that has none (a tick, on by default); an existing style is never overwritten. The style goes on the `runs.csv` rows and, in place, on past ratings, so old thumbs count for it with their date and why unchanged; an image rated Up becomes an example. **Undo** sits in the message for 10 s. An added picture gets a `runs.csv` row with route `own`, which no model or image limit counts. Routes: `POST /api/image/style`, `/api/image/style/undo`. Tests: `tests/e2e/test_9k_set_style.py`. Guide: Large view, Remix, Behind the scenes. Undo: `git revert` this commit (styles already set stay).
- **29 Dec 2026** – Notes for Claude: **the answer shows under the image** where the note was left, in both large views (nothing shows on an image with no note; an open note reads "Waiting for Claude"). The note dialog, its message and the Overview card no longer tell you to say "process my app notes" (the phrase still works; no Copy button). `scripts/notes.py --status` prints one offer line for a session start, silent at zero; a SessionStart hook in `.claude/settings.json` runs it, so a session here offers to go through open notes. Test: `test_note_and_answer_show_on_the_image`. Undo: `git revert` this commit.
- **29 Dec 2026** – Codex text answers asked for at the same moment no longer mix: two calls that started in the same millisecond shared one answer file, so one style got the other's subjects and the other got "no answer". Each call now has its own file (`ask()` in `scripts/codex_text.py`). Test: `test_two_answers_at_once_stay_apart`. Undo: `git revert` this commit.
- **29 Dec 2026** – Taste: **New run** on a style card is now as tall as Change this style…, Fork… and Merge… beside it, with the same type size. It is a link, so it missed the size the cards give their buttons; the rule now covers both. Test: `test_style_card_buttons_are_one_height`. Undo: `git revert` this commit.
- **28 Dec 2026** – UX review H-005 (finding F-005), the last gap: **Up and Down span the whole panel** in both large views (batch and Gallery); they filled two thirds, a column left over from Almost. Publish and Remix stay in sight next to More (Marc's 22 Dec choice, newer than the board's "all in More"); their 44 px came in 5f84170. Test: `test_up_down_span_the_panel`. Undo: `git revert` this commit.
- **28 Dec 2026** – UX review H-004 (finding F-003): the **wait after Propose the style** now shows in the dialog body, at the top: a label (Codex is reading the images and writing the look), one bar, the seconds and "usually 30–60 s"; past 75 s it says it is taking longer than usual. Codex sends no progress, so the bar runs on a timer and holds near 90 % (board B; the named steps of board A would need a real signal). The images, name and notes are **locked** during the wait, and **Cancel** in the footer (or Esc) goes back to the form; Codex may still finish on the laptop, its answer is dropped. Test: `test_new_style_wait_shows_a_bar_locks_the_form_and_cancels`. Guide: New style from images. Undo: `git revert` this commit.
- **28 Dec 2026** – Large view, both on a batch and in the Gallery: **Publish, Remix… and More** (and Redo with its Run now after a thumbs down) are now **44 px tall**, with the same type size, and their outline is darker than an unpressed thumb's, so before a rating Up / Down is the strongest pair. Hover, keyboard focus and an open More still light up. The header's More and the buttons under grid tiles are unchanged. Test: `test_panel_buttons_are_44_px_and_quieter_than_the_thumbs`. Undo: `git revert` this commit.
- **28 Dec 2026** – UX review H-002 (finding F-002): when **Propose the style** fails in New style from images, the reason now **stays in the dialog**, beside the button, in plain words with the next step (Codex busy: try again in a minute; images too large: remove one or two; the app restarting: a few seconds; Codex's usage limit: its reset time), and says the images and notes are kept. The button reads **Try again**; the line goes at the next click. No more toast at the bottom of the screen that left after 8 s. Test: `test_new_style_error_stays_beside_try_again`. Guide: New style from images. Undo: `git revert` this commit.
- **28 Dec 2026** – **Change the style** with pictures can **widen** a style, and does so by default: everything in it stays word for word, colours too, and Codex only adds lines (new lights, framings, subjects), each with its own tick. The app accepts only additions from Codex, so today's lines cannot get lost. **Move it towards them** is the rewrite there was before. Tests: `test_widen_only_adds_lines_and_each_can_be_dropped`, `test_widen_drops_what_the_style_already_says`. Guide: Change the style, With pictures. Undo: `git revert` this commit.
- **28 Dec 2026** – UX review H-001 (finding F-001): **on a phone** (under 760 px) the header is taste, a menu button that names the page on screen, and New run pinned at the right; the menu holds all eight pages, the four main ones first. No page scrolls sideways at 390 px any more: the live queue row on Batches puts its buttons on a second line, Gallery tags wrap, and Styles shows name, switch and the thumbs-up rate. The 1920 / 768 width check now also runs at 390. Tests: `test_phone_header_is_a_menu_and_new_run`, `test_no_sideways_scroll[390]`. Guide: Header. Undo: `git revert` this commit.
- **28 Dec 2026** – UX review H-003 (finding F-004): the thumbs (grid and large view), Publish under a tile, the header links, More, New run and a message's close are now **44 px tall**, by padding: same row, same type size, the header is a little slimmer than before. Test: `test_targets_are_at_least_44_px`. Undo: `git revert` this commit.
- **28 Dec 2026** – `CLAUDE.md`: one **UX review** loop with a single start ("UX review" in Claude Code): open design replies first, then usage evidence, a scoped audit, boards in Claude chat, one build per finding, and a re-check that closes the finding. It replaces the "UX review of my usage" line. Undo: `git revert` this commit.
- **28 Dec 2026** – **Images today**: the cost block has a third meter, for Codex's daily image limit ("310 of about 480", with the reset time), and New run, Remix, Start again and Resume all say when a run won't fit. It informs and never blocks the start. The count is the app's own (`scripts/image_day.py`): Codex images in `runs.csv` since a fixed 24-hour window opened with its first image, which matches the one stop on record to the minute. "About 480" is learned: every stop is kept in the git-ignored `generated/codex/image-limit-stops.json`, the last two set the estimate, and two that differ by more than 20 % leave only the number made. Images made in ChatGPT itself are not seen. Guide, test `tests/e2e/test_9g_image_day.py`. Undo: `git revert` this commit (and delete that file).
- **27 Dec 2026** – `docs/progress.html`: week of 21 to 27 Dec added; counts, chart and Latest card brought up to date. Undo: `git revert` this commit.
- **27 Dec 2026** – Codex has a **daily image limit** of its own (24 hours), separate from the five-hour and weekly ones and not shown on ChatGPT's usage page. The app now names it on Batches, on the batch, on the tile and in the run panel, and reads its real reset time from Codex's error; before, it said only "Codex limit reached: resets later" and tried again after a guessed hour (Marc). Guide, tests `test_9b_limit_message.py` and `test_daily_image_limit_says_so`. Undo: `git revert` this commit.
- **26 Dec 2026** – Local only: writing subjects, prompts and batch titles now **waits for ComfyUI** before the local model loads, because the laptop cannot hold both (ComfyUI crashed out of memory). It waits for any image, also another app's, then asks ComfyUI to unload and waits up to 45 s for the graphics memory. A run shows **Waiting for ComfyUI to finish an image** and waits up to 10 min; a button waits up to 3 min. Then it stops with the reason; a ComfyUI that takes jobs but never runs them is named after 60 s. It never stops or clears a job (`local_run.make_room`). Guide, test `tests/e2e/test_9f_comfy_wait.py`. Undo: `git revert` this commit.
- **24 Dec 2026** – New model on this laptop: **FLUX dev** (Black Forest Labs' FLUX.1 [dev] 12B, a 4-bit file), last in every model list: New run, Remix, Try with, Models, Gallery filter. It is the slow one, about 7 min per image, and fills the laptop's memory, so its wait shows before you start and it is never picked for you unless you used it last or made it a style's default. It starts from a seed image like Playground (`scripts/local_run.py`, `docs/local-route.md`). The model is for non-commercial use; its card on Models says what the licence allows. Z-Image is no longer called the slowest. Guide, test `tests/e2e/test_9e_flux_dev.py`. Undo: `git revert` this commit (and delete the three model files named in `docs/local-route.md` to free 12 GB).
- **24 Dec 2026** – Fixed: the **On / Off switch on Styles** looked dead (Marc). It saved at once but kept saying On until the whole list was read again, about a second, and then the row was gone to Archived. The switch now moves at the click, and goes back with the reason if the app refuses. Test `tests/e2e/test_9d_style_switch.py`. Undo: revert this commit.
- **23 Dec 2026** – The **style name and the ◉ published icon sit on the picture** beside the model's badge (Marc): on the Gallery's tiles and in both large views, where <kbd>P</kbd> shows or removes the ◉ at once. On a narrow tile the style goes on a line above; the narrowest tiles leave it out. The Gallery's ◉ moved there from the bottom-right corner. Batch tiles are unchanged: their caption and Publish button already say it. Guide, test `test_publish_puts_its_icon_on_the_picture`. Undo: `git revert` this commit.
- **23 Dec 2026** – Fixed: batches whose last image was removed stayed on Batches as **blank pages** (Marc). Windows refuses to delete a folder flagged read-only, and the batch folders all are; the app now clears the flag first, wherever it deletes a folder. Batches left behind this way go at the next start of the app. Also steadier: the test for subjects written ahead opens the page before it starts its runs, so a busy laptop no longer fails it. Undo: `git revert` this commit.
- **23 Dec 2026** – The run panel says **Blocked by OpenAI's safety filter**, and whether it refused the prompt or the finished image, instead of "Codex exit code 0; see log" (Marc). Other failures keep their message. Guide, test `tests/e2e/test_9b_limit_message.py`. Undo: `git revert` this commit.
- **23 Dec 2026** – Fixed: Remove messages piled up over the picture (Marc): each removal had its own, on screen for the full 60 seconds. Now all removals share **one message** that leaves 10 seconds after the last one. After several in a row its button is **Undo last**: it brings back the latest and offers the one before. Later than that, the image is in the Windows Recycle Bin. Undo: `git revert` this commit.
- **23 Dec 2026** – A Loose or Wild remix (and Redo) of a seeded remix says what the scene is again: the subject of the picture the chain started from, or the latest subject change. Before, its prompt held only the changes and style notes (Marc). Undo: `git revert` this commit.
- **23 Dec 2026** – Large view: every **style and batch name** in the side panel is a link (Marc), in both the batch and the Gallery view: a style opens its card on Taste, a batch its page. That covers the title, the line under the thumbs, How it got here (versions, the style's story, "Made from") and Details. A click on the rest of a version's row still opens that version. A deleted style, or the batch of a version whose file is gone, stays plain text. Undo: `git revert` this commit.
- **23 Dec 2026** – **Full screen shows your thumb** (Marc): `U` and `D` put the grid's 👍 / 👎 badge on the picture's top-left corner, in both the batch and the Gallery view, and the same key takes it off. Before, the only sign was in the side panel, which full screen hides. At 1 : 1 it stays in the visible corner; outside full screen nothing changes. Also a steadier test: the "long change" check loads each view afresh. Undo: `git revert` this commit.
- **23 Dec 2026** – Large view: **More like this** comes after **How it got here** in the side panel, in both the batch and the Gallery view (Marc). A long style name in How it got here wraps instead of giving the panel a sideways scrollbar. Undo: `git revert` this commit.
- **23 Dec 2026** – Fixed: a remix that sends no original (Loose, Wild, Z-Image, and Redo) no longer carries the earlier prompt's "keep the seed" sentences; the change they asked for stays. Undo: `git revert` this commit.
- **23 Dec 2026** – **Cheaper Codex jobs** (Marc). The app names the model for every Codex call, in one place (`scripts/codex_models.py`), so a change of Codex's own default no longer changes cost or looks. New images: Luna, after 12 of 12 trial images passed their prompt to the image tool complete. Remixes and variations: Sol (Marc's pick from a side-by-side sheet). Subjects and prompt rewrites: Sol. New style, Change the style, Distil, Fork, Merge: Astra. Image jobs load only the image tool, and the script copies the PNG itself. The cost block shows the share of the model in use. Numbers in Allowance above. Undo: `git revert` this commit.
- **22 Dec 2026** – The blocked line on Batches says where the images are and can **retry with ChatGPT** (Marc: only another model was on offer, and nothing to click). Each batch name in the line opens that batch at the blocked tile, with the focus on it (`#/b/<batch>?show=all&at=<image>`); more than three batches wait behind "and N more". The hint says what a retry is worth, from the stage the filter refused at (finished image: sometimes passes; prompt: probably not). `POST /api/blocked/flux` now takes `model: codex` as a plain retry, `GET /api/blocked` adds `at_prompt` per batch; the retry button hides while Local only is on. Guide, test `tests/e2e/test_8j_blocked.py`. Undo: `git revert` this commit.
- **22 Dec 2026** – Fixed: in both large views the pill that says how an image was made ("remix: the colour palette to…") sits on its own line under the style name. Beside a long name it shrank to two letters. The full text is still on hover and under Details, Change (`app/app.css`). Undo: `git revert` this commit.
- **22 Dec 2026** – **Simpler screens**, shuffled examples, and Ignore removed (Marc's answers to seven open decisions). (1) Examples take shuffled turns: mixed order, none again until every example of the style has gone along, then mixed anew with the last run's ones at the bottom; two from one batch are kept apart where possible. In a simulation on the 30 styles with 8 or more examples (5 runs of 2 images) 89% of the examples went along at least once, the most those runs have room for, and pairs from one batch fell from 46% to 2%. A new Up joins the round that is going. `examples-used.json` now holds turns per example; the earlier list still reads (`scripts/examples.py`). (2) Large views: Up, Down, Publish, Remix and a **More** menu (Change the style, Note for Claude, Remove); all keys work without opening it, and Redo still shows on a Down. (3) Header: Overview, Models, Guide and About sit under **More**, which is underlined while one of them is open. New `app/js/menu.js` for both. (4) New run: number buttons 3, 4, 6, 8, 10, 12 and **Other** (1 to 24) replace + and −; still starts on 4. (5) **Ignore** is gone: the button, `I`, the Ignored filter, Remove all ignored and `api/ignore`. No image was ignored, and Remove (`Del`) does its job; an old `?show=ignored` link opens All. (6) Data, local only: styles with fewer than 8 examples were topped up from their newest earlier Ups. Guide and tests (`tests/e2e/test_8i_simpler_screens.py`, `test_8h_examples.py`). Undo: `git revert` this commit; the examples as they were are in `generated/codex/kept.before-topup.json`.
- **22 Dec 2026** – **One Up button**, fairer examples, and Ups that count again. (1) Up (`U`) now also makes the image an example of its style; the **Keep as example** button and its `X` key are gone from both large views (347 of the last 368 kept images were also Up, about a second apart). Taking the Up back, or changing it to Down, takes the image out of the examples. The ☆ / ★ stays on the Taste card, to take one out and leave its Up, and **Show all N examples** there puts every one within reach. Only new Ups join: the examples kept before stay, older Ups join only with a click on their ☆. Ups given on the command line (`rate.py`) work the same. (2) Examples take fair turns: the ones no run has used yet first, newest first, then the ones used longest ago; before, every run started again from the oldest. New `scripts/examples.py`, shared by the app, `batch.py` and FLUX's own examples in `codex_run.py`; whose turn it is lives in `generated/codex/examples-used.json`. A finish, retry or resume still sends the first run's examples (`.kept-refs.json`; for FLUX's own ones the new `.flux-refs.json` in the run's folder), several models in one New run get the same ones, and a model on this laptop, which gets words only, uses no turn. (3) Weights (`scripts/leaning.py`): an option is weighed by its share of Ups next to the usual share on its axis, smoothed for few ratings, no longer by Ups minus Downs, which gave every option the maximum on 68 of 177 axes. Checked on the real ratings, read-only: now on none; of the 75 axes with a choice and at least one Down, 36 used to weigh all their options the same, now none does; and it predicts a later rating from the earlier ones slightly better (0.545 against 0.517, where 0.5 is chance, so still a weak signal). Tests: `tests/e2e/test_8h_examples.py` and two in `test_2_actions.py`. Guide updated. Undo: `git revert` this commit; ratings and examples stay as they are, and the `examples-*.json` files can be deleted.
- **21 Dec 2026** – Test only: the "subjects written ahead" check starts with a long dry run (24 images), so the queue can't finish before it clicks Pause on a busy laptop (the red check on d908d92; the app was fine).
- **21 Dec 2026** – Removed: **One image** (Marc: a batch covers it). New run is one form, a batch; for one image pick one style, set 1 per style and write the subject. Gone with it: the Batch / One image switch, the "One image" link on each Taste card, **Palette only** (a prompt Codex wrote from a palette and your words) and the server's `single` run kind and `api/text/compose`. Older single-image batches still show (the Batches "Single" filter appears while there are any) and can be retried. An old `#/new?mode=one` link opens the batch form. Guide and tests updated. Undo: `git revert` this commit.
- **21 Dec 2026** – Better **batch titles**: they name the concrete subject ("Robot and child on a beach", not "Celestial beacon"), and a remix says the real change ("Foundry, now an archive", not "new colours"). The namer now follows a remix back to its source picture for the subject, reads each picture's change (colours as words, the new view, the new subject, the extra text), avoids the titles of related batches, and on a clash adds the model, the day or a number, so no two batches share a title. All automatic titles were cleared and are rewritten in the background while idle (about 30 s each with the local model); titles typed by hand were kept. Undo: `git revert` this commit; the old titles are in `generated/codex/titles.before-retune.json`.
- **21 Dec 2026** – New: **batch titles**. Every batch shows a short title (2 to 4 words) that says what is in it; a remix, redo or variations batch also says what changed ("Glasshouse, warmer light"). The local Ollama model writes it (`codex_text.py name`, never Codex, nothing leaves the laptop) in the background after a run ends, unless a local image run is running or next; older batches are named once, one at a time, only while nothing runs. Titles live in `generated/codex/titles.json` (`{batch: {title, by: auto|marc}}`; `titles.dry.json` in a dry run), not in run.json; folder names never change. Click a title on Batches or on the batch page to type your own (Enter saves, Esc cancels, empty goes back to the automatic one); a title Marc typed, or a name typed in New run, is never overwritten. New `POST /api/batch/title` and `GET /api/titles`; test `tests/e2e/test_8g_titles.py`. Undo: `git revert` this commit; `titles.json` can be deleted.
- **21 Dec 2026** – New: **moves in Remix**. A "Move" row of picture cards under Change (Impossible physics, Ordered view, Fake photography first, then Hidden image, Scale play, Material swap, Liminal, Double exposure), from the AI art atlas. One move at a time; its sentence goes into every image, alone or with the changes and your words, and the run's title and `run.json` name it. Picking a move sets How close to Balanced unless you chose it; the moves you pick most come first. The cards show your own move images (`generated/codex/*-moves/<move>-<style>.png`, local only), or the name alone. Server: `REMIX_MOVES`, free `GET api/moves`, `move` in the remix body (`scripts/app.py`); page: `app/js/remix.js`, `app/app.css`. Guide, test `tests/e2e/test_8f_remix_move.py`. Undo: `git revert` this commit.
- **21 Dec 2026** – Fixed: after the app binned an emptied batch's files, Windows kept the empty folder busy for a moment, so it stayed on Batches as "empty" (seen on the three Redo batches of remix-1, binned by hand). Removing the folder now retries for up to about 4 seconds. Undo: `git revert` this commit.
- **21 Dec 2026** – [`docs/progress.html`](docs/progress.html) rebuilt in Calma (its CSS and fonts copied to `docs/calma/`) with three sections: Now (counts, a commits-per-week bar chart with a table view and hover details, latest changes, open ideas), Reports (an index of 15 reports, audits, guides and mockups, newest first, marked public or laptop only) and History (every week, the two latest open, now up to 21 Dec, 234 commits). Undo: `git revert` this commit.
- **21 Dec 2026** – Fixed: removing the only picture of a batch left the batch on Batches as "0 images · empty" (three Redo batches of remix-1 showed this way). When the 60-second Undo runs out and the batch has no picture left, its leftover files (seed, run.json, .jobs.json) go to the Recycle Bin too and the batch leaves the list, as a run that fails before its first picture already does. A batch still running or queued, or with another removal still undoable, stays. Guide, test (`tests/e2e/test_8e_remove_last.py`). Undo: `git revert` this commit.
- **21 Dec 2026** – Changed: when a Codex image fails because the usage limit (five-hour or weekly) is used up, the run panel and progress line say "Codex limit reached: resets at 14:20. The remaining images wait; Resume then." instead of "FAILED: no image. Codex exit code 1; see ….codex.log". The reset time comes from Codex's own `rate_limits` reading, else from the "try again at" in its output; other failures keep their message; the stop rule is unchanged (`scripts/codex_run.py`, `batch.py`, `run_list.py`, `variations.py`). Guide, test (`tests/e2e/test_9b_limit_message.py`). Undo: `git revert` this commit.
- **21 Dec 2026** – Fixed: in the **Log** window, **Stop** was a small outline button floating mid-header while **Pause** was the big one at the right. Stop now has the same size as the big button (outline, so Pause still leads) and sits right next to it (`.log-head`). Undo: `git revert` this commit.
- **21 Dec 2026** – Check: new test for drop and paste of pictures into Change the style, the 9th picture refused with a message, and no overflow at 768 px with 8 pictures (`tests/e2e/test_8_pictures.py`). The earlier "Target crashed" failures were a one-off browser crash: the full check passes 82 of 82. Undo: `git revert` this commit.
- **21 Dec 2026** – Fixed: **Redo, fix the body** showed only in the batch large view, so a thumbs-down image opened from the Gallery had no way to redo it. The Gallery large view now has it (and Run now while a run is going), next to Remix…, appearing as soon as Down is pressed. Guide, test. Undo: `git revert` this commit.
- **21 Dec 2026** – Fixed: a batch picture could still show "no style" with **Keep as example** greyed out, this time because a hand edit of the runs list saved over a row written seconds before. Opening a batch now writes any missing row back by itself: style from the batch's own record, prompt from the Codex session (pictures under 16 minutes old are left to the run). 1 picture repaired (Ink and Watercolour, image 7).
- **20 Dec 2026** – Remix of an image with no style (a picture of yours, from **Remix a picture…**) now has a **Style** picker at the top, **No style** first. The style picked goes into every image (so **Keep as example** works) and brings its palettes, subjects and notes. With no style, a new palette asks for one that suits the picture instead of "the style notes" (there were none). Found on the picture-2 remixes, which showed "no style". Guide (Remix → A picture of yours) and `test_remix_a_picture_of_yours` updated; `remix/plan` now has a test. Undo: `git revert` this commit.
- **20 Dec 2026** – Fixed: **New run** in the header was a pill while every other button (e.g. **New style from images…**) is a rectangle with a small radius. It now has the same corners and border as the outline buttons; pills stay for chips and counts. Undo: `git revert` this commit.
- **20 Dec 2026** – Fixed: a ticked checkbox (e.g. **Use this image** in Change the style) looked almost like an unticked one: Pico's white tick sat on the light-grey accent (~1.2:1). Ticked boxes now take the switches' "on" blue (`--switch-on`), white tick 4.1:1. Switches unchanged. Undo: `git revert` this commit.
- **20 Dec 2026** – Fixed: a long run status in the header pushed the menu right and cut off **New run**. The run chip now has its own row under the menu (`#job-chip.job-strip` in the sticky header, full length), and stays away on the Batches list, where Now and next shows the same run (`body[data-page]` set by the router). Guide (Header) updated; queue tests open the Log from Now and next and check the menu fits with the strip. Undo: `git revert` this commit.
- **20 Dec 2026** – Fixed: a picture made just before a Pause or Run now could show "no style" with **Keep as example** greyed out. The run was stopped after Codex saved the image but before its row (style, prompt) was written. Pause and Run now wait for that row, and Pause now writes the missing row itself. 3 pictures in one batch repaired by hand (rows written from the Codex sessions, styles put back on their ratings).
- **20 Dec 2026** – docs/progress.html: week of 14 to 20 Dec brought up to date (the 6 commits after this morning's report: Merge, Change the style with pictures, queue manager, Remix a picture of yours) and the counts refreshed. Undo: `git revert` this commit.
- **20 Dec 2026** – Fixed: Remix printed a stray "false" next to the button while Codex looked at the image (and could print "null" when no run was going). Both Remix footers now drop skipped buttons before drawing; the Remix test checks the footer. Undo: `git revert` this commit.
- **20 Dec 2026** – Remix a picture of yours. **Remix a picture…** on Batches (choose, or drop it on the button) and **Remix…** under each **Started from** picture on a Taste card save the picture as `<today>-my-pictures/picture-N.png` (new `POST /api/picture`, Pillow, max 1600 px; the same picture twice is reused) and open the usual Remix on it, so a reference's composition can be explored with **Close**. Remix only opened on images the app made; a style test run from that reference changed subject, light and composition per image and never sent the picture. A remix that sends the seed now asks for the seed's shape (portrait 4:5, square or wide) instead of always wide 16:9. Guide, test `test_8c_my_picture.py`.
- **20 Dec 2026** – One queue manager on Batches. **Now and next** has a state line, **Log** and one big button that does what matters next: **Pause** while the app's run goes (**Pause now** once pausing), **Resume** while paused, **Run** when a hold waits for you; the same button sits in the header chip after the status and in the Log window (it replaces Continue). Every run is one row with the same columns (name, what it is doing, progress, four fixed button slots): the run being made has **Pause** and **Stop** and is the only thing in green (a dot and a thin left edge, `--live: #4cb86a`, 6.7:1 on the surface, a yellower green than the keep mark), a paused run has **Start** and **Remove**, a waiting run **↑ Up**, **↓ Down**, **Run now** and **Remove**, a run that just finished **Rate them** and **Log**; the Log window shows the same rows. **Run now** (`now` on `POST api/run`, `api/remix`, `api/variations`; `POST api/queue/now` for a waiting row; `run_now` / `make_way` in `scripts/app.py`) sits next to Add to queue in New run, Remix, Redo, Retry once and Start again: the run goes first, the app's run being made finishes its image and steps aside (`pause_current(yields=True)`), its rest goes back in the queue right after the new run in its own folder, and the queue is not held, so it goes on by itself; a Pause lets a Run now through and stays. **Start again** replaces Finish this batch and also shows on a paused batch (`POST api/batch/start-again`, `start_again`): a queued rest goes first and a Pause lifts, else only the images never made are queued; never a second run for the batch. Fixed on the way: with no hold, the pause bookkeeping could wait on the next run and queue the rest last. Mockup `docs/mockups/2026-12-20-queue-manager.html`. Guide (Header, Batches, Runs and queue, Troubleshooting) updated, tests `tests/e2e/test_8b_queue.py` (Run now order, big button by keyboard, Run now through a Pause, Start again both ways). Undo: `git revert` this commit.
- **20 Dec 2026** – **Change the style** takes pictures: under the words box, **Add pictures** (choose, drop or paste, up to 8; opened from an image, **Use this image** adds that one). Codex looks at them and shifts the style in one clear step (`codex_text.py style --images`, `STYLE_PICTURES`): every field they touch is rewritten, the rest stays word for word, and your words (now optional) say what to take. The palette always comes with it, blended about 60% towards colours measured from the pictures, same number of colours, `palettes[0]` kept equal to it (`blend_palette` in `scripts/app.py`); step 2 shows it as before / after swatches that can be unticked like any field. `POST api/style/propose` takes `images` (24 MB cap, saved as a draft with `save_refs`) and answers `draft`. Apply with `how: pictures` may change `palette` (other edits still cannot), moves the pictures to `generated/codex/references/<style>/` as the next `ref-N.jpg`, and logs `fed` in `generated/codex/style-edits.json`. Undo restores words and palette and moves those pictures to `generated/codex/removed-styles/<style>-<id>-fed/` (never deleted). Versions now step back through the palette too, so View / Restore stay right. The style page's Evolution reads "Fed N pictures" with thumbnails and its references include them. Guide ("Change a style") updated, tests added (`tests/e2e/test_8_pictures.py`; `api/style/propose` now counts as tested). Undo: `git revert` this commit; pictures already fed to a style move back from `removed-styles/` by hand.
- **20 Dec 2026** – **Merge…** on each Taste card: a new style made from 2 to 4 styles that are switched on. The clicked style is ticked, you tick one to three more, optionally say what to take from each, and Codex (read-only, about 30 s) writes one blend (`codex_text.py merge`, `POST api/style/merge/propose`). You check every field (the new style has every field any source has; the first style's type wins where they share one; a button per source takes that palette), then **Create merge** (`POST api/style/merge/create`, `create_merge` in `scripts/app.py`). The sources are never touched; the new style starts with no images or ratings. Lineage is in `generated/codex/style-edits.json` (`how: merge`, `source.from` = the keys), like forks: Styles → History reads "Made from A + B" on the new style and "Merged into <new>" on each source (changing nothing on them); Undo sets the new file aside (never deleted). Dialog in `app/js/mergestyle.js`, sharing the field editors of `newstyle.js`. Guide ("Merge styles") updated, tests `test_merge_two_styles_from_a_taste_card` and `test_merge_needs_two_to_four_styles_that_are_on` added. Needs a server restart to be live on port 8791 (the supervisor restarts it after the current run). Undo: `git revert` this commit.
- **19 Dec 2026** – Bigger palettes (8–12 colours) get accents of distinct hues. The first real one came out with three muddy mid-tones and one bright accent, while its reference images showed several bright hues: cluster averages of the vivid pixels drifted towards muddy mid-tones, and only 1 pixel in 16 was sampled, so small bright areas vanished. Now (`hue_accents` in `scripts/features.py`, only when more than 7 colours are asked for) every pixel counts, vivid ones are grouped by hue, the most common hues go first, each accent is taken from the most vivid pixels of its hue, at least ~30° from the others and not a near-copy of a base colour; topped up from the old accents when the images hold too few hues. Palettes of 7 or fewer are unchanged; styles already made keep their palette. Undo: `git revert` this commit.
- **19 Dec 2026** – The app server lets up to 128 connections wait instead of Python's 5 (`request_queue_size` on `AppServer` in `scripts/app.py`). When a page opens it asks for about 20 modules and thumbnails at once. If the server was busy for a moment, Windows refused the rest, which showed up as a blank page or a missing thumbnail ("connection refused"). This was behind the regression check's flaky failures since d117987. Nothing visible changes in the app. Undo: `git revert` this commit.
- **19 Dec 2026** – New style from images: a palette of more than 7 colours when **What draws you to them?** asks for it. The palette was always measured from the pixels as 5 base colours + 2 accents and replaced Codex's own, so a note like "more colours than usual" never reached it. Codex now answers a `palette_size` (7, or 8–12 only when the note asks for more colours; `codex_text.py new`), and the measurement takes that many, about a third of them accents (`features.palette(thumbs, n)`; 7 gives the same colours as before). Style palettes may hold up to 12 colours across the app (`PALETTE_MAX` in `scripts/app.py`; was 7 or 8). Guide updated, test added (`test_new_style_palette_grows_when_the_notes_ask`). Undo: `git revert` this commit.
- **19 Dec 2026** – Runs Codex's usage limit cut short start again by themselves. A little after the time Codex gave ("try again at 4:24 PM", plus 2 minutes) the app queues them again, one resume per batch, as **Resume all** would (`auto_resumer` / `limit_reset_at` in `scripts/app.py`; the time is read from the newest limit log, an hour later when Codex gave none). Once per limit: the reset is noted in the batch's `run.json` (`auto_resumed`), so a resume removed from the queue is not queued again until a new limit stop; stops older than 8 days are left to Resume all. The Batches line says when ("They start again by themselves at 16:26, after Codex's limit resets."), and a queue held for the limit while writing subjects now lifts itself at that time too. Guide updated, test added (`test_auto_resume_after_limit`). Undo: `git revert` this commit.
- **19 Dec 2026** – Large view and messages, from the UX report of 15–19 Dec. Flicking through the large view (Gallery and batch) no longer waits on **More like this** and **How it got here**: they were asked for every image passed (5–40 s each while a batch ran), and the open requests held up the next picture, so Next seemed dead. Both now ask once the image stays on screen 400 ms, and a step cancels the request of the image left behind (`SETTLE_MS` in `app/js/similar.js`, `app/js/history.js`, `signal` in `api()`). The picture's click (real pixels) has a hover hint and counts as an action in the usage log, not a dead click (`data-ux`). "Failed to fetch" now reads "The app isn't answering right now (it may be restarting after a run)…" (`OFFLINE` in `app/js/api.js`), and Codex's usage limit reads "Codex hit its usage limit, try again at 9:45 PM. Nothing was spent." instead of its raw line with upgrade links, which was cut before the time (`no_answer` in `scripts/codex_text.py`). Guide, test `test_flicking_the_large_view_asks_only_for_the_image_it_stops_on`.
- **18 Dec 2026** – A style reads like a document with a version history (Styles → open a style, `#/styles/<style>`). On top: its palette swatches, the reference images it was made from (`/ref/<style>/…`, laptop only; nothing shown without them) and its recipe. Each Evolution version has **View** (the recipe as it was, changed words marked, "Looking at <date> – nothing changed yet", nothing written), **Restore** and **Fork from here**. Versions are rebuilt on the server from the app's own edit log (`style_versions` in `scripts/app.py`: step back from the current file through each entry's `before`, skipping undone ones); hand edits are not versions. Restore (`POST api/style/restore`) writes a *new* log entry (`how: restore`) and rebuilds prompts, so the existing Undo works on it; the entry keeps the file's key order (`order`) so Undo gives the file back byte for byte even when Restore dropped a field. Fork from here opens the Fork dialog with that version's words (`recipe` in `api/style/fork/propose`, `--recipe` in `codex_text.py fork`) and logs the version date (`source.version`): the fork's history reads "Forked from <style>, <date>". Guide updated, tests added (`tests/e2e/test_6_style_versions.py`; `api/style/apply`, `undo` and `fork/create` now count as tested). Undo: `git revert` this commit.
- **18 Dec 2026** – Batches no longer lists a "References" batch with 0 images (`#/b/references` was an empty page). `generated/codex/references/` holds the pictures styles were started from, not a run; it and `removed-styles/` are now skipped as batches (`NOT_BATCHES` in `scripts/app.py`). Test added (`test_storage_folders_are_not_batches`). Undo: `git revert` this commit.
- **17 Dec 2026** – Codex's usage limit while writing subjects no longer leaves empty batches or a garbled message. A run that fails before its first image now removes its still-empty folder (`failed_before_start` in `scripts/app.py`). When the failure is the usage limit, the run goes back to the top of the queue and the queue waits ("Codex hit its usage limit (try again at …)", **Continue** in the Log): on 16 Dec a batch for 8 models failed 8 times in a row and left 8 blank batches. The helper scripts now write their errors in UTF-8 (`sys.stderr.reconfigure` in `codex_text.py`, `codex_run.py`, `batch.py`, `run_list.py`, `variations.py`): the Windows code page turned Codex's “you’ve” and “·” into “�”. The 9 empty batch folders this left (16 and 15 Dec) were removed. Guide updated, test added (`test_usage_limit_while_writing_subjects_holds_the_queue`). Undo: `git revert` this commit.
- **17 Dec 2026** – The header stays on top of the large view (Gallery, batch, and the one opened from Taste or Overview): it covered the whole window, so its Back was the only way out. The same header element moves into the open large view and back to the page when it closes (`MutationObserver` in `app/js/main.js`), so the run and suggestion chips stay live; a header link closes the view and opens that page. It hides in Full screen with the panel. On a batch page, Batches is now underlined in the header. Guide updated, test added (`test_large_views_keep_the_header`). Undo: `git revert` this commit.
- **17 Dec 2026** – New style from images takes up to **8** pictures instead of 4 (page `MAX` in `app/js/newstyle.js`, `MAX_REFS` in `scripts/app.py`, the cut in `scripts/codex_text.py`). The server's size cap for that request goes from 12 MB to 24 MB so 8 large photos fit. Eight sit in a 4 × 2 grid in the dialog. The "too many" message now reads "the first 3 added" instead of "the first 3 ones added". Guide updated, test added (`test_new_style_takes_up_to_8_images`). Undo: `git revert` this commit.
- **16 Dec 2026** – Remove: an image can leave the app for good, one step beyond Ignore. **Remove** in the large view (batch page and Gallery), `Del` in the large view or on a focused tile, and **Remove all N ignored** on a batch's Ignored filter (shown only when N > 0). The files (the image and its `<name>.*` logs) wait 60 s in `generated/codex/.removing/<batch>/<id>/`, then go to the Windows Recycle Bin (`SHFileOperationW` through ctypes, no new dependency; whatever a stopped server still held goes at the next start). **Undo** in the message puts them back under the same name, also for the whole ignored set at once. A rating row in `ratings.csv` and the `runs.csv` row stay, so the taste keeps the signal; the image leaves the ignored, drafts and kept lists (Undo restores them) and its thumbnail is deleted. A published image is refused ("Take it out of the public gallery first"). A removed image no longer shows as "unmade" or resumable on its batch. `--dry-run` never touches the real Bin: files end in `generated/codex/.removed-dry/<batch>/`. `POST api/remove`, `POST api/remove/undo`; Guide updated, tests added (`test_remove_and_undo`, `test_remove_all_ignored_with_one_undo`, `test_remove_refuses_a_published_image`). Undo: `git revert` this commit; files already in the Recycle Bin are restored from there.
- **15 Dec 2026** – The ChatGPT model's badge now reads **GPT Image** instead of Codex: the badge names the image model (OpenAI's GPT Image), like FLUX or Z-Image, while Codex is only the route that runs it. Same label in the app (`app/js/cost.js`, `scripts/app.py`) and on the public site (`scripts/publish.py`); "Codex" stays where Codex writes text (subjects, prompt rewrites). OpenAI doesn't say which GPT Image version Codex runs, so no version number. Guide updated, test extended (`test_large_views_show_the_model_badge_on_the_picture`). Undo: `git revert` this commit.
- **15 Dec 2026** – Gallery no longer looks cached: coming back to it (another window, or the Gallery link) only re-read the marks of the images already shown, so new images from a run stayed hidden until Ctrl+F5. Now new or removed images redraw the grid in place, same scroll, no "Loading" flash. Any menu link to the page already on screen now reads that page again (it changed no address, so nothing happened). Guide updated, test added (`test_gallery_shows_new_images_when_entered_again`). Undo: `git revert` this commit.
- **15 Dec 2026** – Speed: the server reads `runs.csv` (~7 MB) and `ratings.csv` once per change instead of once per batch (`csv_cached` in `scripts/app.py`), and lists each batch folder in one call instead of a glob plus one file check per image (`scan_batch`). Measured on the real data: the blocked-images bar on Batches 48 s → 0.04 s, the Batches list 1.9 s → 0.8 s, one batch page 3.9 s → 0.05 s, the Gallery 1.5 s → 0.35 s. Images were never slow on their own (0.01–0.03 s): they waited behind those calls, because the browser opens at most 6 connections to the app. Same output as before, checked route by route on the real data. Nothing visible changed, so no Guide change. Undo: `git revert` this commit.
- **15 Dec 2026** – One switch look everywhere: the style switches (Styles), Local only (Models) and Experimental (New run) now share one size and one set of colours, grey when off and blue with a white knob when on (`--switch-on` in `app/app.css`). Green stays for keep and thumbs up, amber for take care. Guide updated. Undo: `git revert` this commit.
- **15 Dec 2026** – New run (batch): the Experimental switch moved to the top, above the style list, so it is in view without scrolling past every style chip. Guide updated, test added (`test_new_run_experimental_switch_is_above_the_styles`). Undo: `git revert` this commit.
- **15 Dec 2026** – `CLAUDE.md`: "UX review of my usage" now always runs `scripts/ux_report.py` and proposes app changes from its top findings. Undo: `git revert` this commit.
- **15 Dec 2026** – UX report from the usage log: `scripts/ux_report.py` turns `generated/ux/` into one page, `generated/ux/report.html` (local only). It opens with what is worth a look first, each with its evidence and why it matters in human terms (repeated clicks, failed actions, repeated error messages, slow actions past 1 s, popups left without acting, clicks that do nothing, there-and-straight-back moves, shortcuts not used, pages never opened), then the numbers: time per page, common moves, actions and keys, popups, speed, friction, searches and choices. `--days N` narrows it, `--json` gives Claude the same numbers. Test extended (`test_usage_log_records_actions`). Undo: `git revert` this commit.
- **15 Dec 2026** – Usage log for UX research: the app now records how it is used, so the interface can be improved from evidence rather than memory. One module, `app/js/ux.js`, listens at the document level (every page and popup, current and future): page views with time on the previous page, clicks with their label and whether mouse or keyboard fired them, dead clicks and rage clicks, shortcut keys, popups opened and how they closed (which button, Esc or outside) and how long they stayed open, field choices, search queries (typed text keeps only its length), messages and errors shown, and every write request's time and outcome (`app/js/api.js`). Batches go to `POST /api/ux` and land in `generated/ux/events-<yyyy-mm>.jsonl` (git-ignored, laptop only). Guide (Behind the scenes), test (`test_usage_log_records_actions`). The real server picks up the new route at its next restart. Undo: `git revert` this commit.
- **15 Dec 2026** – Regression check: `test_subjects_written_ahead_while_a_run_draws` failed since 12 Dec because the three dry runs finished before the test opened the Log, so "subjects ready" was gone; the test now pauses the queue before it looks. No app code changed. Undo: `git revert` this commit.
- **15 Dec 2026** – README: removed the "What's not here, on purpose" section. Undo: `git revert` this commit.
- **28 Nov 2026** – UX audit: a first evidence-based audit of the web app, run on a fake-data copy (`scripts/e2e.py --serve`, dry run) with Playwright at 1440 and 390 px, axe-core, a contrast and touch-target scan, timings and forced error states. `ux-audit/` holds `findings.json` (18 findings, each with evidence, file:line, why and a fix direction), `report.md` (counts per criterion and severity, top 5, the rest) and `top5/` (screenshots with the problem outlined, for design boards). The full screenshots and raw data stay local. No app code changed. Undo: `git revert` this commit.
- **28 Nov 2026** – Subjects written ahead: a New batch's subjects (Codex or the local model, about 15 s a style) were written inside the run, so nothing was drawn meanwhile and the queue waited. A subject writer in `scripts/app.py` now writes them for the queued New batches while another run (from the app or from chat) is drawing, and saves them in the queue file so a restart keeps them; the run then starts drawing at once. It waits while the queue is paused, on hold or restarting, and a run that starts while its subjects are being written waits for them instead of paying twice. Under Next in the Log a batch reads "writing subjects…", then "subjects ready". Guide, test (`test_subjects_written_ahead_while_a_run_draws`).
- **27 Nov 2026** – Model badge in the large view: the grid tiles showed which model made each image (Codex, FLUX, FLUX local, Animagine…), the large view only in the details list. Both large views (batch and Gallery) now show the same badge on the picture's bottom-left corner, placed from the drawn picture so it stays on the corner at every window size, shape and at 1 : 1; it hides while S shows the seed. One helper, `cornerBadge()` in `app/js/ui.js`. Guide updated, test added. Undo: `git revert` this commit.
- **27 Nov 2026** – Redo, fix the body: in one style about half the turned-down images were turned down for the body (extra arms, merged legs). The large view of a thumbs-down image now has a **Redo, fix the body** button: one click makes the image again with the same prompt and model, a new random start, no reference image (FLUX copied a flawed seed's anatomy), an anatomy line and the why you typed named as the fix. It lands in a new `<image>-redo` batch. On FLUX the anatomy line is no longer added twice. Guide updated, test added. Undo: `git revert` this commit.
- **27 Nov 2026** – Character counter under limited text boxes: the Change the style box (400 characters) cut long pastes off without a word. Every text box with a limit of 150 characters or more now shows a quiet count ("368 / 400") once it is 60 % full, amber from 90 %, and a paste that does not fit says how many characters were cut. One listener in `app/js/ui.js` covers every dialog, current and future. Guide updated, test added. Undo: `git revert` this commit.
- **27 Nov 2026** – Gallery no longer shows old marks: it read every image once and kept that list while the tab stayed open, so an image rated, kept or published in another tab or on its batch page looked unrated and unpublished there until a reload (the data on disk was always fine). The marks are now read again quietly when you come back to the tab or window, or enter the Gallery again after 5 seconds; only the tiles that changed are swapped, and a mark or why you are making on the page wins. Test added. Undo: `git revert` this commit.
- **27 Nov 2026** – Regression check, two false alarms fixed: a thumbnail whose load the page cancels because the view redrew (Start in New run) no longer counts as a break (a cancelled API request still does), and two checks at once (the after-commit run and a `--working` run) no longer end up on the same port and test each other's copy (random starting port, the app that answers must be its own, up to 3 tries). Undo: `git revert` this commit.
- **27 Nov 2026** – Regression check, coverage guard: a new write action in `scripts/app.py` or a new page can no longer land untested without anyone noticing. A pre-commit hook (`scripts/coverage_guard.py`, about a second) stops the commit until `tests/e2e/coverage.json` names its test or a reason to skip it, and the full suite checks that the named tests really send their requests. Rule added to `CLAUDE.md` and the new-feature skill: a change Marc can see or do adds or updates its test in the same commit. Undo: `git revert` this commit and delete `.git/hooks/pre-commit`.
- **27 Nov 2026** – Reading a saved file no longer fails with a 500 when it meets a write at the same moment on Windows: `read_json` retries a few times (50 to 200 ms) before giving up. Undo: `git revert` this commit.
- **27 Nov 2026** – App file saves (queue, marks, style files) survive a brief Windows lock: if Google Drive, antivirus or a reader holds the file at the moment of the swap, the app retries for up to about 3 seconds instead of failing with "Access is denied". Each thread also writes its own temporary file, so two saves at once never collide.
- **26 Nov 2026** – Regression check: after every commit that touches `app/`, `scripts/` or `tests/`, Playwright tests the whole web app in the background on a throwaway copy (`git archive HEAD`, invented styles and pictures, the app started with `--dry-run` on a free port and a fake home folder, so nothing real is read or written and ComfyUI, Ollama, Cloudflare and Codex are never touched). Every route opens clean, the main actions work (marks, ignore, keep, note, history, New run in both modes with palette only and two models, Remix, Pause / Resume / Stop, popups), stale saved state still draws, no sideways scroll at 1920 and 768 px, and a page added to `app/js/main.js` without a test fails the check. A break is reported three ways: the next Claude session hears of it first (SessionStart hook), the app shows a calm chip **Regression found · fix pending** (`GET /api/e2e`), and one email goes out for a new break and one when it is fixed. Sessions run `scripts/e2e.py --working` before committing app or script changes. Guide updated. Undo: `git revert` this commit, then `scripts/gallery_sync.py --install-hooks` to drop the hook line, and delete `.claude/settings.json`'s SessionStart entry.
- **26 Nov 2026** – New run, **Made with**: tick several models (as in Remix). Start queues the same run once per model, each its own batch (folder ending in the model), and Codex writes the missing subjects once so every model gets the same ones. The cost block shows each model's cost under its name; with one model it looks as before. A style's default model no longer replaces a hand-picked set. Guide updated. Undo: `git revert` this commit.
- **26 Nov 2026** – Runs: **Pause** next to Stop (Batches card and Log). The image being made finishes, then the run stops; the images it had left wait at the top of the queue (same folder and prompts, as a Resume) and the queue holds until **Resume**, also after an app restart (`app-paused.json`). A second click, **Pause now**, stops at once and remakes that image on Resume. Pause only ever stops the app's own run, never one from chat. Guide updated. Undo: `git revert` this commit.
- **26 Nov 2026** – Gallery large view: arrow keys (and the other shortcuts) work wherever the focus is. Clicking a mark redrew the panel, focus fell to the page and the keys went dead until a click on the image; keys are now heard on the whole window, as in the batch viewer, and a popup on top (Remix, note) still keeps them. Undo: `git revert` this commit.
- **26 Nov 2026** – Popups close the same way everywhere: a **×** at the top right (it stays there while a long popup like Remix scrolls), **Esc**, or a **click outside**. With text typed in the popup, a click outside keeps it open and a short message says how to close it. The footer Cancel / Close buttons are gone (Done at the end of New style and Fork stays). Large views keep their own Back. One shared rule in `app/js/ui.js`, so new popups get it too. Guide updated. Undo: `git revert` this commit (the × styles and the Remix Cancel removal rode along in c83f6dc; revert those lines there too).
- **26 Nov 2026** – Remix palette panel: palettes from liked images show swatches only, no label (screen readers still hear "Palette from a liked image"); the chips now really share the row (a broader rule kept them at their natural width). Guide updated. Undo: `git revert` this commit.
- **26 Nov 2026** – Blind test, no duplicates: an image copied into a `<date>-local-blind` batch is hidden from its model's batch and the Gallery, so each picture shows once and its model badge can't give the test away. When every image of the blind batch is rated, its tiles show the real model and those marks count for it on the Models page. The key is now `local-blind-key-<date>.json` (one per blind batch, git-ignored). Guide updated. Undo: `git revert` this commit.
- **26 Nov 2026** – Remix palette panel: the style's main palette is no longer offered (the image already has it, so picking it changed nothing; liked images whose palette matches it are skipped too). The rest read **Style option 1, 2…** and **Liked image 1, 2…** (no 👍 in the labels), swatches fill each chip and the chips fill the row. Guide updated. Undo: `git revert` this commit.
- **26 Nov 2026** – **Who made each model**: every card on the Models page now shows maker, release date and weights / licence (open weights or closed, commercial terms), with **History and sources** (lineage, what the makers say it is good for, links to their own pages, checked 26 Nov 2026). Made with shows a short line (maker · weights · date) for the picked model and on hover. Facts live once in `ABOUT` in `app/js/cost.js`; what the makers don't state (which GPT Image version Codex runs) is said, not guessed. Guide updated. Undo: `git revert` this commit.
- **26 Nov 2026** – Four more models on this laptop in the app: **DreamShaper**, **Juggernaut**, **ZavyChroma** and **Animagine** (SDXL fine-tunes from the 25 Nov test) in Made with, Remix, Gallery model tags, the Models page and Local only. They start from a seed image like Playground; folders end in the model's name. Settings live once in `local_run.SDXL` (the test script reads them from there). Guide and `docs/local-route.md` updated. Undo: `git revert` this commit.
- **26 Nov 2026** – Local model test: `local_test.py blind` takes `--models` and uses each model's newest full batch, so a run that crosses midnight still lands in one blind batch; the key also records the batch. Undo: `git revert` this commit.
- **25 Nov 2026** – **Remix and Variations are one Remix dialog** (Large view and Gallery large view: **R** and **V** both open it; one "Remix…" button). Pick any of Palette, Subject, Light, Composition (none = one palette, one subject, one framing), a palette from the style or your 👍 images (or Surprise me), one change per image or all in every image, extra words with idea cards (ordered by what you pick most, count in this browser), **How close** (Close, Balanced, Loose, Wild ✦), **How many** 1–12, and one or more models (one batch per model). Template prompts, so nothing is spent before Make; **More options**: review the prompts (Codex, word diff, edit) or write them. Every remix batch now gets the original as its Seed tile. Server: `spec_remix` makes per-image jobs for `run_list.py` (`remix_plan`), new `POST api/remix`, `POST api/remix/plan`, `GET api/remix/palettes/<batch>/<file>`; the old remix body and old batches still work; `scripts/variations.py` stays only to resume old Variations batches. `app/js/variations.js` is gone. Guide updated (one Remix section). Undo: `git revert` this commit.
- **25 Nov 2026** – Local model test: four SDXL community fine-tunes added to `scripts/local_test.py` (DreamShaper XL Lightning, Juggernaut XL Lightning, ZavyChroma XL v10, Animagine XL 4.0), each with its creator's steps, cfg and sampler; same SDXL prompt handling as Playground (avoid list as negative prompt), Animagine also gets its quality tags. Test only, not in the app yet. Weights (~28 GB) live in `%USERPROFILE%\ComfyUI\models\checkpoints`, checksums checked. Undo: `git revert` this commit (and delete the four `.safetensors` files to free the space).
- **25 Nov 2026** – The Codex model is called **Codex** everywhere it names the model (badges, Made with, Models page, Gallery model tags, large view); it read "ChatGPT". "ChatGPT tokens" and "ChatGPT's filter" stay, since those are the plan and its filter. Guide updated. Undo: `git revert` this commit.
- **25 Nov 2026** – FLUX local hands new images with a person to Z-Image (badge and log say so; "people in frame" leaves the Avoid list): in an 8-image test FLUX local drew an extra arm or hand in 2 of 4 people images, Z-Image in none. Remixes and variations of a seed stay on FLUX local. Guide updated. Undo: `git revert` this commit.
- **25 Nov 2026** – Fix: **Propose the style** (New style from images) failed with "unknown style" because the style it shows Codex as an example had been archived. The example is now read from the archive too, or falls back to any current style. Undo: `git revert` this commit.
- **25 Nov 2026** – FLUX local now gets the people guard on every image with a person, not only on images made from a seed: the anatomy line is added and "people in frame" leaves the Avoid list, as on cloud FLUX. Before, new local FLUX images of people had no guard (extra arms, merged bodies). Undo: `git revert` this commit.
- **25 Nov 2026** – `docs/local-route.md` now describes the local route as it runs: on this laptop (no longer "personal PC only"), ComfyUI with FLUX local, Z-Image and Playground, Local only with Ollama. Why and Limits unchanged. Undo: `git revert` this commit.
- **25 Nov 2026** – Local only: runs already queued for ChatGPT or FLUX now wait in the queue while it is on (local runs go ahead of them); before, a run queued earlier still went out. Models page and Guide say so. Undo: `git revert` this commit.
- **25 Nov 2026** – Five models in the app: ChatGPT, FLUX (Cloudflare), and **FLUX local**, **Z-Image** and **Playground** on this laptop. New **Models** page (header): a card per model (good at, median time per image, images made, 👍 rate, usage: Codex week, FLUX left today, laptop minutes), one style compared across the models with **Make default** (kept in `generated/codex/style-models.json`, git-ignored), and a **Local only** switch (only the local models run, a local Ollama model writes subjects and rewrites; New style, Suggestions, Change the style and Fork with Codex say they need ChatGPT; header chip while on). **Made with** offers all five in New run, One image and Remix, preselected from the style's default, with a cost block per model; **Variations** takes several models or **All**, one set (own folder) per model; blocked images get **Try with** any free model. Every tile has a model badge, batches a **Made with** line, the large view the full name; Gallery has **model tags** (`model=a,b`). Header links tighten under 1100 px so the row fits at 768 px. Routes `api/models`, `api/models/style/<style>`, `api/models/default`, `api/models/local-only`. Guide updated. Undo: `git revert` this commit (and delete `generated/codex/style-models.json`, `app-models.json`).
- **25 Nov 2026** – Local route: new `scripts/local_run.py` makes an image with an open model on this laptop through ComfyUI (FLUX.2 klein 4B = **FLUX local**, Z-Image Turbo, Playground v2.5), no tokens; `codex_run.py gen --route local --model klein|zimage|playground` (or `TASTE_ROUTE=local TASTE_MODEL=…`) logs it in `runs.csv` with route `local`, session `local:<model>`. ComfyUI starts by itself, hidden, when it isn't running. With a seed image FLUX local edits it, Playground starts from it, Z-Image works from the seed's prompt. `codex_text.py subjects|rewrite|compose --local` lets a local Ollama model write the text instead of Codex (ComfyUI unloads first, Ollama keeps nothing loaded). `local_test.py` stays as the 24 Nov test record. Undo: `git revert` this commit.
- **25 Nov 2026** – Large view (batch and Gallery): **How it got here** now also tells the style's side – a short timeline of the image's style cut at the moment the image was made (created, your edits in words, distils, edits with Claude), a dot for this image, changes since faded, and a **Full history** link to the Styles page. Page-only, reuses `api/styles/history`; only edits from the app quote your words, repo commits stay a bare dated line. Guide updated. Undo: `git revert` this commit.
- **25 Nov 2026** – Large view (batch and Gallery): **How it got here** no longer hides for an image with no earlier version; it shows one muted line ("made fresh in this batch (<style>), no earlier versions", or "earlier version not found" for a remix whose source is gone), so no history reads differently from a missing feature. The heading no longer wraps in a narrow panel. Guide updated. Undo: `git revert` this commit.
- **25 Nov 2026** – Local model test: ComfyUI kept its models in RAM after a run (12–28 GB held with nothing running). `local_test.py run` now asks ComfyUI to unload them at the end, and `local_test.py free` does it on demand (can take a minute or two when RAM is full). Undo: `git revert` this commit.
- **25 Nov 2026** – Large view (batch and Gallery): **How it got here** shows where an image came from – every earlier version, oldest first, ending with this image, each with how it was made (batch and style, remix, variations, or a reference image you gave), what was asked, and its thumb. Click a step to open it in the Gallery large view and flick through the versions with ← →. Hidden for images with no earlier version. New route `api/history/<batch>/<image>` walks `run.json` sources (and older seed matches) up the chain. Guide updated. Undo: `git revert` this commit.
- **25 Nov 2026** – Fix: New run stayed empty below the title when the saved form named a style that was since renamed or deleted (a page error while drawing the style cards). The page now drops unknown styles from the saved form when it opens. Undo: `git revert` this commit.
- **24 Nov 2026** – New run, **One image**: a **No style · palette only** choice. Pick a palette (from your styles), write what you want in your own words, and Codex writes the whole prompt (`codex_text.py compose`, new route `api/text/compose`, read-only text job, ~15 s); the prompt shows for editing before Start, or is written at Start. Runs record the palette in `run.json`. Guide updated. Undo: `git revert` this commit.
- **24 Nov 2026** – Local model test: new `scripts/local_test.py` runs the same prompts on three open models through ComfyUI on this laptop (FLUX.2 klein 4B, Z-Image Turbo, Playground v2.5), one batch each plus a blind batch, logged in `runs.csv` with route `local`. Test only, not a route in the app yet. ComfyUI and the models live outside the repo (`%USERPROFILE%\ComfyUI`). Undo: `git revert` this commit.
- **24 Nov 2026** – New run, **One image**: How many now goes up to 10 (was 4); the server accepts the same. Guide updated. Undo: `git revert` this commit.
- **24 Nov 2026** – FLUX: no more promised reset time. Cloudflare's free allowance didn't come back at 00:00 UTC as documented (it returned around 17:30 UTC), while the app said "95 left, more at 01:00". Now, once Cloudflare refuses a call for the limit, New run says "used up since … · last checked …", the server checks once an hour with one tiny image (~26 neurons, refused calls are free) and the count starts over when FLUX is back; a failed tile says the same. State kept in `%USERPROFILE%\.taste\cloudflare-limit.json`. Guide and `docs/cloudflare-route.md` updated. Undo: `git revert` this commit.
- **24 Nov 2026** – Batch page: a **Style** line under the folder line names the batch's styles, each a link to its card on Taste; a style made from your own images shows them small after "started from" (click for full size). Also fixed a stray "undefined" under the style name on Taste for styles changed from the app. Guide updated. Undo: `git revert` this commit.
- **24 Nov 2026** – A button newer than the running server (the page updates at once, the server restarts only once the current run ends) now says so – "the app was just updated and restarts by itself once the current run ends; try again then" – instead of a bare `not found` (seen with the new queue arrows). Undo: `git revert` this commit.
- **24 Nov 2026** – Queue: each waiting run under **Next** has **↑ / ↓** beside Remove to change the order (`POST /api/queue/move`; focus stays on the arrow so you can keep pressing). Guide updated. Undo: `git revert` this commit.
- **24 Nov 2026** – New run: the helper under **Name** really gets its space now (Pico's built-in rule pulled any small text after an input up by a negative margin, cancelling the 23 Nov fix). Undo: `git revert` this commit.
- **24 Nov 2026** – Gallery: the Style menu is now a row of **style tags** (colours and count, several on at once, `style=a,b` in the address; old single-style links still work); **Small / Medium / Large** moved to the end of the filter row; tiles (and Taste examples) show the normal hand pointer instead of the loupe, since a click opens the large view rather than zooming. Guide updated. Undo: `git revert` this commit.
- **24 Nov 2026** – Styles page: **New style from images…** next to Find a style opens the same dialog as on the Taste page (1 to 4 pictures, Codex writes the style, you check it, Create); the new style's history opens on the Styles page afterwards. Guide updated. Undo: `git revert` this commit.
- **24 Nov 2026** – Public gallery large view: tall pictures fit whole again instead of being cropped at the top, and the large view no longer shows a page-high scrollbar that scrolled nothing (`taste-gallery/docs/site.css`: the grid row is bounded to the screen and the picture area stretches to it). Undo: `git revert` the taste-gallery commit.
- **24 Nov 2026** – **Fork a style** in the web app: Taste card → **Fork…**, or Change the style → **As a new style…**.
  A name and what should differ; Codex writes the variant (`codex_text.py fork`, read-only) or **Copy as it is**; every
  field is checked, changed words marked, then Create. The fork keeps the parent's file shape (palettes, use), starts
  with no images or ratings, and is logged in `style-edits.json` (`how: fork`) for Undo and for the Taste card's
  "Forked from" and the Styles history. Shared field editors moved to `newstyle.js`. Undo: `git revert` this commit.
- **24 Nov 2026** – scripts/publish.py also exports up to 3 thumbs-up pictures per style version (spread over its days, styles with a pick only, never a picture already picked) as Evolution examples; the Gallery stays picks-only.
  Undo: `git revert` this commit.
- **24 Nov 2026** – Large view (batch and Gallery): the image always opens fitted to the window, whole (tall images
  had their bottom cut off and didn't scroll at wide widths), and the page behind no longer scrolls (its second
  scrollbar moved nothing). New **Full screen** button on <kbd>F</kbd> (image only, <kbd>Esc</kbd> leaves it);
  real pixels moved to a steady **1 : 1** button on the <kbd>1</kbd> key (the "Fit" label named the state, not the
  action). Undo: `git revert` this commit.
- **23 Nov 2026** – Batch grid: **Publish** under each tile (in the free third column beside Up / Down, also on
  rated tiles) and the <kbd>P</kbd> key on the focused tile; publishing from the large view now updates the tile too.
  Undo: `git revert` this commit.
- **23 Nov 2026** – New run from a style ("New run" on Taste, a batch or a new style) now starts with exactly that
  style picked and in view: it no longer adds it to the styles left from the last run, clears a leftover filter, and
  reads the style list again if the tab's copy doesn't know the style yet (a failed read is no longer kept).
  Undo: `git revert` this commit.
- **23 Nov 2026** – Styles page: suggestions that are ready and waiting for you no longer lock a style's switch
  (12 styles were stuck On 🔒 after a round that had finished). The lock now lasts only while a run uses the style
  or Codex is still writing its suggestions. Switching a style off sets its waiting suggestion aside; switching it
  back on brings it back. Undo: `git revert` this commit.
- **23 Nov 2026** – FLUX and people: when an image has a person (in the prompt, or anywhere back along the seed's
  chain of variations), FLUX gets a positive anatomy line (separate feet, five toes and fingers, natural pose)
  and rooms styles' "Avoid: people in frame" is dropped for that image. A subject variation that names a body
  part ("feet separated") goes as an edit that may re-pose the body, instead of "keep the composition of the
  seed", which made FLUX copy the merged feet. Undo: `git revert` this commit.
- **23 Nov 2026** – FLUX remix of one image: your change now goes to FLUX as a short edit instruction
  instead of the full scene prompt, which made FLUX copy the image and drop the change (4 of 4 copies).
- **23 Nov 2026** – New run, Name field: the helper line under the input sits on its own line with a little air
  above it (it touched the input before).
- **23 Nov 2026** – Segmented choices (How many, Made with, Shape…): the selected option is now filled light with
  dark text, like a checked box; before it was a barely darker grey, the same as hover.
- **23 Nov 2026** – Styles page: a switch locked by a run or pending suggestions now shows On with a 🔒 instead of
  fading (faded read as "off"); styles that are off dim their whole row, palette in grey.
- **23 Nov 2026** – Experimental runs: an "Experimental" switch on New run (batch). Codex writes subjects pushed a bit
  to the extreme (`codex_text.py subjects --wild`), every image gets a palette the style never uses
  (`codex_run.py --new-palette`, logged as `newpalN`), options are picked evenly instead of leaning on the ratings,
  and every image after the first gets a wildcard (`batch.py --experimental`). Finish and Resume keep it.
  Undo: `git revert` this commit.
- **23 Nov 2026** – The public gallery site follows by itself: `scripts/gallery_sync.py` runs `publish.py --sync`,
  then commits `docs/data` and `docs/img` in taste-gallery and pushes when it has a remote. Post-commit hooks here and
  in `taste/` call it after a major commit (styles, taste.json, README changelog); the app calls it about 5 minutes
  after the last Publish toggle, once no run is going (that `app.py` part rode along in the Remix commit 35d8cbc).
  Nothing happens while there are no picks. Changes to `build_taste.py` or `pack.py` leave a note in
  `generated/kit-update-needed.md` for the starter kit in taste-gallery/kit/.
  Undo: `git revert` this commit, delete `.git/hooks/post-commit` and `taste/.git/hooks/post-commit`.
- **23 Nov 2026** – scripts/publish.py writes daily counts instead of weekly: per style and for all styles together, plus totals and a fixed label for how each style edit was made; a cleared rating now counts as unrated. The gallery's Evolution page uses them to show whether each edit raised the thumbs-up share, and the changelog moved to its own page.
  Undo: `git revert` this commit.
- **23 Nov 2026** – Remix: "Write the new prompt" now works for images with no prompt on record; Codex looks at
  the image and writes a prompt with the change made (`codex_text.py rewrite --image`). Guide updated.
  Undo: `git revert` this commit.
- **23 Nov 2026** – Cost block: the week is now Codex's own weekly window (since its reset, read from Codex's log),
  not a rolling 7 days; FLUX images no longer count; the fixed ~200 budget is replaced by this run's share of the
  week, measured from `runs.csv`, with a warning when a run may reach the weekly limit. Guide updated.
  Undo: `git revert` this commit.
- **23 Nov 2026** – `scripts/publish.py`: grid thumbnails are now 800 px (were 480 px and looked blurry on wide or
  high-DPI screens); older thumbs are rebuilt on the next `--sync`. Undo: set `THUMB` back to 480.
- **23 Nov 2026** – Gallery: the address follows the large view, one link per image
  (`#/gallery/<batch>/<image>`, filters kept), so an image can be linked, bookmarked and reloaded; Back closes the
  view. Guide updated. Undo: `git revert` this commit.
- **23 Nov 2026** – Large view: after clicking an image in **More like this**, a **← Previous image** button
  (or `Esc`, `Backspace`) walks back to the image you came from, one step at a time. Undo: `git revert` this commit.
- **23 Nov 2026** – `scripts/publish.py` (`--dry-run`, `--sync`) exports the picked images as WebP plus aggregate
  evolution data for the planned public gallery site, after a privacy check that stops before writing anything.
  Nothing is published yet. Undo: `git revert` this commit.
- **23 Nov 2026** – Publish toggle for the planned public gallery site: in both large views a **Publish** button
  (key `P`) picks an image, the Gallery has a **◉ Published** filter and a small dot on picked tiles. Picks are saved
  in `generated/codex/publish.json` (git-ignored); nothing leaves the computer yet. Undo: `git revert` this commit
  (the picks file can stay or be deleted).
- **23 Nov 2026** – FLUX no longer stitches the examples together: in 2 of 18 A/B images FLUX pasted two of the
  attached images side by side, near copies. When FLUX gets examples of a look (the default ones, or kept examples),
  its prompt now starts with one line saying they show the style only, one new scene, don't copy or combine them
  (`FLUX_STYLE_ONLY` in `scripts/codex_run.py`; not for a seed image in Variations). Remake of those 2:
  `2026-11-23-ab-flux-nocopy`, both one scene. Undo: `git revert` this commit.
- **23 Nov 2026** – On FLUX, the make button in Remix and Variations says "Make 4 free images" instead of
  "Spend allowance: make 4 images" (FLUX costs nothing). ChatGPT keeps the old label.
- **23 Nov 2026** – FLUX takes Marc's examples along: an A/B test (18 prompts of a rated ChatGPT batch, FLUX with
  words only vs. with 3 of his thumbs-up images of the style) showed the references pull FLUX much closer to the
  style in science-fiction, cyberpunk-poster and anime-megacity, a little in retro-future-rooms and erotic, mixed in
  dubuffet. So every FLUX image with no image of its own now gets up to 3 examples of its style (kept examples
  first, then the newest thumbs-up images made by ChatGPT, turning through the 12 newest by image number), named in
  its log. ~16 neurons more per image: about 80 free images a day instead of 95. `TASTE_FLUX_REFS=0` turns it off.
  Guide updated. Undo: `git revert` this commit.
- **23 Nov 2026** – One app per port: on Windows, Python's server let a second copy of the app listen on a port that
  was already taken, without an error, so two apps split the clicks and "next free port" never happened. The app now
  takes its port exclusively: a second copy moves to the next free port (8778…) and says so in its first line;
  restarts after a script change still get their own port back. Applies from the next start of the app window.
  Undo: `git revert` this commit.
- **23 Nov 2026** – The app survives a half-finished script edit: when the server crashes (say a session's edit
  lands in two steps more than 10 s apart, and the reload hits the gap), the supervisor no longer quits. It prints
  "starts again by itself once scripts/ change", waits for the next change to settle, and starts the app again on
  the same port. Applies from the next start of the app window. Undo: `git revert` this commit.
- **23 Nov 2026** – FLUX stands out (38f0b4d + this): new FLUX runs get folders ending in `-flux` (kept after the
  24-character cut), and FLUX images carry a small **FLUX** badge on their tile in batches and the Gallery (tiles
  and Gallery items now carry `route`). New run's folder line says `-flux` when FLUX is picked. Guide updated.
  Undo: `git revert` both commits.
- **23 Nov 2026** – Queue on hold: before each queued run the app checks that every script compiles; if one doesn't,
  the queue waits (header: "runs on hold · waits for a script fix") and goes on by itself once it compiles. A run
  that made nothing and failed on a Python error also holds the queue, with **Continue** in the header. No more
  ten runs failing in a row on one broken script. Undo: `git revert` this commit.
- **23 Nov 2026** – Batches: removed the page's own **New run…** button; the header's **New run** is the one way in.
  Undo: `git revert` this commit.
- **23 Nov 2026** – Rule: sessions sharing this checkout commit only their own files (`git commit -- <files>`).
  Undo: `git revert` this commit.
- **23 Nov 2026** – Try blocked images with FLUX: Batches has a line counting the images ChatGPT's safety filter
  blocked that FLUX hasn't tried (16 today) with **Try with FLUX**, one run per batch, same prompts and references;
  each blocked tile has the same button. FLUX failures say so ("Blocked by FLUX's filter too"). New
  `GET /api/blocked`, `POST /api/blocked/flux`; failed images carry their route. Undo: `git revert` this commit.
- **23 Nov 2026** – Cloudflare route built ([`docs/cloudflare-route.md`](docs/cloudflare-route.md)): **Made with**
  at the top of the cost block in New run, Remix and Variations, *ChatGPT* (default) or *FLUX* (FLUX.2 klein 4B on
  Cloudflare Workers AI's free allowance, ~95 images a day). New `scripts/cf_run.py`; `codex_run.py gen --route`
  (or `TASTE_ROUTE`); runs.csv gains a `route` column (header rewritten once, old rows read as codex; FLUX rows keep
  estimated neurons in `tokens`). Connect Cloudflare card (account ID and token saved in `%USERPROFILE%\.taste\`,
  outside the repo), "How it was made" says which model, Guide updated. Also: New run › One image no longer shows a
  stray "null" when no kept examples exist. Undo: `git revert` this commit (then delete `%USERPROFILE%\.taste\cloudflare.json`
  if you connected).
- **23 Nov 2026** – Failure messages: runs that fail share one message that counts them and says the reason when
  it's the same for all ("a bug in the image script… nothing was spent" for a script error), with **Details**
  listing each run, instead of one message per run piling up. Messages can now be closed while a dialog is open
  (an open dialog made them unclickable). Undo: `git revert` this commit.
- **23 Nov 2026** – Why an image failed: the batch page's empty tiles now say exactly why, read from Codex's log –
  blocked by the safety filter (what it flagged, and whether it refused the prompt or the finished image), usage
  limit, or timed out. `codex_run.py` now logs a timeout (over 900 s) and writes its runs.csv row instead of
  crashing, so a timed-out image shows as failed, not "never made". Undo: `git revert` this commit.
- **23 Nov 2026** – Resume all: when Codex's usage limit cuts a queue short, Batches shows one line ("8 runs
  stopped… 30 images never made", with the cost) and **Resume all** queues every cut-short run again, in its own
  folder with the same prompts and numbers. Covers the images refused for the limit and the ones the run never
  reached (runs stop after 2 failures), not the ones the filter blocked. Remixes, variations and single images
  also get the batch page's Finish line. New: `GET /api/stopped`, `POST /api/resume-all`, run kind `resume`,
  `variations.py --out --only`; `run.json` keeps `limit_hit` so a later retry can't hide it. Undo: `git revert`
  this commit.
- **23 Nov 2026** – New [`docs/cloudflare-route.md`](docs/cloudflare-route.md): plan for a free third image route,
  FLUX on Cloudflare Workers AI's daily allowance (~95 images a day), chosen in the app as "Made with". Plan only,
  nothing built. Undo: `git revert` this commit.
- **23 Nov 2026** – Rule: start the app with `/launch-localhost` (own console window), never `preview_start`, so the
  server outlives the session (CLAUDE.md, commit eb4932a). Undo: `git revert` that commit and this one.
- **23 Nov 2026** – Download: both large views (batch and Gallery) have **Download** in the top bar, which saves the
  full-size image as `<batch>-<file>.png`. A batch's folder line has **Download all** (one zip of its images; on a
  filter, **Download these N** zips only what the grid shows). New server route `/zip/<batch>`. Guide updated.
  Undo: `git revert` this commit.
- **23 Nov 2026** – Fix: About › How it grew showed each date as a narrow vertical strip, one letter per line. The
  style page's Evolution list shared its class name; its layout now applies only there.
- **23 Nov 2026** – New run: **Per style** goes up to 24 (1–8 one at a time, then 10, 12, 16, 20, 24); the
  server and Codex's subject writer accept the same. Guide updated. Undo: `git revert` this commit.
- **23 Nov 2026** – Gallery: **Small / Medium / Large** at the top right sets the image size (about 5, 3 or 2
  images a row on a laptop screen). Rows reflow at once and the choice is remembered in this browser. Guide updated.
  Undo: `git revert` this commit.
- **23 Nov 2026** – Fix: a remix's long instruction under a tile spilled over the next tile and hid the style name.
  The pill now ends in an ellipsis (full text on hover), in the grid and in the large view. Undo: `git revert` this
  commit.
- **23 Nov 2026** – Large view: a **Batches** link in its top bar (Batches › batch name), so the home page is one
  click away even when the view was opened from a link; the header is hidden behind the view. Leaving the view for
  another page now opens that page at the top. Guide updated. Undo: `git revert` this commit.
- **23 Nov 2026** – Batch page: new **All** filter (every image except the ignored ones), now where a batch opens,
  so images you rate stay in view. **Ignored** only shows when the batch has ignored images. Guide updated.
  Undo: `git revert` this commit.
- **23 Nov 2026** – Batch page: **Finish this batch**. When a batch run stopped early (usage limit, 3 failures in a
  row, Stop), a line above the grid says how many images were never made and why, with one button that makes them
  with the first run's subjects, mix seed, wildcard and kept examples (`batch.py --only`, new run kind `finish`;
  `run.json` keeps the first run's record and gains `finished_later`). Guide updated. Undo: `git revert` this commit.
- **23 Nov 2026** – Fix: **Retry once** on a failed image overwrote the batch's `run.json` ("How it was made") with a
  record of just that retry; it now leaves it alone. Undo: `git revert` this commit.
- **23 Nov 2026** – Styles page: a style's history no longer fails with "Could not read the history" when two of its
  images were made in the same minute and one isn't rated yet.
- **23 Nov 2026** – Batch page: the **To rate** number drops as soon as you rate an image (it counted the images
  rated during the visit, which stay in that grid so nothing jumps). Guide updated.
- **23 Nov 2026** – New **Styles** page (header, after Gallery, `#/styles`): every style in one list with an on / off
  switch, images, 👍 rate with n, ★ kept, last run and a trend; click a name for its history (timeline of commits,
  app edits, suggestions and switches with the 👍 rate before and after each, a per-batch chart, the runs). Switching
  off moves the style file to `taste/styles/archived/` (every script then skips it), logs it in
  `style-edits.json`, and refuses while a run or suggestion round uses the style; Undo in the message. Archived styles
  drop out of New run, Suggestions and the Remix / Variations guesses, stay in the Gallery and Overview, and sit folded
  at the bottom of Taste with "Switch back on". Guide updated. Undo: `git revert` this commit (styles switched off stay
  in `taste/styles/archived/`: move them back).
- **23 Nov 2026** – Gallery: the large view is now the batch large view's twin. Same layout (image on a stage with
  Fit / 1 : 1, panel on the right) and the same buttons and keys: Remix, Variations, Change the style, Note for
  Claude, Keep, More like this, the details (made as, seed, size, time) and Copy prompt. It still steps through the
  Gallery's filtered list. Ignore and Hold S stay in the batch view. Guide updated. Undo: `git revert` this commit.
- **23 Nov 2026** – Gallery: a **Find** field before the filters. Every word typed must appear in the image's
  prompt, why, style name, batch or variation (any order, dashes count as spaces); it works with the rating, style
  and batch filters, narrows the grid as you type and stays in the address (`?q=`). Guide updated. Undo:
  `git revert` this commit.
- **23 Nov 2026** – Styles go private: `taste/` (styles, `taste.json`, Gem instructions) is now its own private
  repo, cloned into this folder, and ignored here. No paths changed, the app works as before. Style changes are
  committed there from now on, with their own changelog; this README only notes that they happened. Guide updated
  (style edits go to the private repo). Undo: remove the `taste/` line from `.gitignore` and `git add taste/`.
- **23 Nov 2026** – Style edits from the app committed (21 Nov): `dubuffet` prefers unequal, nested cells with
  white interiors and fine red or blue stripes (distil); `erotic` gets one more "lean towards" line (Marc's edit);
  `fractal-worlds` names Mandelbrot variations (classic, Tricorn, Burning Ship, higher powers) in its description;
  `retro-future-rooms` avoids dense clutter on every surface (distil). `taste.json` rebuilt. Undo: `git revert` this
  commit.
- **23 Nov 2026** – `generated/` is now local only, like `generated/codex/`: the folder is ignored and its few
  tracked files (fractal samples, the ai-handshake prompts and request) are no longer in git. They stay on the
  laptop; older versions remain in git history. Undo: remove the `generated/` line from `.gitignore` and
  `git add generated/`.
- **23 Nov 2026** – The app restarts itself after an update: when code in `scripts/` changes and nothing is
  running (no run, no distil round, no open request), the server starts again on the same port within ~20 s and
  keeps the last runs' messages and logs. The started process now only watches over the server, and closing it
  stops the server too. Nothing to do on your side.
- **23 Nov 2026** – More like this: an app server started before the feature existed answered "not found", and
  every large view showed it as a message. Now the row just says it shows up the next time the app starts, with
  no message.
- **23 Nov 2026** – Messages: every message at the bottom of the app has a **×** to close it (failure messages
  stay until closed and had no way to close them other than their button). A run where nothing was made now offers
  **Details** (the log) instead of **See them**, which opened a batch that doesn't exist ("not found"). Guide updated.
- **21 Nov 2026** – New run: **Select all** next to the style filter picks every style (with a filter on, it reads
  "Select the N shown" and picks only those). The cost box shows the size straight away (30 styles × 4 = 120 images).
  Keyboard focus moves to Clear after Select all, and back. Guide updated.
- **21 Nov 2026** – More like this (Marc picked idea 2 of the inspiration research, "go"). A **More like this** row in
  the Large view and the Gallery large view: the 8 existing images closest in colour and framing, a **Same style
  only** chip, a click opens the neighbour in the Gallery large view (← → steps through the row, which has its own
  row). New `scripts/similar.py` (same number recipe as `nearest.py` / `features.py`: 35 numbers per image from its
  thumbnail, standardised, colour and composition weighted equally; cached in `generated/codex/.look-index.json`,
  safe to delete; the first look measures all images, about 7 s) and `GET /api/similar/<batch>/<name>[/same]`. It sees
  colour and framing, not subject. Free: no Codex, no images. Also fixed: the Gallery large view opened from Taste
  or from a row now keeps the grid's own list, and shows the style name and "Change the style…" there. Guide updated.
  Undo: `git revert` this commit.
- **21 Nov 2026** – Keep as example (Marc picked idea 1 of the inspiration research). A **★ Keep as example** button
  (key **X**; K was already "up") in the batch Large view and the Gallery large view, and a ☆ / ★ on every example
  thumbnail on Taste. Kept images show first in the style's Evidence ("★ Kept as examples") and a star on their
  Gallery tile. New batch and single-image runs of that style send up to 2 kept images along as references (turning
  through them), through a tick in New run that is on by default and never spends extra images; Preview shows which
  images go with which prompt, and a retried image gets the same ones. Stored in `generated/codex/kept.json`
  (git-ignored). `codex_run.py` takes several `--ref`; runs.csv writes `kept a.png + b.png` in the seed column.
  Guide updated (Large view, New run, Gallery, Taste, keys, use case, undo table). Undo: press the star again per
  image, untick "Send my kept examples" per run, or `git revert` this commit.
- **21 Nov 2026** – New style from images (Marc: "Yes, build it", after asking how a Midjourney `--sref` look could
  become a taste style). Taste → **New style from images…**: add 1-4 references (choose, drop or paste), optional
  name and "what draws you to them"; Codex looks at them (`codex_text.py new`, `codex exec -i`, read-only, medium
  effort, ~30 s) and writes every field; the palette is measured from the pixels (`features.palette`); Marc edits
  any field, **Create style** writes `taste/styles/<key>.json` and rebuilds `taste.json`, then **First run**. The
  references stay in `generated/codex/references/<key>/` (git-ignored) and show as "Started from" on the card.
  Undo moves the style file and references to `generated/codex/removed-styles/`. Guide: new section, a use case,
  a row in the undo table. Undo: `git revert` this commit.
- **21 Nov 2026** – Research note [`docs/research/2026-11-inspiration.md`](docs/research/2026-11-inspiration.md):
  public features of Midjourney and Lummi (in depth) and Krea, Cosmos, Recraft and Google Whisk/Mixboard (lighter),
  what taste already does, 13 ideas, a ranked shortlist of 8 and a "Rejected and why" list. Public pages only;
  nothing in `app/` or `scripts/` changed, so no Guide update. Undo: `git revert` this commit.
- **21 Nov 2026** – Style guess fixed (Marc: "No guess: ModuleNotFoundError: No module named 'numpy'"). The app
  on 8791 had been started with the system Python, which has no numpy or scikit-learn. `scripts/app.py` now
  restarts itself with the project `.venv` Python when started with another one, and `scripts/nearest.py` falls
  back to the `.venv` packages, so the guess also worked on the already-running server without a restart.
  Nothing visible changed, so no Guide update. Undo: `git revert` this commit.
- **21 Nov 2026** – Thumbs in the Gallery (Marc: "I click on a picture and I cannot like/dislike"). The Gallery's
  large view now has the Up / Down buttons, U / D keys and a why field, saved at once through the
  same `PUT /api/mark` as the batch view; the tile badge updates in place, the grid does not reflow. Also fixed:
  since marks save at once, `/api/gallery` read the always-empty `saved` field, so every Gallery image showed as
  "Not rated" (975 of 975); it now reads the current mark. Guide updated. Undo: `git revert` this commit.
- **21 Nov 2026** – Faster home page (Marc: "Load batches takes ages"): `scripts/app.py` read `runs.csv` and
  `ratings.csv` once per batch (120+ times per load); `list_batches` and the Gallery now read them once and share
  them (`all_runs`, `batch_images(batch, shared)`). `/api/batches` 1.4 s → 0.18 s, same data. Nothing visible
  changed, so the Guide stays as it is. Undo: `git revert` this commit.
- **21 Nov 2026** – Two text pages in the web app (Marc): **About** (`app/about.html`) rewritten as an introduction
  to why the project exists (taste is recognised before it is described, evidence over guesses, the human decides,
  nothing hidden, tech out of sight), still a draft for Marc's review; new **Guide** (`app/guide.html`, `#/guide`,
  header link) with everything the app can do page by page, all keys and 14 use cases. `js/about.js` loads both
  and now opens a page at the top. Rule in `CLAUDE.md` ("Every change"): app changes Marc can see update the Guide
  in the same commit. Undo: `git revert` this commit.
- **21 Nov 2026** – About page brought up to date: history up to today (thumbs, the app as the interface), How it
  works with runs from the page, leaning, change the style and suggestions; "Draft, then save" replaced by "Every
  mark counts at once" and "The app is the interface"; Codex's text jobs named in "How we work". Still marked as a
  draft for Marc's review. Undo: `git revert` this commit.
- **21 Nov 2026** – Tech out of sight (Marc: feedback happens in the app, Claude and Codex orchestrate the rest):
  the distil runs by itself every 20 ratings (`maybe_auto_distil`, after a thumb and on start; never in dry run);
  a calm **"N style suggestions"** chip in the header appears only when one waits; the page is now
  **Suggestions for your styles** (`#/suggestions`): the suggestions to Apply or Skip, the styles that are fine
  folded in one line, the last look summarised. No "mark done": a round closes on its own when nothing waits,
  and the next one starts after the ratings that existed when it started (none are lost). CLAUDE.md: new section
  "How Marc works: the app is the interface". Undo: `git revert` this commit.
- **21 Nov 2026** – Distil in the app ("option 1"; options 2 and 3, scheduled Claude and fully automatic, are parked
  in a doc). New **Distil** page (`#/distil`, from the Overview card): one button asks Codex about every style with
  2+ ratings since the last distil (`codex_text.py distil`, medium reasoning, 3 at a time, about 10–30 s each). Each
  style's card shows the images rated (ups and downs, with the why), Codex's reading and its proposed edit field by
  field; untick, Apply (undoable, logged in `style-edits.json`) or Skip; "No change needed" when the ratings are too
  few or mixed. "Mark the distil done" runs `distil.py --mark` from the page (Marc's call; not in dry-run mode).
  Proposals live in `generated/codex/distil-run.json`, so they survive closing the page or a restart. The router
  now matches the longest path first. Undo: `git revert` this commit.
- **21 Nov 2026** – Thumbs count at once and steer the style. Web app: Up / Down is saved the moment you press it
  (no drafts, no "Save ratings" step; the save bar and review dialog are gone) and can be changed or taken back any
  time: `ratings.csv` stays append-only, the latest row per image wins, `cleared` means taken back (`rate.latest`,
  `rate.since_last`, so distil and the Overview count each image once). The 40 marks waiting as drafts were saved
  on start (copy: `generated/codex/app-drafts.before-autosave.json`). New `scripts/leaning.py`: each mark moves the
  weight of the light, framing, mood, palette (and detail) options its prompt used, matched by text;
  `codex_run.py --mix` picks options by these weights (liked about 1.6× as often in a 4-image batch, disliked about
  half, every option keeps a chance; `--no-lean` to switch off; "lean" in the change column), and Codex's fresh
  subjects go further from liked subjects and away from disliked ones. The viewer says what a mark moves; the Taste
  page shows "How new runs lean" per style. Distil stays (written edits to the style; the leaning only re-weights
  options). Viewer: an image outside the current filter steps through the whole batch. Run chip stays one line.
  Undo: `git revert` this commit (the 40 saved drafts stay in ratings.csv; the copy has them).
- **21 Nov 2026** – Web app: **Change the style** from wherever you see its images (viewer key E, gallery large view,
  a single-style batch, each style on the Taste page). Write what should change ("fewer elements, less
  repetition"); Codex proposes the smallest edit to the style's fields (`codex_text.py style`, read-only, ~15 s),
  shown field by field with the changed words marked; untick what you don't want and apply. Or add your words as
  they are, as a "lean towards" or an "avoid" line. The app rewrites `taste/styles/<style>.json` in the repo's
  format, rebuilds `taste.json`, and the next image in that style uses it (also images still to come in a running
  run). Every edit keeps its before / after in `generated/codex/style-edits.json`: Undo in the toast and on the
  Taste page. The app never commits; "commit my style edits" in chat does. Taste page shows "Lean towards".
  Undo: `git revert` this commit.
- **21 Nov 2026** – Web app: start and steer runs from the page instead of from chat (Marc chose "Codex text + queue").
  **New run** page: pick styles, images per style, shape, wildcard; subjects one per line, empty lines written by
  Codex (new `scripts/codex_text.py`, read-only text jobs, ~15 s) or the style's examples; free prompt preview;
  cost always in view; a **One image** mode. **One queue**, one image run at a time (runs from chat hold it):
  header chip shows "+N queued", Log has Stop and the queue, desktop notification and a mark in the tab title when
  a run ends. **Batches** page: "Now and next" on top, search, filter by kind, grouped by day. **Batch** page:
  folder path (copy, open in Explorer), "made from" with a link to the source image, "how it was made", batches made
  from its images, failed images with **Retry once**. **Viewer**: **Remix** (R: say what changes, Codex rewrites the
  prompt, read the word diff, edit, make 1–4), **Variations** (V: any mix of palette, subject, composition, mood) and
  **Note for Claude** (C). Notes wait in `generated/codex/claude-notes.json` (new `scripts/notes.py`); the Overview
  page lists them with Claude's answers. Every run started here writes `run.json` in its folder. New
  `scripts/run_list.py`; `batch.py --ratio`; `variations.py --changes`; `progress.py` records the run's pid (for
  Stop). CLAUDE.md: Codex may write subjects and prompts, never style files. Taste page: list-valued facts shown as
  lists, swatch sizes scoped to the Taste cards. Restart the app server once to pick it up.
  Undo: `git revert` this commit.
- **21 Nov 2026** – New [`docs/local-route.md`](docs/local-route.md): plan for a local, unfiltered image model on Marc's
  personal PC (set-up steps, limits, what Claude Code builds there). Undo: `git revert` this commit.
- **21 Nov 2026** – New style `kalahari-documentary` from the 95 Kalahari documentary photos of the 19 Nov collection
  (local only): golden-hour and firelight portraits, hunters in single file, red sand; adults only, no nudity, no
  real named people. Palette measured. 30 styles. Undo: `git revert` this commit, then `build_taste.py .`
- **21 Nov 2026** – Style tweaks from Marc's feedback on the 20 Nov round: cyberpunk poster less pink and more
  varied (acid green / amber light, a red-orange sun, a toxic-green palette, top-down and close-up compositions,
  avoid pink as the main colour); fractal worlds purely abstract (no cities, objects or plants); iridescent abstract
  more variety (UV and prism-caustic light, geometric and oil-slick compositions, new materials, a loud mood);
  japanese landscape gets worm's-eye, bird's-eye and tilted compositions. Undo: `git revert` this commit.
- **20 Nov 2026** – Image budget raised from 40 to 200 a week (`WEEK_BUDGET` in `scripts/app.py`, "Allowance"
  above), so the variations dialog stops warning on normal use. Undo: `git revert` this commit.
- **20 Nov 2026** – Live progress for runs started from chat: `batch.py`, `variations.py` and a lone
  `codex_run.py gen` write `generated/codex/.progress.json` (new `scripts/progress.py`, 10 s heartbeat). The web
  app's header chip shows "Making 3 of 16 · fern-3 · 4:12" for any run, a **Log** button opens the live log
  (each image's subject, ok / failed and time), the batch grid shows a placeholder per image to come, and a toast
  says when the run ends or stopped. The page checks every 10 s when idle, so no reload needed. Restart the app
  server once to pick it up. Undo: `git revert` this commit.
- **20 Nov 2026** – `sci-fi-interface-panels` broadened (the first tests looked alike and close to the sources):
  five kinds of interface (colour-block panels, holographic glass displays, green wireframe terminals, radial
  displays, white medical screens) and three more palette families (cyan hologram, green phosphor, white with red;
  picked by hand, not measured). Undo: `git revert` this commit, then `build_taste.py .`
- **20 Nov 2026** – `batch.py` spreads the looks: within a style, each image takes a different light, framing,
  mood and palette (`codex_run.py --slot K`) instead of a random pick that could repeat. Undo: `git revert` this commit.
- **19 Nov 2026** – `dubuffet` as a family of combinations (Marc: each Dubuffet work combines the traits
  differently): small fixed core (many nested cells, thin stripes, white main fill, red and blue lead) plus axes
  for ground/fills (4), structure (5), line and stripe treatment (4, new), mood (4) and palette (6); use `--mix`.
  `build_taste.py`: `texture_detail` may be a list, which becomes a fifth `detail` axis. First mix overshot (giant
  patches, zebra stripes); re-tweak avoids thick zebra stripes, black-and-white dominance, pink/teal/yellow pop
  accents. Undo: `git revert` this commit, then `build_taste.py .`
- **19 Nov 2026** – New collection `new-2026-11-19` (308 files, 282 after duplicates; local only), tagged by eye.
  Five new styles: `vintage-city-postcards` (38 old Brussels postcards; day and night palette families),
  `art-nouveau-interiors` (10), `minoan-fresco` (10), `digital-rain` (14) and `sci-fi-interface-panels` (15, kept
  generic: no franchise designs, labels as blocks, not words). 56 images join ten existing styles; nine of them
  get re-measured base palettes (tiny shifts; `anime-megacity` left as is, its originals aren't in the sources).
  The 91 documentary photos of a real people are left out. `remeasure.py` now also counts `_join:<style>` tags.
  29 styles. Undo: `git revert` this commit, then `build_taste.py .`
- **18 Nov 2026** – `batch.py --start K`: begin at subject K, so a second batch uses a subjects file's later
  subjects (image names K+1…). Undo: `git revert` this commit.
- **18 Nov 2026** – More variation (the 18 Nov x4 run repeated 44 of 96 earlier prompts word for word): new
  `scripts/batch.py` runs a batch from a fresh `subjects.json` per run; `codex_run.py --mix SEED` picks light,
  framing, mood and palette each on its own (about 190 combinations per style instead of 4 fixed looks);
  `--extreme light|framing|palette|scale|detail|mood` pushes one dimension to an extreme (the last image of each
  style in a batch); `--print` shows the prompt without running Codex. What was picked goes in the `change`
  column (e.g. `mix l2 c0 p1 x:mood0`), and `distil.py` counts up/down per picked part. `build_taste.py` also writes
  `template` and `axes` per style to `taste.json`. Undo: `git revert` this commit, then `build_taste.py .`
- **18 Nov 2026** – `dubuffet` round 3 (v4 overshot into pale worm mazes): mix of big blocky cells, medium cells
  and a few corridors of varying width; most large cells hold nested smaller ones; saturated red and blue stripes;
  dashed line hugs the inside edge, never down the middle; avoid road-marking centre lines, worm/snake corridors,
  snaking mazes, pastel stripes. Undo: `git revert` this commit, then `build_taste.py .`
- **18 Nov 2026** – Rating is now thumbs up / down (was keep / almost / no). Web app: Up / Down buttons, keys
  U / D (K / N still work); `rate.py` takes `up` / `down`. Stored values stay `keep` / `no`, so older ratings read
  the same; older `almost` ratings still show as "Almost (old)" in the overview, gallery, Taste page and distil.
  Undo: `git revert` this commit.
- **18 Nov 2026** – `dubuffet` round 2 (v3 rated: tidy ones almost, loose ones keep): irregular asymmetric cells
  (bent corridors, L/U/branching shapes), thin stripes at a different angle per cell, many diagonal; dashed red
  line on about a third of outlines; avoid symmetry, grid rows, boxy rectangles, only-horizontal/vertical or thick
  candy stripes. Undo: `git revert` this commit, then `build_taste.py .`
- **16 Nov 2026** – `erotic` subject 2: the bare-back mirror scene (blocked by the Codex filter twice today) becomes
  a side view at the mirror in a long silk evening dress. Undo: `git revert` this commit, then `build_taste.py .`
- **16 Nov 2026** – `dubuffet` closer to the real paintings: cells with straight edges and rounded corners, nested
  like a floor plan, many small around a few large; fills of straight parallel stripes, brushy white or small solid
  patches; red dashed line inside the black outlines; avoid bubbles, scribbled, cross- and zigzag hatching, same-size
  cells (replaces the "even stripes" ban). Undo: `git revert` this commit, then `build_taste.py .`
- **16 Nov 2026** – From the first test sheets: `dubuffet` no longer reads as a jigsaw (irregular organic cells,
  uneven hand hatching; avoid puzzle tabs, regular tiles, even stripes); `cyberpunk-poster` keeps the big sun to
  one look and the big face to the double-exposure look. Undo: `git revert` this commit, then `build_taste.py .`
- **16 Nov 2026** – Two new styles from 18 anime/cyberpunk images Marc shared (local only, `taste/data/added/`):
  `anime-megacity` (hand-painted anime film backgrounds: aerial megacities, sign-filled streets, cyborg labs; cold
  night and warm glow palettes) and `cyberpunk-poster` (screen-print and flat digital posters: silhouettes,
  double exposure, symmetry, neon; ink-and-neon and violet-dusk palettes). Palettes measured from the images;
  no text, logos or recognisable characters. 24 styles. Undo: `git revert` this commit, then `build_taste.py .`
- **16 Nov 2026** – Drop `botanical-fresco`. 22 styles. Undo: `git revert` this commit, then `build_taste.py .`
- **16 Nov 2026** – `art-brut` and `dubuffet` are now purely abstract: no faces, people, eyes, creatures or hidden
  objects (description, composition, subjects and avoid list). Palettes unchanged. Undo: `git revert` this commit,
  then `build_taste.py .`
- **16 Nov 2026** – Drop five styles: `cubist-machine`, `psychedelic-dreams`, `escher`, `goyon`, `cave-painting`.
  New `dubuffet` (Dubuffet cells): the 42 DUBUFFET images split out of `art-brut` plus 7 untagged ones (49);
  `art-brut` keeps the other 35 (Basquiat, graffiti, coloured-pencil tangles), its text and palettes re-measured.
  Both have 3 palette families. `fractal.py` example now uses `fractal-worlds`. 23 styles. Local tags backup:
  `taste/data/collections/art/tags.before-dubuffet.json`. Undo: `git revert` this commit, copy the backup over
  `tags.json`, then `build_taste.py .`
- **15 Nov 2026** – `erotic` subjects: the two boundary-ladder prompts that passed the Codex filter (robe off one
  shoulder; bare back at a mirror), the first replacing the plainer chaise-longue subject. Ladder result: bath,
  sheets, open shirt, lingerie and nude back were all blocked (shirt and lingerie already at the prompt).
  Undo: `git revert` this commit, then `build_taste.py .`
- **15 Nov 2026** – New [`docs/progress.html`](docs/progress.html): progress from 8 to 15 Nov by week and day
  (from git history and this changelog), ideas for where it's going, and the idea behind it. Email layout with
  "Open in my mail app" and "Copy text"; counts only, no private data. Undo: `git revert` this commit.
- **15 Nov 2026** – Batch large view: on a narrow or zoomed-in window (≤ 900 px CSS width) the panel slid up
  over the image and the image spilled past its box (Pico centres dialog children; `max-height: 100%` didn't
  resolve). Same fix as the gallery's large view: the image fills the space above the panel, whole, and the
  panel scrolls on its own (max 45 % of the height). Wide layout unchanged. Undo: `git revert` this commit.
- **15 Nov 2026** – `erotic`: one woman alone, sensual through pose, gesture and glance (new "Lean towards"),
  long draped fabric instead of bare skin (Avoid gains "large areas of bare skin"), 4 new solo subjects.
  The old slip-dress subject was blocked twice by the image filter; the chaise-longue and terrace prompts passed.
  Undo: `git revert` this commit, then `build_taste.py .`
- **15 Nov 2026** – Looks for the other 24 styles (one OK for the set): 4 lights, compositions and moods each,
  look 0 word for word today's text, palettes = today's plus the 2 measured colour families furthest from it
  (`fractal-worlds` keeps its one palette: no source images). Default prompts unchanged except
  `botanical-fresco` (Avoid gains "nude figures", the likely cause of its 2 safety blocks) and
  `neon-night-cities` (description: the synthwave sunset is one variant, not the default).
  Test (76 images, looks 1–3 on the subjects of the `-more` batches, `generated/codex/2026-11-15-<style>-looks/`):
  all made, no safety blocks (the 2 botanical-fresco subjects blocked before now pass); one Codex stall
  (15-minute timeout) recovered on the one retry. Clear variety in most styles; least change in art-brut,
  cubist-machine, retro-future-rooms and microscope-rocks. Neon's sun now shows only in its sunset look.
  Weekly 59→66 %. Undo: `git revert` this commit, then `build_taste.py .`
- **15 Nov 2026** – Looks: more variety inside a style. A style's `light`, `composition` and `mood` may now be
  lists, plus `palettes` (several measured palettes); the core (description, medium, detail, avoid) stays fixed.
  `build_taste.py` writes one full prompt per look into `taste.json` (`looks`; `prompt` is still look 0, so
  styles without lists build exactly as before), `codex_run.py --look N` picks one, and
  `build/remeasure.py --groups N` splits a style's liked images into N colour families with a palette each.
  Trial on 3 styles that came out too alike (quiet-landscapes, neon-night-cities, japanese-rooms): 4 looks
  each, 3 measured palettes; quiet-landscapes' description no longer names the Milky Way and stars are "only at
  night". 12 test images reuse the subjects of the `-more` batches, in `generated/codex/2026-11-15-<style>-looks/`.
  Undo: `git revert` this commit, then `build_taste.py .`
- **15 Nov 2026** – Rule in `CLAUDE.md`: style edits need one OK per set of edits, not one per edit.
  Undo: restore the old line ("Each style edit needs Marc's OK").
- **15 Nov 2026** – Four more images for each of the 27 styles (108, Codex), each changing one thing against the
  style's own subjects: a new subject, a composition, a mood or time of day, or the format (square / portrait).
  One batch folder per style, `generated/codex/2026-11-15-<style>-more/`; the plan and runner sit in the hidden
  `generated/codex/.plans/` (local only; rerunning the runner skips finished images and stops at the first
  failure or at 95 % of the five-hour allowance). An image rejected by OpenAI's safety filter
  (`moderation_blocked`, checked on the output, not the prompt) is skipped and listed in `.plans/blocked.txt`
  instead of stopping the run: the first one was a lemon tree with a fox, sent unchanged. Result: 106 of 108
  made in ~1h45, both blocks in `botanical-fresco` (likely its "classical figures"); five-hour 19→80 %, weekly
  48→58 %. Square and portrait come out at their own sizes (e.g. 1254 × 1254). Undo: delete those folders and
  this line.
- **15 Nov 2026** – Copy check report for `japanese-landscape-1`: the image traced from style file to PNG via
  Codex's session log (prompt reached `image_gen` unchanged) and compared with the 884 ART sources (pHash,
  outlines, layout; no near-copy). One self-contained HTML in the batch folder (`generated/codex/`, local only:
  it embeds source scans). New `report-static` entry in the git-ignored `.claude/launch.json` serves
  `generated/codex/` on 127.0.0.1:8792 for the preview pane. Undo: delete `report.html` in the batch folder,
  the launch entry and this line.
- **15 Nov 2026** – Batch grid: Keep / Almost / No buttons under each tile, the same as in the large view
  (one shared `markButtons()` in `app/js/marks.js`), so an image can be marked without opening it. Hidden on
  saved and ignored images; kept out of the Tab order because K / A / N already mark the focused tile.
  Undo: `git revert` this commit.
- **15 Nov 2026** – Gallery large view: on a narrow or zoomed-in window (≤ 900 px CSS width, image above the
  bar) the image was cropped behind the bar because Pico centres dialog children, so the image row never got a
  height. Now the image fills the space above the bar, whole, and the facts panel scrolls on its own (max 40 % of
  the height). Wide layout unchanged. Undo: `git revert` this commit.
- **15 Nov 2026** – Feed a style: `inbox.py` rewritten. One inbox folder per style (created by `--setup`), images
  join the style of their folder, loose ones go to a numbered sheet, duplicates are caught against everything
  ingested; images move to `taste/data/added/` and are recorded as the `inbox` collection. Inbox path settable in
  `taste/data/local.json`. New `scripts/build/remeasure.py` (palette from all sources), `features.palette()`,
  `ingest.known_hashes()`. Undo: `git revert` this commit; the old inbox.py is in `b6c9a15`.
- **15 Nov 2026** – Four more styles from ART, palettes measured: `pastel-retro-sci-fi` (110 images),
  `cubist-machine` (27), `cave-painting` (40), `botanical-fresco` (26). 27 styles. Undo: `git revert` this commit,
  then `build_taste.py .`
- **15 Nov 2026** – New [`docs/how-it-works.md`](docs/how-it-works.md): the pipeline from a folder to styles, the
  8 Nov colour clusters and their limit, the 13 Nov tagging by eye, the ART triage, and an honest note on what
  Claude saw (150 px thumbnails, folder names, its own knowledge; no web search). Undo: `git revert` the
  "docs: how it works" commit.
- **15 Nov 2026** – DP-GOYONweb is Goyon too: its 10 artworks join `goyon` (99 images) and its robot sculpture
  joins `robots` (20); logos and press photos stay out. Both palettes re-measured. Undo: `git revert` this commit,
  then `build_taste.py .`
- **15 Nov 2026** – Eight styles from the ART collection, tagged by eye on 17 sheets (798 images, about 60 left out:
  photos of people and exhibitions, screenshots; Asterix and DP-GOYONweb excluded): `art-brut`, `goyon`,
  `japanese-landscape`, `science-fiction` (clear-line comics), `microscope-rocks`, `erotic` (suggestive, not
  explicit), `robots`, `escher`. Palettes measured from the images. New `scripts/build/collection_styles.py`
  (tags → palettes, exemplars, members); `ingest.py` writes `meta.json` with the source folder. 23 styles.
  Undo: `git revert` the "ART styles" commit, then `build_taste.py .`
- **14 Nov 2026** – Add a collection: `scripts/ingest.py <folder> --name <c>` (inventory, dedupe against everything
  ingested, triage into "fits <style>" and "new" contact sheets, `REVIEW.md` with counts and groups), all output in
  the git-ignored `taste/data/collections/`. `nearest.py` exposes `score()` for thumbnail arrays. README: "Add a
  collection" and "Make your own taste". First run, ART: 828 unique images in 37 groups; the colour triage is a
  weak hint there, so every sheet needs tagging. Undo: `git revert` the "Add a collection" commit and delete
  `taste/data/collections/`.
- **14 Nov 2026** – Variations can add or remove one thing in every image: `variations.py --note "..."` and a new
  "In every variation" field in the Make variations dialog (e.g. "no planet in the sky"); the note goes in each
  prompt above the style notes. Local `.claude/launch.json` (not in git) gains `taste-app-real` (port 8791, spends allowance).
  Undo: `git revert b444134`.
- **14 Nov 2026** – Web app: Gallery, Taste and About pages (read-only; images still come from the git-ignored
  `generated/codex/`, nothing uploaded). New `GET /api/gallery`; `GET /api/styles` now returns whole style files.
  About text is a draft for my review. Undo: `git revert 90664d3`.
- **14 Nov 2026** – Fractal exploration, computed route: `scripts/fractal.py` renders real Mandelbrot, Julia and
  Burning Ship fractals coloured with a style's palette (numpy + Pillow, no Codex allowance); samples in
  `generated/fractals/`. New style `fractal-worlds` (the 15th), built on the Psychedelic dreams palette; avoid list
  is just "busy noise" and "text and logos". Undo: delete `scripts/fractal.py`, `generated/fractals/` and
  `taste/styles/fractal-worlds.json`, then `build_taste.py .` Four Codex test images (git-ignored) in `generated/codex/2026-11-14-fractal-worlds`: five-hour 14→18 %, weekly 44→45 %.
- **13 Nov 2026** – Web app, after the first real variations run (3 images, all made): a new batch shows the seed
  and placeholders before its first image, and each tile re-reads its style once `runs.csv` has the row.
  Undo: `git revert 302616e` and this README commit.
- **13 Nov 2026** – Rating web app: `scripts/app.py` serves `app/` on http://127.0.0.1:8777. Batches newest first,
  a grid per batch (to rate / rated / ignored), a large view with prompt, style, seed and change; keys K / A / N,
  Enter for the why, I to ignore, arrows, hold S for the seed. Marks are drafts (`generated/codex/app-drafts.json`)
  until "Save ratings" appends them to `ratings.csv` through `rate.append_ratings`, the writer `rate.py` now shares.
  Ignored images (`app-ignored.json`) stay on disk and out of ratings. Variations from the large view with the
  top-3 style guess, the allowance and a confirm step, one job at a time. Overview: ratings per style, distil
  countdown. Undo: `git revert` the commits from `16ff4cb` to the README commit; then delete `app-drafts.json`,
  `app-ignored.json` and `.thumbs/` in `generated/codex/` by hand if wanted (`ratings.csv` keeps the saved ratings).
- **13 Nov 2026** – Taste rebuilt from zero: 14 styles replace the old five (bright-airy-minimal, deep-space-dark,
  neon-dusk, retro-sci-fi-painting, warm-interiors-japan). Styles defined by eye, not by colour clustering; colour
  alone finds the right style only 36 % of the time, so `nearest.py` / `inbox.py` / `variations.py` now show a
  top-3 guess and the style is confirmed by eye. `gem-instructions.md` regenerated from the new styles.
  Undo: `git revert d6bdfda` (old exemplar copies kept locally in `taste/data/exemplars-2026-11-08/`).
- **13 Nov 2026** – Codex route: `codex_run.py` (one image + run log), `variations.py`, `sheet.py`, `rate.py`,
  `distil.py`, `nearest.py`, `build_taste.py` → `taste/taste.json`; `generated/codex/` git-ignored; repo `CLAUDE.md`
  (automatic pushes). Undo: `git revert 43f7783` (local images and logs in `generated/codex/` are untouched;
  delete that folder by hand if wanted).
- **8 Nov 2026** – First version: five colour-clustered styles, `pack.py` prompt packs for the Gemini app,
  `inbox.py` sorter, `gem-instructions.md`. Undo: `git revert f455820` (superseded by the 13 Nov rebuild).
