# PythonASCIICoralReefTerminal Repository Instructions

## Scope

PythonASCIICoralReefTerminal is a single Python 3 script, `coral_reef.py`, that draws a coral reef in the terminal with 24-bit ANSI colour. It uses the standard library only and has no build step. Do not add third-party packages, a framework, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only. `termios` and `tty` are optional: without them (non-POSIX) the reef plays without keyboard or mouse controls.
- The simulation (from `TAU` down to `emit_dynamic`) is a line-for-line port of the `SIM-START` ... `SIM-END` block in the three.js page (`ThreeJSASCIICoralReef/index.html`): same constants, same mulberry32 `Rng`, same `hash2`, `vnoise` and `osc`, same step order, the same order of random draws and the same emitters, so the same seed gives the same corals, schools, big fish, turtle, bubbles and plankton in both. Keep the two in step.
- Flocking magnifies tiny differences, so everything that feeds back into the fish (steering, bounds, the turtle's path, drift) uses only `+ - * /` and `math.sqrt`; waves that feed back use `osc`. Do not add `math.sin`, `math.atan2`, `**` with a fractional power or `math.exp` to that state; coral shapes and drawing code may use them.
- The view is `WORLD_H` = 60 units tall with y up from the bottom edge, and as wide as the terminal's shape allows; a terminal cell counts as twice as tall as it is wide. Everything in `layout(W)` stands at a fraction of the width, so a resize builds the reef again.
- Light: `day` (default), `dusk` or `night` (`LIGHT` = tint r, g, b, light rays, night glow). They ease toward the new mode. At night the plankton glows where fish, the turtle, bubbles and clicks pass and fades at `GLOW_FADE` = 0.45 per second.
- Schools (`SCHOOLS`: anthias 30, fusilier 40, silver 46) flock as boids between `MINV` = 2.2 and `MAXV` = 7 and pick a new goal every 6-14 s, never inside the reef. Big fish (`BIG`) pick a new spot every 8-16 s.
- A left click is `poke`: 14 bubbles, the plankton within 8 units lights up, and either the clownfish of an anemone within `HIDE_R` = 6 hide for `HIDE_TIME` = 4 s, or every fish within `SCATTER_R` = 12 darts away (push up to `SCATTER_PUSH` = 16).
- The turtle comes after 12-20 s, then every 40-60 s, crossing at `TURTLE_V` = 3.4 from alternating sides. `T` calls it now unless it is already passing.
- Rendering ports the page's water shader. Everything that never moves is computed once per terminal size in `Canvas`: each cell's kind (sand, far reef, open water), its base colour and its light-ray coordinates, and the far corals (layer 0) and rocks and near corals (layer 2) stamped into cells. Each frame adds the rays, caustics and surface waves, multiplies by the light tint, then draws layers 1 (kelp, far fish), 3 (anemones, clownfish, sea grass, near fish, turtle), 4 (bubbles and plankton, blended by the share of the cell they cover) and 5 (additive glow, not tinted).
- The glyph comes from the brightest channel over the 17-glyph ramp ` .,:-~=+*vxo%#&W@`, the same rule as the ASCII koi pond.
- `--at T` runs the reef from 0 to T seconds in 1/30 s steps and prints one plain-text frame (no escape codes) plus the status line, sized to the terminal (`COLUMNS` and `LINES` win), and exits 0. `--light` sets the start.
- The live view needs at least 40 × 16; below that it shows "Make the terminal at least 40x16." instead of drawing.
- On every exit (`Q`, `Esc`, Ctrl+C or an error) the terminal is restored: input mode, mouse reporting off, cursor shown, alternate screen left.
- Change the look only when the project owner asks, one part at a time.

## Verification

Byte-compile the script and print snapshots before committing:

```sh
python3 -m py_compile coral_reef.py
COLUMNS=100 LINES=34 python3 coral_reef.py --at 20                    # exit 0: 33 rows of 100 characters, then "coral reef · day · 124 fish · N bubbles · turtle ..."
COLUMNS=100 LINES=34 python3 coral_reef.py --light night --at 20      # exit 0: the night reef, "coral reef · night · ..."
COLUMNS=30 LINES=10 python3 coral_reef.py --at 1                      # exit 0: "Make the terminal at least 40x16."
```

`py_compile` writes `__pycache__/`, which Git ignores. If the simulation changes, make the same change in the three.js page and compare the two: build `make_sim(aspect, seed, light)` here and `makeSim(aspect, seed, light)` there for a few aspects, seeds and light modes, step both at 1/30 s with clicks in a school, a click on an anemone, a called turtle and a light change on the way, and compare the schools, big fish, anemones, turtle, bubbles, plankton, tint, the emitted points (static and moving) and the status text: the numbers must agree to about 1e-12 and the strings exactly.

A frame must render well under 100 ms at 160 × 48. The live view, colours, keys and mouse only show in a real terminal, so ask the owner to run `python3 coral_reef.py` and confirm. Do not use screenshots or recordings unless the project owner explicitly authorizes that exact action in the current request.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-05. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.
