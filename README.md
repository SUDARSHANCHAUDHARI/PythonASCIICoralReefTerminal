# PythonASCIICoralReefTerminal

**Web version:** https://coralreef.three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-lightgrey)

> A coral reef drawn in coloured ASCII letters right in your terminal. Schools of fish flock over the corals, clownfish hide in their anemones, light ripples across the sand, and now and then a sea turtle swims by.

PythonASCIICoralReefTerminal is the terminal version of the ASCII coral reef. Sunlight slants down through the water and moving caustics play over the sand. Branching, brain, fan and tube corals grow on three rock mounds, kelp and sea grass sway, and bubbles seep up from the rocks. Three schools of fish flock as boids while a few larger fish cruise past. Click the water and the fish nearby scatter in a burst of bubbles; click an anemone and its clownfish dive in. At night the water goes dark and the plankton glows wherever something moves. It is a single Python file with no dependencies, for anyone who wants an aquarium in a terminal window.

## Screenshots

![PythonASCIICoralReefTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonASCIICoralReefTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonASCIICoralReefTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonASCIICoralReefTerminal screenshot 4](screenshots/screenshot-4.jpg)
![PythonASCIICoralReefTerminal screenshot 5](screenshots/screenshot-5.jpg)

## Overview

`coral_reef.py` runs the same seeded simulation as the three.js twin, [ThreeJSASCIICoralReef](https://github.com/SUDARSHANCHAUDHARI/ThreeJSASCIICoralReef), ported line for line, so the corals, every fish in every school, the turtle and the bubbles come out the same in both. It paints the water with the same maths as the page's shader, one character per terminal cell, in 24-bit colour. The reef does not scroll, so everything that never moves is worked out once per terminal size; each frame only adds the moving light and the moving things.

## Features

- **Corals** in four kinds: branching, brain, fan and tube, in orange, purple, gold, blue, red and green, with smaller, hazier corals on the far reef wall.
- **Schools of fish**: anthias, fusiliers and silversides, 116 fish in three schools at different depths, flocking as boids. Each school keeps together and stays clear of the reef, the big fish and the turtle.
- **Bigger fish**: an angelfish, a parrotfish, a tang and a grouper cruise from spot to spot.
- **Anemones with clownfish**: click an anemone and its clownfish hide for 4 seconds while the tentacles close.
- **The sea turtle** swims across every 40 to 60 seconds, from alternating sides. Press `T` to call it now.
- **Click the water** and every fish within reach darts away as a burst of bubbles rises.
- **Light**: day, dusk and night. At night the water goes dark and the plankton glows where fish, the turtle, bubbles and your clicks pass.
- Light rays from the surface, moving caustics on the sand, a wavy surface, swaying kelp and sea grass, and blue haze with distance.
- A status line such as `coral reef · day · 124 fish · 58 bubbles · turtle in 12 s`.
- Follows the terminal size and builds the reef again on resize, down to a 40 × 16 minimum.
- A snapshot mode (`--at`) that prints one plain-text frame and exits, with the size settable through `COLUMNS` and `LINES`.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonASCIICoralReefTerminal.git
cd PythonASCIICoralReefTerminal
python3 coral_reef.py
```

The reef fills the terminal and follows it when you resize the window. Shrink the terminal font (`Cmd -`) for a more detailed reef. Quit with `Q`, `Esc` or `Ctrl-C`; the terminal is restored on the way out.

## Keys

- Mouse click: scatter the fish and send up bubbles, or make the clownfish hide in their anemone
- `L` day / dusk / night
- `T` call the turtle
- `Space` pause and resume
- `R` restart the reef
- `Q` or `Esc` quit

## Options

- `--light {day,dusk,night}`: the starting light (default `day`).
- `--at T` prints one plain-text frame (no colour codes) at `T` seconds and exits. Handy for a quick look or a test:

  ```sh
  python3 coral_reef.py --at 20
  python3 coral_reef.py --light night --at 20
  ```

- The frame size follows the terminal. Set `COLUMNS` and `LINES` to pick a size, for example `COLUMNS=100 LINES=34 python3 coral_reef.py --at 20`. The smallest size is 40 × 16.

## Requirements

- Python 3, standard library only. Nothing to install.
- A terminal with truecolor (24-bit) support, such as iTerm2, Kitty, WezTerm or Windows Terminal.
- The keys and the mouse need a POSIX terminal (macOS or Linux). Elsewhere the reef plays without controls.

## How It Works

- **Simulation.** `make_sim`, `step_sim` and `poke` are a line-for-line port of the three.js page's simulation: the same mulberry32 generator, integer hash and value noise, the same constants, the same order of steps and random draws, and the same drawing code. The view is 60 units tall and every part of the reef stands at a fraction of its width; a terminal cell is treated as twice as tall as it is wide.
- **Same reef in both versions.** Flocking magnifies the smallest rounding difference, so every number that feeds back into the fish is worked out with only adding, multiplying, dividing and square roots, and the swaying uses a sine-shaped curve built from two parabolas. Python and JavaScript then agree step for step.
- **Static cells.** For each terminal size, `Canvas` works out once what the page's shader paints in every cell: sand, far reef or open water, its base colour and where the light rays fall. The far corals, rocks and near corals are stamped into their cells once too.
- **Each frame.** `render()` adds the light rays, the caustics on the sand and the waves at the surface, and tints everything for the light mode; then draws the kelp and far fish, the rocks and corals, the anemones, sea grass, near fish and the turtle, the bubbles and plankton (blended by how much of the cell they cover) and the soft glow. Each cell's letter is picked by its brightest channel from ` .,:-~=+*vxo%#&W@`. At 160 × 47 a frame takes about 11 ms.
- **Timings.** Schools pick a new spot every 6 to 14 seconds and big fish every 8 to 16; the turtle first comes after 12 to 20 seconds, then every 40 to 60; bubbles seep from the rocks every 0.12 to 0.8 seconds; clownfish hide for 4 seconds.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, one character per terminal cell, chosen by brightness from ` .,:-~=+*vxo%#&W@`
- **Input**: `termios` and `tty` for cbreak-mode keys and SGR mouse reports, both optional — without them (Windows) the reef plays without controls
- **Maths**: hash, value noise, flocking, water shading and drawing ported from the three.js twin's simulation and shader
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
