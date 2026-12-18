// Writes svg/*.svg, the standalone files of the marks and lockups, from the builders in src/marks.ts.
// Run: npm run svg. The SVG test fails if a file differs from what this script writes.
import { mkdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { CLIENT_NAMES } from '../src/clients.ts';
import { CLIENT_KEYS, clientLogoSVG, clientMarkSVG, fieldFaviconSVG, fieldLogoSVG, fieldMarkSVG, wordmarkSVG } from '../src/marks.ts';
import { color } from '../src/tokens.ts';

export const SVG_DIR = new URL('../svg/', import.meta.url);

export function svgFiles(): Record<string, string> {
  const files: Record<string, string> = {
    'field-mark.svg': fieldMarkSVG({ size: 32, ink: color.hub.ink, title: 'field' }),
    'field-mark-on-ink.svg': fieldMarkSVG({ size: 32, ink: color.hub['on-ink'], title: 'field' }),
    'field-mark-one-colour.svg': fieldMarkSVG({ size: 32, ink: color.hub.ink, signal: color.hub.ink, title: 'field' }),
    'field-wordmark.svg': wordmarkSVG('field', { height: 22, fill: color.hub.ink, title: 'field' }),
    'field-logo.svg': fieldLogoSVG({ height: 22, ink: color.hub.ink }),
    'field-logo-on-ink.svg': fieldLogoSVG({ height: 22, ink: color.hub['on-ink'] }),
    'field-favicon.svg': fieldFaviconSVG(),
  };
  for (const k of CLIENT_KEYS) {
    const { name, fullName } = CLIENT_NAMES[k];
    files[`${k}-mark.svg`] = clientMarkSVG(k, { size: 40, title: `${name} mark` });
    files[`${k}-logo.svg`] = clientLogoSVG(k, { height: 26, tag: true, title: fullName });
  }
  return Object.fromEntries(Object.entries(files).map(([f, svg]) => [f, `${svg}\n`]));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  mkdirSync(SVG_DIR, { recursive: true });
  for (const [file, svg] of Object.entries(svgFiles())) writeFileSync(new URL(file, SVG_DIR), svg);
  console.log(`wrote ${Object.keys(svgFiles()).length} files to ${fileURLToPath(SVG_DIR)}`);
}
