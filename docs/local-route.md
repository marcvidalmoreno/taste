# Local route (this laptop)

A second way to make images, next to Codex: open image models running offline on this laptop through ComfyUI,
with no tokens and no daily limit. Same styles, same rating app. Decided 21 Nov 2026 for a personal PC only;
changed 25 Nov 2026 (Marc): it runs on this laptop.

## Why
- Codex blocks the sensual end of the `erotic` style (Manara-like European comics: robe off a shoulder passes,
  a bare back, lingerie or a bath are blocked). A local model can do artistic adult nudes in that tradition.
- No allowance: images cost only electricity and time.

## Limits (fixed, not up for change)
- Adults only, always. No minors in any image, ever, and nothing sexual involving real or named people.
- Sensual and artistic nudes yes; explicit sex scenes no.
- `kalahari-documentary` stays documentary: no nudity, no children (see its avoid list).
- Model files come only from sources Marc picks and downloads himself.

## How it runs (25 Nov 2026)
- ComfyUI in `%USERPROFILE%\ComfyUI` (Intel Arc), API at `http://127.0.0.1:8188`. It starts by itself, hidden,
  when a local run needs it, and lets go of the memory after the run.
- Eight models, each with a badge in the app: FLUX local (FLUX.2 klein 4B), Z-Image (Z-Image Turbo 6B),
  Playground (Playground v2.5) and, since 26 Nov 2026, four SDXL community fine-tunes: DreamShaper XL Lightning,
  Juggernaut XL Lightning, ZavyChroma XL v10 and Animagine XL 4.0 (CreativeML Open RAIL++-M; settings in
  `local_run.SDXL`), and since 24 Dec 2026 FLUX dev (below). The Models page compares them and sets each style's default.
- `scripts/local_run.py` makes one image; `codex_run.py gen --route local --model <m>` calls it, so batches,
  remixes, variations, contact sheets and ratings work unchanged. Runs log to `generated/codex/runs.csv` with
  route `local` and session `local:<model>`.
- Local only (Models page): only these models run, and Ollama writes subjects and prompt rewrites
  (`codex_text.py --local`). ComfyUI and Ollama never hold memory at once: a text job waits for
  ComfyUI's images (any app's), asks it to unload and waits for the memory (`local_run.make_room`).

## FLUX dev (24 Dec 2026)
- FLUX.1 [dev] 12B by Black Forest Labs, as city96's 4-bit file: the full and 8-bit versions are too big for this
  laptop's memory. Slow and picked on purpose: median 6 min 39 s per image at 1024 x 1024 (FLUX local: 44 s on the same prompts).
- Files in `ComfyUI\models`: `diffusion_models/flux1-dev-Q4_K_S.gguf`, `text_encoders/t5xxl_fp8_e4m3fn.safetensors`,
  `text_encoders/clip_l.safetensors`; it shares Z-Image's `vae/ae.safetensors`. Needs the ComfyUI-GGUF add-on
  (`custom_nodes/ComfyUI-GGUF`, commit 6ea2651) and `gguf` 0.19.0 in ComfyUI's Python.
- Settings: 20 steps, guidance 3.5, cfg 1, euler / simple; the full prompt, no negative. From a seed image: img2img,
  denoise 0.55, as Playground. In the one real check it kept the layout and palette and ignored "at night".
- Memory: a run needs about 14 GB free at the start or it gets slower; it uses all of the laptop's memory at its peak.
- Licence: FLUX.1 [dev] Non-Commercial License v1.1.1. The model is for non-commercial use; the images may be used for
  any purpose, with exceptions (section 2d).
