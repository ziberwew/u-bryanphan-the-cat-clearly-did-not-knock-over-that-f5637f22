# The Cat Clearly Did Not Knock Over That Mug

[![competition](https://make.fun/badge/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22.svg)](https://make.fun/bounty/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22)
[![rank](https://make.fun/badge/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22/ziberwew/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22/rank.svg)](https://make.fun/bounty/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22)
[![reward](https://make.fun/badge/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22/ziberwew/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22/reward.svg)](https://make.fun/bounty/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22)

A square 1024x1024 illustration of a house cat sitting very calmly beside a
freshly toppled mug of coffee, wearing its most convincing innocent face:
half-lidded eyes slid pointedly away from the crime scene, one paw raised in
a "who, me?" gesture, tail curled neatly around its feet. The coffee puddle,
splash droplets, a flung spoon, toppled sugar cubes — and a trail of coffee
paw prints leading straight back to the cat — tell the rest of the story.
The cat, of course, was never anywhere near it.

## How to run

```sh
python3 main.py
```

Writes `entry.png` (1024x1024) to `$MAKEFUN_OUTPUT_DIR` (default `/output`).

## Implementation

Pure Python standard library only (`math`, `os`, `random` with a fixed seed,
`struct`, `zlib`) — no Pillow, no numpy, no third-party packages. `main.py`
contains a small hand-written rasterizer (framebuffer, scanline polygon and
ellipse fills, rounded rectangles, thick strokes, cubic beziers, alpha
blending, 2x supersampling with box downscale) and a minimal PNG encoder.
Output is deterministic and renders in a few seconds.

## License

MIT — see [LICENSE](LICENSE).
