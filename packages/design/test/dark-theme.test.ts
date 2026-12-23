import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'vitest';
import { contrastRatio, meetsMinimum } from '../src/contrast.ts';
import { color, pairs } from '../src/tokens.ts';

const DIR = new URL('../css/', import.meta.url);
const readCSS = (f: string): string => readFileSync(new URL(f, DIR), 'utf8');

test('tokens declare the cyanotype-night dark palette with WCAG AA pairs', () => {
  const night = (color as Record<string, Record<string, string>>)['night'];
  assert.ok(night, 'tokens.json is missing the night colour group');
  assert.equal(night['ground'], '#0a1834', 'night.ground must be cyanotype night #0a1834');
  assert.equal(night['ink'], '#e9e6dd', 'night.ink must be #e9e6dd');
  assert.equal(night['signal'], '#ee5c40', 'night.signal must be #ee5c40');
  for (const key of ['card', 'panel', 'text-2', 'muted', 'rule', 'signal-text']) {
    assert.match(night[key] ?? '', /^#[0-9a-f]{6}$/, `night.${key} missing or invalid`);
  }

  const nightPairs = pairs.filter((p) => p.fg.startsWith('night.') || p.bg.startsWith('night.'));
  assert.ok(nightPairs.length >= 10, `expected >= 10 night contrast pairs, found ${nightPairs.length}`);
  for (const p of nightPairs) {
    const ratio = contrastRatio(p.fgHex, p.bgHex);
    assert.ok(meetsMinimum(p.kind, ratio), `${p.fg} on ${p.bg} is ${ratio.toFixed(2)}:1`);
  }
});

test('base.css provides prefers-color-scheme: dark and data-theme semantic tokens', () => {
  const base = readCSS('base.css');
  assert.match(base, /color-scheme:\s*light\s+dark\s*;/);
  assert.match(base, /@media\s*\(\s*prefers-color-scheme:\s*dark\s*\)/);
  assert.match(base, /\[data-theme=['"]dark['"]\]/);
  assert.match(base, /\[data-theme=['"]light['"]\]/);

  for (const prop of [
    '--fk-bg',
    '--fk-surface',
    '--fk-surface-2',
    '--fk-fg',
    '--fk-fg-2',
    '--fk-fg-muted',
    '--fk-border',
    '--fk-accent-signal',
    '--fk-accent-signal-text',
    '--fk-focus-ring',
  ]) {
    assert.ok(base.includes(`${prop}:`), `base.css missing semantic dark/light property ${prop}`);
  }
  assert.ok(base.includes('var(--fk-night-ground)'), 'base.css does not wire --fk-night-ground in dark theme');
  assert.ok(base.includes('var(--fk-night-ink)'), 'base.css does not wire --fk-night-ink in dark theme');
});
