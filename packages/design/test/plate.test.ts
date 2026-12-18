import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'vitest';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { JSDOM } from 'jsdom';
import { PLATE_SELECTOR, PLATE_TEXT, plateHTML } from '../src/plate.ts';

const CSS = readFileSync(new URL('../css/plate.css', import.meta.url), 'utf8');

function render(html: string): Element {
  const el = new JSDOM(`<!doctype html><body>${html}</body>`).window.document.body.firstElementChild;
  assert.ok(el, 'no element rendered');
  return el;
}

test('the plate text is exactly "Demo · fictional client"', () => {
  assert.equal(PLATE_TEXT, 'Demo \u00b7 fictional client');
  const el = render(plateHTML());
  assert.equal(el.textContent, 'Demo · fictional client');
  assert.deepEqual([...(el.textContent ?? '')].map((ch) => ch.codePointAt(0)), [...'Demo \u00b7 fictional client'].map((ch) => ch.codePointAt(0)));
});

test('the plain-markup plate is a note with the plate class, matched by the plate selector', () => {
  const el = render(plateHTML());
  assert.equal(el.localName, 'p');
  assert.equal(el.getAttribute('role'), 'note');
  assert.ok(el.matches(PLATE_SELECTOR));
  assert.equal(el.children.length, 0, 'screws are pseudo-elements, so the plate holds only its text');
  assert.equal(render(plateHTML({ tag: 'span', className: 'x' })).outerHTML, '<span class="fk-plate x" role="note">Demo · fictional client</span>');
});

test('extra labels follow the plate text joined with " · ", escaped', () => {
  assert.equal(render(plateHTML({ extra: ['Synthetic data'] })).textContent, 'Demo · fictional client · Synthetic data');
  const el = render(plateHTML({ extra: ['<b>x</b> & y'] }));
  assert.equal(el.children.length, 0);
  assert.equal(el.textContent, 'Demo · fictional client · <b>x</b> & y');
});

test('plate.css styles both the field-demo-label element and the fallback, screws included', () => {
  const rules = [...CSS.matchAll(/([^{}]+)\{/g)].map((m) => (m[1] ?? '').trim().replace(/\/\*[\s\S]*?\*\//g, '').trim());
  const selectors = rules.flatMap((r) => r.split(',').map((s) => s.trim())).filter(Boolean);
  for (const s of ['field-demo-label', '.fk-plate', 'field-demo-label::before', 'field-demo-label::after', '.fk-plate::before', '.fk-plate::after']) {
    assert.ok(selectors.includes(s), `plate.css has no rule for ${s}`);
  }
  assert.match(CSS, /text-transform:\s*uppercase/);
});

// The element is on another kit branch, not this one. After the merge it sits at packages/typescript/src/demo-label.ts; set
// FIELD_KIT_DEMO_LABEL to its path to check it before then. The test checks the contract this package styles: the tag
// name, the leading label and role="note". It doesn't copy or re-implement the element.
const MERGED = fileURLToPath(new URL('../../typescript/src/demo-label.ts', import.meta.url));
const elementPath = process.env['FIELD_KIT_DEMO_LABEL'] ?? (existsSync(MERGED) ? MERGED : undefined);

if (!elementPath) console.info("skipping the field-demo-label contract: its module isn't on this branch yet; set FIELD_KIT_DEMO_LABEL to check it");

test.skipIf(!elementPath)(
  "the kit's field-demo-label renders text the plate styles: it starts with the plate text and is a note",
  async () => {
    const mod = (await import(pathToFileURL(elementPath ?? '').href)) as {
      registerDemoLabel: (registry: CustomElementRegistry) => void;
    };
    const dom = new JSDOM('<!doctype html><body></body>');
    const g = globalThis as unknown as Record<string, unknown>;
    const saved = g['HTMLElement'];
    g['HTMLElement'] = dom.window.HTMLElement; // the element class extends the global HTMLElement
    try {
      mod.registerDemoLabel(dom.window.customElements);
      for (const kind of ['synthetic', 'visitor', 'model', 'ci', 'ingestion']) {
        const el = dom.window.document.createElement('field-demo-label');
        el.setAttribute('kind', kind);
        dom.window.document.body.append(el);
        console.info(`kind=${kind}: ${el.textContent}`);
        assert.ok(el.textContent?.startsWith(PLATE_TEXT), `kind=${kind}: ${el.textContent}`);
        assert.equal(el.getAttribute('role'), 'note');
        assert.ok(el.matches(PLATE_SELECTOR));
      }
    } finally {
      g['HTMLElement'] = saved;
    }
  },
);
