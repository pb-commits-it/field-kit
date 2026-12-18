import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MIN_RATIO, contrastRatio, luminance, meetsMinimum, wcagGrade } from '../src/contrast.ts';
import { pairs as declared, type TokenPair } from '../src/tokens.ts';

const pairs: readonly TokenPair[] = declared;

test('contrast maths matches the WCAG reference points', () => {
  assert.equal(contrastRatio('#000000', '#ffffff'), 21);
  assert.equal(contrastRatio('#ffffff', '#ffffff'), 1);
  assert.equal(contrastRatio('#fff', '#000'), 21);
  // #767676 on white is the usual lightest grey that passes AA for body text; #777777 fails.
  assert.ok(contrastRatio('#767676', '#ffffff') >= 4.5);
  assert.ok(contrastRatio('#777777', '#ffffff') < 4.5);
  assert.equal(contrastRatio('#e0401f', '#111315'), contrastRatio('#111315', '#e0401f'));
  assert.throws(() => luminance('red'), /not a #rgb/);
});

test('every pairing the tokens declare meets WCAG AA for its kind', (t) => {
  const rows: string[] = [];
  const failures: string[] = [];
  for (const p of pairs) {
    const r = contrastRatio(p.fgHex, p.bgHex);
    rows.push(`${r.toFixed(2).padStart(6)}:1  ${p.kind.padEnd(7)} ${p.fg} on ${p.bg}  ${p.use}`);
    if (!meetsMinimum(p.kind, r)) failures.push(`${p.fg} on ${p.bg} is ${r.toFixed(2)}:1, under ${MIN_RATIO[p.kind]}:1 for ${p.kind}`);
  }
  t.diagnostic(`${pairs.length} pairs\n${rows.join('\n')}`);
  assert.deepEqual(failures, []);
});

test('every text pairing reaches 4.5:1, the AA minimum for body text', () => {
  const text = pairs.filter((p) => p.kind === 'text');
  assert.ok(text.length >= 40, `expected the full text palette, found ${text.length} text pairs`);
  for (const p of text) assert.ok(contrastRatio(p.fgHex, p.bgHex) >= 4.5, `${p.fg} on ${p.bg}`);
  assert.equal(pairs.filter((p) => p.kind === 'large').length, 0, 'no pairing is limited to large text');
});

test('a logo-only pairing is never also declared for text', () => {
  const textKeys = new Set(pairs.filter((p) => p.kind === 'text' || p.kind === 'large').map((p) => `${p.fgHex}/${p.bgHex}`));
  for (const p of pairs.filter((x) => x.kind === 'logo')) {
    assert.ok(!textKeys.has(`${p.fgHex}/${p.bgHex}`), `${p.fg} on ${p.bg} is logo-only`);
  }
});

test('the minimum check fails a pairing that is too faint', () => {
  // The crumb separator colour passes as a graphic, and would fail as text.
  const r = contrastRatio('#6a7077', '#111315');
  assert.ok(meetsMinimum('graphic', r));
  assert.ok(!meetsMinimum('text', r));
  assert.equal(wcagGrade(r), 'AA large / UI');
  assert.equal(wcagGrade(2.82), 'below AA');
});
