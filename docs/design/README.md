# Doc Intelligence — design handoff

Put this folder in your repo (e.g. `docs/design/`) and point Claude Code at it.

```
doc-intelligence-design/
├── README.md            ← this file
├── DESIGN_SPEC.md       ← tokens, pipeline rules, screen-by-screen spec, known gaps  (read first)
├── previews/
│   ├── light/           ← 6 screenshots, one per screen
│   └── dark/            ← same 6 screens in dark mode
└── screens/             ← design source, one file per screen (X.dc.html = light, X-dark.dc.html = dark)
```

## Suggested prompt for Claude Code

> Implement the frontend described in `docs/design/DESIGN_SPEC.md`.
> Use `docs/design/screens/*.dc.html` for exact colors, sizes, spacing and copy, and compare your result against `docs/design/previews/`.
> Build light/dark as one theme system (CSS variables), not two copies of each page.
> Follow the “Known gaps” section in the spec.
> Start with the design tokens and shared components, then build screens in order 1 → 6.

## How to read the `.dc.html` files

They are HTML design components from the design canvas, not production code. Everything is inline-styled, so exact values are easy to read. The template syntax is:

| Syntax | Meaning |
|---|---|
| `<x-dc> … </x-dc>` | The screen’s markup |
| `<helmet>` | Head content (fonts, a few global CSS rules) |
| `{{ name }}` | Value bound from `renderVals()` in the `<script type="text/x-dc">` block at the bottom |
| `<sc-for list="{{items}}" as="item">` | Repeats its children for each item (sample data lives in `renderVals()`) |
| `<sc-if value="{{cond}}">` | Conditional block (used for the Summary tabs) |
| `onClick="{{handler}}"` | Event handler returned by `renderVals()` |
| `href="Other.dc.html"` | Prototype navigation between screens |

The dark files were generated from the light ones by swapping color tokens (mapping in `DESIGN_SPEC.md` §2). Implement the theme once and don’t copy the dark files.

Previews are rendered at about 64% scale (1440px design width). For pixel values, use the sources.
