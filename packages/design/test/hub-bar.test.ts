import assert from 'node:assert/strict';
import { test } from 'vitest';
import { JSDOM } from 'jsdom';
import { hubBarHTML } from '../src/hub-bar.ts';
import { PLATE_TEXT } from '../src/plate.ts';

const doc = (html: string): Document => new JSDOM(`<!doctype html><body>${html}</body>`).window.document;

const full = hubBarHTML({
  homeHref: '/',
  homeLabel: 'field: all 12 projects',
  crumbs: ['Field deployment portfolio', 'Industrial Supply · Cotter & Key'],
  links: [{ href: '/', label: '12 projects', widePrefix: 'All ', current: true }],
});

test('the hub bar has the home mark, the crumbs, the plate and the links, in that order', () => {
  const bar = doc(full).querySelector('header.fk-hub-bar');
  assert.ok(bar);
  assert.deepEqual(
    [...bar.children].map((el) => el.className),
    ['fk-hub-home', 'fk-hub-crumbs', 'fk-plate', 'fk-hub-links'],
  );
  assert.ok(bar.classList.contains('fk-on-dark'), 'the bar asks for the on-dark focus ring');
});

test('the home link is named, and the mark inside it is hidden from assistive technology', () => {
  const home = doc(full).querySelector('a.fk-hub-home');
  assert.equal(home?.getAttribute('href'), '/');
  assert.equal(home?.getAttribute('aria-label'), 'field: all 12 projects');
  const svg = home?.querySelector('svg');
  assert.equal(svg?.getAttribute('aria-hidden'), 'true');
  assert.equal(svg?.getAttribute('role'), null);
});

test('every hub bar carries exactly one plate reading "Demo · fictional client"', () => {
  const plates = doc(full).querySelectorAll('.fk-plate');
  assert.equal(plates.length, 1);
  assert.equal(plates[0]?.textContent, PLATE_TEXT);
  assert.equal(plates[0]?.getAttribute('role'), 'note');
});

test('crumbs are escaped text separated by drawn, hidden separators', () => {
  const crumbs = doc(full).querySelector('.fk-hub-crumbs');
  assert.equal(crumbs?.querySelectorAll('span:not(.fk-hub-crumbs-sep)').length, 2);
  assert.equal(crumbs?.querySelectorAll('.fk-hub-crumbs-sep[aria-hidden="true"]').length, 1);
  assert.equal(crumbs?.querySelector('.fk-hub-crumbs-sep')?.textContent, '');
  assert.equal(crumbs?.textContent, 'Field deployment portfolioIndustrial Supply · Cotter & Key');
});

test('links mark the current page and keep the wide-screen prefix in its own span', () => {
  const a = doc(full).querySelector('.fk-hub-links a');
  assert.equal(a?.getAttribute('aria-current'), 'page');
  assert.equal(a?.textContent, 'All 12 projects');
  assert.equal(a?.querySelector('.fk-hub-wide')?.textContent, 'All ');
  assert.equal(doc(full).querySelector('nav.fk-hub-links')?.getAttribute('aria-label'), 'Portfolio');
});

test('empty slots leave no empty elements, and a custom plate fills the plate slot', () => {
  const bare = doc(hubBarHTML({ homeHref: '/', homeLabel: 'field' }));
  assert.equal(bare.querySelector('.fk-hub-crumbs'), null);
  assert.equal(bare.querySelector('.fk-hub-links'), null);
  const custom = doc(hubBarHTML({ homeHref: '/', homeLabel: 'field', plate: '<field-demo-label kind="synthetic"></field-demo-label>' }));
  assert.ok(custom.querySelector('header > field-demo-label'));
  assert.equal(custom.querySelector('.fk-plate'), null);
});

test('text and URLs passed in cannot inject markup', () => {
  const d = doc(hubBarHTML({ homeHref: '/"><script>x</script>', homeLabel: '"<b>', crumbs: ['<i>a</i>'], links: [{ href: 'javascript:"', label: '<u>' }] }));
  assert.equal(d.querySelectorAll('script, b, i, u').length, 0);
  assert.equal(d.querySelector('.fk-hub-crumbs span')?.textContent, '<i>a</i>');
});
