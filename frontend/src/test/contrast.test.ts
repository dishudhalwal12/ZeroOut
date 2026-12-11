import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, it, expect } from 'vitest';
import { CHART_AMBER, CHART_CORAL, CHART_LAVENDER, CHART_SAGE } from '../constants/charts';

function relativeLuminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const linear = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrastRatio(a: string, b: string): number {
  const [l1, l2] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

function configText(): string {
  return readFileSync(join(process.cwd(), 'tailwind.config.js'), 'utf-8');
}

/** Scalar tokens (canvas, card, lavender, ...) declared in tailwind.config.js. */
function tokenHex(name: string): string {
  const match = configText().match(new RegExp(`${name}:\\s*"(#[0-9a-fA-F]{6})"`));
  if (!match) throw new Error(`${name} token not found in tailwind.config.js`);
  return match[1];
}

// Dark obsidian / lavender / sage palette (mobile ZeroOut parity).
// Ink-on-lavender/sage/sand and white-on-deepened-coral are the AA text
// pairings; the exact signature coral #F04438 carries chart fills/dots,
// where the >= 3:1 UI-component threshold applies.
const INK_ON_LIGHT = '#0D0D10';
const WHITE = '#ffffff';
const CANVAS = tokenHex('canvas');
const CARD = tokenHex('card');
const PANEL = tokenHex('panel');
const TEXT = tokenHex('ink');
const MUTED = tokenHex('muted');
const CORAL_DEEP = tokenHex('coraldeep');

describe('palette contrast (>= 4.5:1 for claimed pairings)', () => {
  it('primary text #F8F8FA meets AA on canvas, card, and panel surfaces', () => {
    expect(CANVAS).toBe('#0B0B0D');
    expect(CARD).toBe('#1B1B1F');
    for (const surface of [CANVAS, CARD, PANEL]) {
      expect(contrastRatio(TEXT, surface)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('muted text #B4B4BE meets AA on card and panel surfaces', () => {
    expect(contrastRatio(MUTED, CARD)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(MUTED, PANEL)).toBeGreaterThanOrEqual(4.5);
  });

  it('dark ink on signature lavender (#C7B8EA) meets AA (primary buttons/pills)', () => {
    expect(tokenHex('lavender')).toBe(CHART_LAVENDER);
    expect(contrastRatio(INK_ON_LIGHT, CHART_LAVENDER)).toBeGreaterThanOrEqual(4.5);
  });

  it('dark ink on signature sage (#C8E2B1) meets AA (highlight callouts)', () => {
    expect(tokenHex('sage')).toBe(CHART_SAGE);
    expect(contrastRatio(INK_ON_LIGHT, CHART_SAGE)).toBeGreaterThanOrEqual(4.5);
  });

  it('white on deepened coral meets AA; exact coral #F04438 meets >= 3:1 UI on card', () => {
    // White on exact #F04438 is 3.76:1, so text-bearing Critical badges use
    // the deepened coral; chart fills/dots keep the exact signature hex.
    expect(CHART_CORAL).toBe('#F04438');
    expect(contrastRatio(WHITE, CORAL_DEEP)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(CHART_CORAL, CARD)).toBeGreaterThanOrEqual(3);
  });

  it('lavender and sage accent text meet AA on the card surface', () => {
    expect(contrastRatio(CHART_LAVENDER, CARD)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(CHART_SAGE, CARD)).toBeGreaterThanOrEqual(4.5);
  });

  it('dark ink on warm sand #E6D5A7 meets AA; sand fill meets AA on card', () => {
    expect(CHART_AMBER).toBe('#E6D5A7');
    expect(contrastRatio(INK_ON_LIGHT, CHART_AMBER)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(CHART_AMBER, CARD)).toBeGreaterThanOrEqual(4.5);
  });

  it('input borders and lavender focus rings meet >= 3:1 UI; light-coral text meets AA', () => {
    expect(contrastRatio('#8E8E9A', PANEL)).toBeGreaterThanOrEqual(3);
    expect(contrastRatio(CHART_LAVENDER, CANVAS)).toBeGreaterThanOrEqual(3);
    expect(contrastRatio(CHART_LAVENDER, CARD)).toBeGreaterThanOrEqual(3);
    expect(contrastRatio('#FF8A80', CARD)).toBeGreaterThanOrEqual(4.5);
  });
});
