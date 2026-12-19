import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = new URL('../', import.meta.url);
const stylesheet = readFileSync(new URL('src/styles.css', root), 'utf8');
const readerStylesheet = readFileSync(new URL('src/reader.css', root), 'utf8');
const libraryStylesheet = readFileSync(new URL('src/library.css', root), 'utf8');

function tokens(source, selector) {
  let start = source.indexOf(`${selector}{`);
  if (start < 0) start = source.indexOf(`${selector} {`);
  if (start < 0) throw new Error(`Missing selector ${selector}`);
  const rule = source.slice(start, source.indexOf('}', start));
  return Object.fromEntries([...rule.matchAll(/--([a-z-]+):\s*(#[0-9a-f]+)/gi)]
    .map(([, name, value]) => [name, value.toUpperCase()]));
}

const palette = tokens(stylesheet, ':root');
const shelf = tokens(libraryStylesheet, '.library-shell');
const day = tokens(libraryStylesheet, '.library-heading');
const night = tokens(libraryStylesheet, '.library-heading.night-sky');
palette.white = '#FFFFFF';
const themeRules = { paper: '.iqra-reader', sepia: '.reader-theme-sepia', night: '.reader-theme-night' };
const reader = Object.fromEntries(Object.entries(themeRules).map(([name, selector]) => {
  const theme = tokens(readerStylesheet, selector);
  return [name, { background: theme['reader-paper'], body: theme['reader-text'], secondary: theme['reader-secondary'] }];
}));

function luminance(hex) {
  const color = hex.slice(1);
  if (!/^[0-9a-f]{6}$/i.test(color)) throw new Error(`Expected opaque six-digit color: ${hex}`);
  return [0, 2, 4].map(offset => parseInt(color.slice(offset, offset + 2), 16) / 255)
    .map(value => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4)
    .reduce((sum, value, index) => sum + value * [.2126, .7152, .0722][index], 0);
}

const checks = [];
function check(foreground, background, foregroundColor, backgroundColor, minimum, purpose) {
  const values = [luminance(foregroundColor), luminance(backgroundColor)].sort((a, b) => a - b);
  const ratio = (values[1] + .05) / (values[0] + .05);
  checks.push({ foreground, background, ratio: Number(ratio.toFixed(3)), minimum, purpose, passes: ratio >= minimum });
}

const surfaces = ['canvas', 'surface', 'brand-soft', 'brand-tint', 'brand-active', 'accent-soft', 'accent-tint'];
for (const background of surfaces) {
  for (const foreground of ['ink', 'muted', 'primary', 'accent']) {
    check(foreground, background, palette[foreground], palette[background], 4.5, 'Normal text');
  }
  check('control-border', background, palette['control-border'], palette[background], 3, 'Control boundary');
  check('primary', background, palette.primary, palette[background], 3, 'Keyboard focus indicator');
}
check('white', 'primary', palette.white, palette.primary, 4.5, 'Primary button text');
check('white', 'primary-hover', palette.white, '#1D3E54', 4.5, 'Primary button hover text');
check('error', 'accent-tint', '#913D2D', palette['accent-tint'], 4.5, 'Discovery error text');
check('bezel-text', 'reader-shell', '#EDF4F7', '#213D50', 4.5, 'Reader branding');
// Use the lower-contrast end of each sky gradient behind the welcome copy.
for (const foreground of ['ink', 'muted', 'primary']) {
  check(foreground, 'day-sky', palette[foreground], day.sky, 4.5, 'Library welcome text');
}
for (const foreground of ['heading', 'sky-copy', 'emphasis']) {
  check(foreground, 'night-sky', night[foreground], night.sky, 4.5, 'Moonlit library text');
}
check('button-text', 'button-face', night['button-text'], night['button-face'], 4.5, 'Moonlit import button');
for (const surface of ['canvas', 'surface']) {
  check('heart', surface, shelf.heart, palette[surface], 3, 'Favorite icon');
  check('ready', surface, shelf.ready, palette[surface], 4.5, 'Book status');
}
for (const [name, theme] of Object.entries(reader)) {
  check(`${name}-body`, name, theme.body, theme.background, 7, 'Reading text');
  check(`${name}-secondary`, name, theme.secondary, theme.background, 4.5, 'Running head and footer');
  check(`${name}-secondary`, name, theme.secondary, theme.background, 3, 'Reader keyboard focus indicator');
}

const report = {
  standard: 'WCAG 2.2, linearized sRGB relative luminance',
  formula: '(max(L1,L2)+0.05)/(min(L1,L2)+0.05)',
  command: 'node frontend/scripts/audit-palette.mjs',
  palette,
  reader,
  scope: 'Computed from current CSS tokens. Checks opaque text, controls, and focus colors on all defined surfaces. Decorative separators, shadows, artwork, and disabled controls are excluded. Browser checks verify representative composed UI states separately.',
  design: {
    distribution: '60% warm ivory canvas, 30% mist-blue panels, 10% deep-blue and apricot emphasis; an intended visual balance, not a measured pixel ratio.',
    branding: 'The outlined Arabic SVG measures 68×58 or 55×50 in the library, 118×88 or 72×56 in the studio and 37×30 on the reader bezel.',
    browserReview: ['Library and studio at 1440px and 390px', 'Arabic wordmark fits without clipping or a Latin companion label', 'Keyboard focus remains visible on controls and all three reading themes', 'Cover modal, conversion states, and primary button hover retain readable contrast', 'Reader publisher artwork remains compact and between the author credit and publication details'],
  },
  checks,
  all_pass: checks.every(item => item.passes),
};
const output = new URL('palette-audit.json', root);
writeFileSync(output, `${JSON.stringify(report, null, 2)}\n`);
const failures = checks.filter(item => !item.passes);
console.log(`${checks.length - failures.length}/${checks.length} palette checks passed; ${fileURLToPath(output)}`);
if (failures.length) {
  console.error(JSON.stringify(failures, null, 2));
  process.exitCode = 1;
}
