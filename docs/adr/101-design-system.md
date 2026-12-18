# 101 · The design system package

Status: proposed, on branch `p07/design-system`. The 101 range keeps project 7's kit decisions apart from the kit's own numbering.

## Context

Amendment 1 puts the design system in `field-kit` so the five fictional clients look like one portfolio. G-DESIGN chose direction 1 for project 7: an instrument maker's hub (`field`, ink on paper with one red signal line) over client brands drawn from their own trades. Its build is `d1/dist/index.html`, sha256 `da17ee4d…`, with its source in `d1/app/src/`.

Two consumers need it first, on different stacks: the project 7 console (Preact, in the `durable-approval-gate` repo) and the `field-site` hub (static pages, built ahead of time, with no client script). Later projects add more.

## Decision

1. **One self-contained package, `packages/design`, named `@field-kit/design`.** It has its own `package.json` and lockfile and adds nothing at the repository root, so it merges cleanly with the kit's other packages.
2. **Framework-agnostic.** The package is CSS, SVG and small typed TypeScript functions that return markup strings. It depends on no UI framework. A static page calls the functions at build time and ships no script; a Preact view can insert the same markup or write its own with the same classes. A framework dependency would tie every later project to the first one's stack.
3. **Tokens come from one source.** `tokens/tokens.json` holds the palette, type scale, spacing, layout and focus ring. `scripts/build-tokens.ts` writes both `css/tokens.css` (custom properties, `--fk-…`) and `src/tokens.ts` (typed constants) from it, and a test fails if either file differs from what the script writes. Client colour groups are keyed by letter (`a` to `e`), not by name, because the client names are provisional.
4. **Contrast is part of the tokens.** Every colour pairing the system uses is declared in the JSON with its kind: `text` (4.5:1), `large` (3:1, large text only), `graphic` (3:1, focus rings, rules and marks), or `logo` (no minimum, never text). The contrast test computes each ratio with the WCAG 2.x formula and fails any pairing under its minimum. Component stylesheets may only use token variables, and a test fails on a raw hex value or an undeclared variable.
5. **Type: only the faces the hub chrome, the plate and client A need.** Instrument Sans (hub text), Martian Mono (the plate, IDs and amounts), Big Shoulders Display and Barlow 400/600 (client A). All are SIL Open Font License 1.1, subset to direction 1's glyph set from pinned Fontsource packages by `tools/subset_fonts.py`, and self-hosted as woff2. `fonts/SOURCES.json` records each file's package, axes, copyright notice, size and sha256, and each licence file leads with the font's own copyright notice. Clients B to E keep their direction 1 display faces only as wordmark outlines; the fonts themselves aren't shipped.
6. **A byte budget for the fonts:** at most 24 KiB per file, 36 KiB for the hub's first view (Instrument Sans and Martian Mono) and 72 KiB for all five. Lighthouse's mobile preset simulates slow 4G, about 1.6 Mbit/s with 150 ms round trips, or roughly 200 KB/s. At 36 KiB the hub's fonts take under 0.2 s to transfer, a small part of the 2.5 s LCP target; all five take under 0.4 s on pages that also set client A's type. Each limit is about 10% above the current sizes (32,452 B and 66,248 B; largest file 20,812 B), so a few added glyphs pass, while a new script such as Latin Extended or another face fails the test and needs a new decision.
7. **Marks are vector only.** The vernier mark, the field wordmark and lockup, the favicon and the five client marks and lockups are SVG built by `src/marks.ts`. `svg/` holds the same artwork as standalone files written by `scripts/build-svg.ts`. Tests parse every file and builder output as strict XML and reject raster images, scripts, foreign content, event handlers and external references.
8. **The plate styles F1's element and does not fork it.** F1's `<field-demo-label kind="…">` sets its own text, the labels joined by " · ", and `role="note"`. `css/plate.css` styles that element and a plain-markup fallback with the same class and role: `<p class="fk-plate" role="note">Demo · fictional client</p>`. The screws are pseudo-elements, so the element's text is exactly its labels. A contract test registers F1's element when its module is present and checks that its text starts with the plate text; until the branches merge it is skipped by name.

## What came from direction 1

| Here | From direction 1 (`d1/app/`) | Changed |
|---|---|---|
| Hub, client A and client B to E palettes | `src/styles/base.css`, `src/screens/Brand.tsx` swatches and pairs | Plate, separator and on-ink shades that lived as literals in `chrome.css` and `projects.css` became named tokens. |
| Contrast pairs | `Brand.tsx` pair tables | Each pair now carries a kind; pairs for client names, focus rings and secondary text on each client ground were added. |
| Type faces, glyph set and subset settings | `tools/subset_fonts.py`, `src/styles/fonts.css` | Five of the nine faces. The font files differ from direction 1's only in `head.modified`: the script keeps the source's timestamp so that two runs give the same bytes. The family is named `Big Shoulders Display`, its real name. |
| Type scale, spacing, focus ring | `base.css`, `brand.css`, `projects.css`, `chrome.css` | Gathered into tokens with the phone sizes alongside. |
| Hub bar | `src/ui/Chrome.tsx` `HubBar`, `src/styles/chrome.css` | Classes prefixed `fk-`. Crumb separators are a drawn rule held to 3:1 as a graphic, where direction 1 used a "/" character at 3.72:1. |
| The plate | `Chrome.tsx` `DemoPlate`, `chrome.css` `.plate` | Screws drawn as pseudo-elements; the second label is part of the text, as F1's element writes it. |
| Marks and wordmarks | `src/brand/marks.tsx`, `src/brand/wordmarks.json` (sha256 `1e8c9e85…`) | Same geometry, written as SVG strings, with lockups composed as nested SVG. |

## Consequences

- Consumers import compiled JavaScript from `dist/`. `npm ci` in the package runs `prepare`, which compiles it; a consumer that links the package by path runs `npm ci` here first.
- The tests use vitest 5.1.2, the runner and version the kit's TypeScript package pins. The kit's root `npm run test` runs vitest with its default file pattern, so after the branches merge it runs this package's tests too, alongside its own.
- The package keeps its own lockfile. If the kit later declares npm workspaces at its root, it decides then whether this package joins them and its lockfile folds into the root one.
- The project 7 console moves from direction 1's class names to the `fk-` classes when it ports the hub bar and plate.
- A renamed client needs new wordmark outlines and a new `CLIENT_NAMES` entry; token names don't change.
