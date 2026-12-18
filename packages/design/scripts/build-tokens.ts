// Writes css/tokens.css and src/tokens.ts from tokens/tokens.json, the one source for both.
// Run: npm run tokens. The tokens test fails if either file differs from what this script writes.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export type PairKind = 'text' | 'large' | 'graphic' | 'logo';
export const PAIR_KINDS: readonly PairKind[] = ['text', 'large', 'graphic', 'logo'];

interface ColorEntry {
  value?: string;
  ref?: string;
  role: string;
}

interface Pair {
  fg: string;
  bg: string;
  kind: PairKind;
  use: string;
}

export interface TokenSource {
  about: string;
  color: Record<string, Record<string, ColorEntry>>;
  pairs: Pair[];
  font: Record<string, string>;
  size: Record<string, string>;
  leading: Record<string, string>;
  weight: Record<string, string>;
  tracking: Record<string, string>;
  space: Record<string, string>;
  layout: Record<string, string>;
  focus: Record<string, string>;
}

const ROOT = new URL('../', import.meta.url);
export const SOURCE = new URL('tokens/tokens.json', ROOT);
export const CSS_OUT = new URL('css/tokens.css', ROOT);
export const TS_OUT = new URL('src/tokens.ts', ROOT);

const HEX = /^#[0-9a-f]{6}$/;
const NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
/** Scalar groups, in the order they appear in both outputs. Each becomes --fk-<group>-<name>. */
const SCALARS = ['font', 'size', 'leading', 'weight', 'tracking', 'space', 'layout', 'focus'] as const;

export function loadTokens(): TokenSource {
  return JSON.parse(readFileSync(SOURCE, 'utf8')) as TokenSource;
}

const colorVar = (path: string): string => `--fk-${path.replace('.', '-')}`;

function entry(src: TokenSource, path: string): ColorEntry {
  const [group, name, ...rest] = path.split('.');
  const found = group !== undefined && name !== undefined && rest.length === 0 ? src.color[group]?.[name] : undefined;
  if (!found) throw new Error(`unknown colour token ${path}`);
  return found;
}

/** The hex value of a colour token, following refs. */
export function resolve(src: TokenSource, path: string, seen: string[] = []): string {
  if (seen.includes(path)) throw new Error(`colour ref cycle: ${[...seen, path].join(' -> ')}`);
  const e = entry(src, path);
  if (e.ref !== undefined && e.value !== undefined) throw new Error(`${path} has both value and ref`);
  if (e.ref !== undefined) return resolve(src, e.ref, [...seen, path]);
  if (e.value === undefined || !HEX.test(e.value)) throw new Error(`${path} needs a lowercase #rrggbb value`);
  return e.value;
}

export function validate(src: TokenSource): void {
  for (const [group, names] of Object.entries(src.color)) {
    if (!NAME.test(group)) throw new Error(`bad colour group name ${group}`);
    for (const [name, e] of Object.entries(names)) {
      if (!NAME.test(name)) throw new Error(`bad colour name ${group}.${name}`);
      if (!e.role.trim()) throw new Error(`${group}.${name} needs a role`);
      resolve(src, `${group}.${name}`);
    }
  }
  for (const p of src.pairs) {
    if (!PAIR_KINDS.includes(p.kind)) throw new Error(`pair ${p.fg} on ${p.bg} has unknown kind ${p.kind}`);
    resolve(src, p.fg);
    resolve(src, p.bg);
    if (!p.use.trim()) throw new Error(`pair ${p.fg} on ${p.bg} needs a use`);
  }
  for (const g of SCALARS) {
    for (const [name, value] of Object.entries(src[g])) {
      if (!NAME.test(name)) throw new Error(`bad ${g} name ${name}`);
      if (!value.trim() || /[;{}]/.test(value)) throw new Error(`bad ${g}.${name} value`);
    }
  }
}

/** Every custom property in CSS order: name, the value written to tokens.css (refs stay var() references), section. */
export function cssEntries(src: TokenSource): [string, string, string][] {
  const out: [string, string, string][] = [];
  for (const [group, names] of Object.entries(src.color)) {
    for (const [name, e] of Object.entries(names)) {
      const value = e.ref !== undefined ? `var(${colorVar(e.ref)})` : resolve(src, `${group}.${name}`);
      out.push([colorVar(`${group}.${name}`), value, `colour: ${group}`]);
    }
  }
  for (const g of SCALARS) {
    for (const [name, value] of Object.entries(src[g])) out.push([`--fk-${g}-${name}`, value, g]);
  }
  return out;
}

export function renderCSS(src: TokenSource): string {
  validate(src);
  const lines = [
    '/* field-kit design tokens. Written by scripts/build-tokens.ts from tokens/tokens.json:',
    '   edit the JSON, then run `npm run tokens`. */',
    ':root {',
  ];
  let section = '';
  for (const [name, value, group] of cssEntries(src)) {
    if (group !== section) {
      lines.push(`  /* ${group} */`);
      section = group;
    }
    lines.push(`  ${name}: ${value};`);
  }
  lines.push('}', '');
  return lines.join('\n');
}

const q = (s: string): string => JSON.stringify(s);
const key = (s: string): string => (/^[a-z_][a-z0-9_]*$/i.test(s) ? s : q(s));

function objectLiteral(rec: Record<string, string>, indent: string): string {
  return Object.entries(rec)
    .map(([k, v]) => `${indent}${key(k)}: ${q(v)},`)
    .join('\n');
}

export function renderTS(src: TokenSource): string {
  validate(src);
  const out: string[] = [
    '// field-kit design tokens. Written by scripts/build-tokens.ts from tokens/tokens.json:',
    '// edit the JSON, then run `npm run tokens`.',
    '',
    "export type PairKind = 'text' | 'large' | 'graphic' | 'logo';",
    '',
    'export interface TokenPair {',
    '  readonly fg: string;',
    '  readonly bg: string;',
    '  readonly fgHex: string;',
    '  readonly bgHex: string;',
    '  readonly kind: PairKind;',
    '  readonly use: string;',
    '}',
    '',
    '/** Every colour as a hex value, refs resolved. */',
    'export const color = {',
  ];
  for (const [group, names] of Object.entries(src.color)) {
    out.push(`  ${key(group)}: {`);
    for (const name of Object.keys(names)) out.push(`    ${key(name)}: ${q(resolve(src, `${group}.${name}`))},`);
    out.push('  },');
  }
  out.push('} as const;', '');

  out.push('/** Every colour with its role and custom property, for brand boards and docs. */', 'export const swatches = [');
  for (const [group, names] of Object.entries(src.color)) {
    for (const [name, e] of Object.entries(names)) {
      const path = `${group}.${name}`;
      out.push(`  { token: ${q(path)}, hex: ${q(resolve(src, path))}, cssVar: ${q(colorVar(path))}, role: ${q(e.role)} },`);
    }
  }
  out.push('] as const;', '');

  out.push(
    '/** Every colour pairing the tokens declare. The contrast test checks each against the minimum for its kind. */',
    'export const pairs = [',
  );
  for (const p of src.pairs) {
    out.push(
      `  { fg: ${q(p.fg)}, bg: ${q(p.bg)}, fgHex: ${q(resolve(src, p.fg))}, bgHex: ${q(resolve(src, p.bg))}, kind: ${q(p.kind)}, use: ${q(p.use)} },`,
    );
  }
  out.push('] as const satisfies readonly TokenPair[];', '');

  for (const g of SCALARS) {
    out.push(`export const ${g} = {`, objectLiteral(src[g], '  '), '} as const;', '');
  }

  out.push('/** Every custom property in css/tokens.css with the value written there. */', 'export const cssVars = {');
  for (const [name, value] of cssEntries(src)) out.push(`  ${q(name)}: ${q(value)},`);
  out.push('} as const;', '');

  out.push(
    'export type ColorGroup = keyof typeof color;',
    'export type ColorToken = { [G in ColorGroup]: `${G}.${keyof (typeof color)[G] & string}` }[ColorGroup];',
    '',
  );
  return out.join('\n');
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const src = loadTokens();
  writeFileSync(CSS_OUT, renderCSS(src));
  writeFileSync(TS_OUT, renderTS(src));
  console.log(`wrote ${fileURLToPath(CSS_OUT)} and ${fileURLToPath(TS_OUT)}`);
}
