import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { test } from 'node:test';

const DIR = new URL('../css/', import.meta.url);
const read = (f: string): string => readFileSync(new URL(f, DIR), 'utf8');
const strip = (css: string): string => css.replace(/\/\*[\s\S]*?\*\//g, '');
const components = readdirSync(DIR).filter((f) => f.endsWith('.css') && f !== 'tokens.css' && f !== 'index.css');
const declared = new Set([...read('tokens.css').matchAll(/(--fk-[a-z0-9-]+):/g)].map((m) => m[1]));

test('component CSS takes every colour from the tokens: no raw hex values', () => {
  assert.deepEqual(components.sort(), ['base.css', 'fonts.css', 'hub-bar.css', 'plate.css']);
  for (const f of components) assert.deepEqual(strip(read(f)).match(/#[0-9a-f]{3,8}\b/gi) ?? [], [], `${f} has raw hex colours`);
});

test('every custom property the component CSS uses is declared, in the tokens or in the same file', () => {
  for (const f of components) {
    const css = strip(read(f));
    const local = new Set([...css.matchAll(/(--[a-z0-9-]+)\s*:/g)].map((m) => m[1]));
    const used = [...css.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1] ?? '');
    for (const v of used) assert.ok(declared.has(v) || local.has(v), `${f} uses ${v}, which nothing declares`);
  }
});

test('index.css imports every CSS file, tokens first', () => {
  const imports = [...read('index.css').matchAll(/@import '\.\/([^']+)'/g)].map((m) => m[1]);
  assert.equal(imports[0], 'tokens.css');
  assert.deepEqual([...imports].sort(), [...components, 'tokens.css'].sort());
});
