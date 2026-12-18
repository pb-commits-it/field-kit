import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { test } from 'node:test';
import { JSDOM } from 'jsdom';
import { SVG_DIR, svgFiles } from '../scripts/build-svg.ts';
import { CLIENT_KEYS, FIELD_MARK, clientLogoSVG, clientMarkSVG, fieldLogoSVG, fieldMarkSVG, wordmarkSVG } from '../src/marks.ts';
import { color } from '../src/tokens.ts';
import { WORDMARKS, type WordmarkKey } from '../src/wordmarks.ts';

const { DOMParser } = new JSDOM('').window;
const SVG_NS = 'http://www.w3.org/2000/svg';

/** Parses SVG markup as strict XML and returns its root, or throws with the parser's message. */
function parseSVG(markup: string): Element {
  const doc = new DOMParser().parseFromString(markup, 'image/svg+xml');
  const error = doc.getElementsByTagName('parsererror')[0];
  if (error) throw new Error(`SVG does not parse: ${error.textContent?.slice(0, 200)}`);
  const root = doc.documentElement;
  if (root.localName !== 'svg' || root.namespaceURI !== SVG_NS) throw new Error(`root is ${root.localName}, not an SVG svg element`);
  return root;
}

/** Vector-only, self-contained artwork: no raster, script, foreign content, event handler or external reference. */
function assertPlainVector(root: Element, name: string): void {
  const all = [root, ...root.querySelectorAll('*')];
  for (const el of all) {
    assert.ok(!['image', 'script', 'foreignObject', 'use', 'style', 'a'].includes(el.localName), `${name}: <${el.localName}>`);
    for (const a of el.attributes) {
      assert.ok(!/^on/i.test(a.name), `${name}: event handler ${a.name}`);
      assert.ok(a.localName !== 'href', `${name}: link ${a.name}`);
      assert.ok(!/url\(|data:/i.test(a.value), `${name}: ${a.name} refers to something outside the drawing`);
    }
  }
  for (const svg of all.filter((el) => el.localName === 'svg')) {
    assert.match(svg.getAttribute('viewBox') ?? '', /^-?[\d.]+ -?[\d.]+ [\d.]+ [\d.]+$/, `${name}: viewBox`);
  }
}

test('every SVG file in svg/ parses as SVG and is plain vector artwork', () => {
  const files = readdirSync(SVG_DIR).filter((f) => f.endsWith('.svg'));
  assert.ok(files.length >= 17);
  for (const f of files) {
    const root = parseSVG(readFileSync(new URL(f, SVG_DIR), 'utf8'));
    assertPlainVector(root, f);
    assert.equal(root.getAttribute('role'), 'img', `${f} has an accessible name`);
    assert.ok(root.getAttribute('aria-label'), `${f} aria-label`);
  }
});

test('svg/ holds exactly what the builders write', () => {
  const expected = svgFiles();
  assert.deepEqual(readdirSync(SVG_DIR).filter((f) => f.endsWith('.svg')).sort(), Object.keys(expected).sort());
  for (const [f, markup] of Object.entries(expected)) {
    assert.equal(readFileSync(new URL(f, SVG_DIR), 'utf8'), markup, `${f}: run \`npm run svg\``);
  }
});

test('every builder output parses, decorative or named, at several sizes', () => {
  const outputs: string[] = [fieldMarkSVG(), fieldMarkSVG({ size: 168, title: 'field' }), fieldLogoSVG({ height: 15 }), fieldLogoSVG({ height: 64 })];
  for (const k of Object.keys(WORDMARKS) as WordmarkKey[]) outputs.push(wordmarkSVG(k), wordmarkSVG(k, { height: 9.5, title: k }));
  for (const k of CLIENT_KEYS) outputs.push(clientMarkSVG(k), clientMarkSVG(k, { size: 13 }), clientLogoSVG(k), clientLogoSVG(k, { tag: true, height: 52 }));
  for (const markup of outputs) assertPlainVector(parseSVG(markup), markup.slice(0, 80));
});

test('a decorative SVG is hidden from assistive technology; a named one is an image with that name', () => {
  const hidden = parseSVG(fieldMarkSVG());
  assert.equal(hidden.getAttribute('aria-hidden'), 'true');
  assert.equal(hidden.getAttribute('role'), null);
  const named = parseSVG(clientLogoSVG('a', { title: 'Cotter & Key <Industrial> "Supply"' }));
  assert.equal(named.getAttribute('role'), 'img');
  assert.equal(named.getAttribute('aria-label'), 'Cotter & Key <Industrial> "Supply"');
  assert.equal(parseSVG(fieldLogoSVG()).getAttribute('aria-label'), 'field');
});

test('colours passed to a builder cannot break out of their attribute', () => {
  const root = parseSVG(fieldMarkSVG({ ink: '"/><script>alert(1)</script><x a="' }));
  assert.equal(root.querySelectorAll('script').length, 0);
  assert.equal(root.querySelector('path')?.getAttribute('stroke'), '"/><script>alert(1)</script><x a="');
});

test('the vernier mark has seven main ticks, seven vernier ticks and one red aligned line at 18', () => {
  const root = parseSVG(fieldMarkSVG({ ink: color.hub.ink }));
  const paths = [...root.querySelectorAll('path')];
  const red = paths.filter((p) => p.getAttribute('stroke') === color.hub.signal);
  assert.equal(red.length, 1);
  assert.equal(red[0]?.getAttribute('d'), `M${FIELD_MARK.aligned} 3V29`);
  const ticks = paths[0]?.getAttribute('d')?.match(/M[\d.]+ [\d.]+V[\d.]+/g) ?? [];
  assert.equal(ticks.length, FIELD_MARK.main.length + FIELD_MARK.vernier.length);
  // The scales line up only at the aligned reading: no other main tick sits on a vernier tick.
  const shared = FIELD_MARK.main.filter((x) => (FIELD_MARK.vernier as readonly number[]).includes(x));
  assert.deepEqual(shared, []);
  assert.ok(!(FIELD_MARK.main as readonly number[]).includes(FIELD_MARK.aligned));
});

test('the field lockup scales from the wordmark cap height', () => {
  const root = parseSVG(fieldLogoSVG({ height: 20 }));
  assert.equal(Number(root.getAttribute('height')), 25, 'the mark is 1.25 times the cap height');
  const word = root.querySelectorAll('svg')[1];
  const capUnits = -WORDMARKS.field.y0;
  const s = 20 / capUnits;
  assert.ok(Math.abs(Number(word?.getAttribute('height')) - (WORDMARKS.field.y1 - WORDMARKS.field.y0) * s) < 0.01);
});

test('the parser check rejects malformed SVG and a non-SVG root', () => {
  assert.throws(() => parseSVG('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"></svg>'), /does not parse/);
  assert.throws(() => parseSVG('<svg><path/></svg>'), /not an SVG svg element/);
  assert.throws(() => assertPlainVector(parseSVG('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><image href="x.png"/></svg>'), 'bad'), /<image>/);
});
