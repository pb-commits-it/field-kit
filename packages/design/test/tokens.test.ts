import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'vitest';
import { CSS_OUT, TS_OUT, loadTokens, renderCSS, renderTS, resolve, validate, type TokenSource } from '../scripts/build-tokens.ts';
import { color, cssVars, pairs } from '../src/tokens.ts';

const src = loadTokens();

test('css/tokens.css is exactly what the generator writes from tokens.json', () => {
  assert.equal(readFileSync(CSS_OUT, 'utf8'), renderCSS(src), 'run `npm run tokens` after editing tokens/tokens.json');
});

test('src/tokens.ts is exactly what the generator writes from tokens.json', () => {
  assert.equal(readFileSync(TS_OUT, 'utf8'), renderTS(src), 'run `npm run tokens` after editing tokens/tokens.json');
});

test('the CSS custom properties and the TS export carry the same values', () => {
  const css = readFileSync(CSS_OUT, 'utf8');
  const declared = new Map([...css.matchAll(/^\s*(--fk-[a-z0-9-]+):\s*([^;]+);$/gm)].map((m) => [m[1], m[2]]));
  assert.deepEqual(Object.fromEntries(declared), { ...cssVars });
  // Refs are var() references in CSS; resolved, they must equal the TS hex value.
  const hexOf = (name: string): string => {
    const v = declared.get(name);
    assert.ok(v, `${name} missing from tokens.css`);
    const ref = /^var\((--fk-[a-z0-9-]+)\)$/.exec(v);
    return ref?.[1] ? hexOf(ref[1]) : v;
  };
  for (const [group, names] of Object.entries(color)) {
    for (const [name, hex] of Object.entries(names)) assert.equal(hexOf(`--fk-${group}-${name}`), hex, `${group}.${name}`);
  }
});

test('the TS pairs carry the resolved hex of each colour they name', () => {
  for (const p of pairs) {
    assert.equal(p.fgHex, resolve(src, p.fg));
    assert.equal(p.bgHex, resolve(src, p.bg));
  }
});

test('every client group has an ink and a ground the hub can use', () => {
  // Palette a (Cotter & Key) names its ground paper; palettes b-e name it ground.
  assert.ok(color.a.ink && color.a.paper && color.a.green);
  for (const g of ['b', 'c', 'd', 'e'] as const) {
    assert.match(color[g].ink, /^#[0-9a-f]{6}$/);
    assert.match(color[g].ground, /^#[0-9a-f]{6}$/);
  }
});

test('validation refuses an unknown ref, a bad hex and an unknown pair kind', () => {
  const clone = (): TokenSource => structuredClone(src);
  const badRef = clone();
  badRef.color['hub']!['ink'] = { ref: 'hub.nothing', role: 'x' };
  assert.throws(() => validate(badRef), /unknown colour token hub\.nothing/);
  const badHex = clone();
  badHex.color['hub']!['ink'] = { value: '#11131', role: 'x' };
  assert.throws(() => validate(badHex), /lowercase #rrggbb/);
  const badKind = clone();
  (badKind.pairs[0] as { kind: string }).kind = 'body';
  assert.throws(() => validate(badKind), /unknown kind body/);
  const cycle = clone();
  cycle.color['hub']!['ink'] = { ref: 'plate.ring', role: 'x' };
  assert.throws(() => validate(cycle), /cycle/);
});
