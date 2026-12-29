import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { test } from 'vitest';
import { font } from '../src/tokens.ts';

const FONTS = new URL('../fonts/', import.meta.url);
const CSS = readFileSync(new URL('../css/fonts.css', import.meta.url), 'utf8');

interface Entry {
  file: string;
  family: string;
  weights: string;
  role: string;
  copyright: string;
  license: string;
  license_file: string;
  source: { npm: string; version: string; file: string };
  bytes: number;
  sha256: string;
}
const manifest = JSON.parse(readFileSync(new URL('SOURCES.json', FONTS), 'utf8')) as { fonts: Entry[] };

/**
 * Byte budget for the subset faces (docs/adr/101-design-system.md, "Type").
 * Lighthouse's mobile preset simulates slow 4G: 150 ms round trips and about 1.6 Mbit/s, or 200 KB/s. The hub's
 * first view needs Instrument Sans and Martian Mono; at 36 KiB that is under 0.2 s of transfer, a small part of the
 * 2.5 s LCP target. Pages that also set Cotter & Key's type (such as the `durable-approval-gate` console) load all five files: 72 KiB, under
 * 0.4 s. Each limit sits about 10% above today's sizes, so a few more glyphs pass, while a new script (Latin Extended,
 * Cyrillic) or another face fails here and needs a new decision.
 */
const BUDGET = { perFile: 24 * 1024, hubFirstView: 36 * 1024, total: 72 * 1024 } as const;
const HUB_FIRST_VIEW = ['instrument-sans-var.woff2', 'martian-mono-var.woff2'];

function overBudget(sizes: Record<string, number>): string[] {
  const over: string[] = [];
  for (const [file, bytes] of Object.entries(sizes)) if (bytes > BUDGET.perFile) over.push(`${file}: ${bytes} > ${BUDGET.perFile}`);
  const hub = HUB_FIRST_VIEW.reduce((sum, f) => sum + (sizes[f] ?? 0), 0);
  if (hub > BUDGET.hubFirstView) over.push(`hub first view: ${hub} > ${BUDGET.hubFirstView}`);
  const total = Object.values(sizes).reduce((a, b) => a + b, 0);
  if (total > BUDGET.total) over.push(`total: ${total} > ${BUDGET.total}`);
  return over;
}

test('every font file is listed in SOURCES.json, and every listed file exists', () => {
  const onDisk = readdirSync(FONTS).filter((f) => /\.(woff2?|ttf|otf)$/.test(f)).sort();
  assert.deepEqual(onDisk, manifest.fonts.map((f) => f.file).sort());
  assert.deepEqual(onDisk, [
    'barlow-400.woff2',
    'barlow-600.woff2',
    'big-shoulders-display-var.woff2',
    'instrument-sans-var.woff2',
    'martian-mono-var.woff2',
  ]);
});

test('each font is a woff2 file whose size and sha256 match its record', () => {
  for (const f of manifest.fonts) {
    const data = readFileSync(new URL(f.file, FONTS));
    assert.equal(data.subarray(0, 4).toString('latin1'), 'wOF2', `${f.file} signature`);
    assert.equal(data.length, f.bytes, `${f.file} size`);
    assert.equal(createHash('sha256').update(data).digest('hex'), f.sha256, `${f.file} sha256`);
  }
});

test('each font records its source package and copyright, and ships its OFL licence', () => {
  for (const f of manifest.fonts) {
    assert.match(f.source.npm, /^@fontsource(-variable)?\//, `${f.file} source package`);
    assert.match(f.source.version, /^\d+\.\d+\.\d+$/);
    assert.match(f.source.file, /^files\/.+\.woff2$/);
    assert.match(f.copyright, /^Copyright \d{4} The .+ Project Authors \(https:\/\/github\.com\/.+\)$/);
    assert.equal(f.license, 'OFL-1.1');
    const lic = new URL(f.license_file, FONTS);
    assert.ok(existsSync(lic), `${f.license_file} missing`);
    const text = readFileSync(lic, 'utf8');
    assert.ok(text.startsWith(`Copyright notice in the font: ${f.copyright}\n`), `${f.license_file} leads with the font's notice`);
    assert.match(text, /SIL OPEN FONT LICENSE Version 1\.1/);
    // The OFL's definitions mention Reserved Font Names; a reservation itself would sit in the notice above them.
    const notice = text.split('This Font Software is licensed under')[0] ?? '';
    assert.doesNotMatch(notice, /Reserved Font Name/i, `${f.file} declares a Reserved Font Name`);
  }
});

test('fonts.css declares each file once, with the family and weights SOURCES.json lists for it', () => {
  const faces = [...CSS.matchAll(/@font-face\s*{([^}]*)}/g)].map((m) => {
    const body = m[1] ?? '';
    return {
      family: /font-family:\s*'([^']+)'/.exec(body)?.[1],
      file: /url\('\.\.\/fonts\/([^']+)'\)/.exec(body)?.[1],
      weights: /font-weight:\s*([^;]+);/.exec(body)?.[1],
      swap: /font-display:\s*swap;/.test(body),
    };
  });
  assert.equal(faces.length, manifest.fonts.length);
  for (const f of manifest.fonts) {
    const face = faces.find((x) => x.file === f.file);
    assert.ok(face, `${f.file} has no @font-face`);
    assert.equal(face.family, f.family);
    assert.equal(face.weights, f.weights);
    assert.ok(face.swap, `${f.file} uses font-display: swap`);
  }
});

test('every family the type tokens name first is a face the kit ships', () => {
  const families = new Set(manifest.fonts.map((f) => f.family));
  for (const [name, stack] of Object.entries(font)) {
    const first = /^'([^']+)'/.exec(stack)?.[1];
    assert.ok(first && families.has(first), `font token ${name} starts with ${first}, which the kit doesn't ship`);
  }
});

test('the fonts fit the byte budget', () => {
  const sizes = Object.fromEntries(manifest.fonts.map((f) => [f.file, readFileSync(new URL(f.file, FONTS)).length]));
  const total = Object.values(sizes).reduce((a, b) => a + b, 0);
  console.info(`total ${total} B of ${BUDGET.total}; hub first view ${HUB_FIRST_VIEW.reduce((s, f) => s + (sizes[f] ?? 0), 0)} B of ${BUDGET.hubFirstView}`);
  assert.deepEqual(overBudget(sizes), []);
});

test('the budget check fails a face that is too large or a set that grows too big', () => {
  assert.deepEqual(overBudget({ 'a.woff2': BUDGET.perFile }), []);
  assert.equal(overBudget({ 'a.woff2': BUDGET.perFile + 1 }).length, 1);
  assert.match(overBudget({ 'instrument-sans-var.woff2': 20_000, 'martian-mono-var.woff2': 20_000 })[0] ?? '', /hub first view/);
  assert.match(overBudget({ a: 20_000, b: 20_000, c: 20_000, d: 20_000 }).join(), /total/);
});
