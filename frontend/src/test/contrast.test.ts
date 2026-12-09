import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, it, expect } from 'vitest';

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

function scaleHex(scale: 'brand' | 'accent', shade: string): string {
  const text = configText();
  const blockStart = text.indexOf(`${scale}: {`);
  if (blockStart === -1) throw new Error(`${scale} scale not found in tailwind.config.js`);
  const block = text.slice(blockStart, blockStart + 500);
  const match = block.match(new RegExp(`${shade}:\\s*"(#[0-9a-fA-F]{6})"`));
  if (!match) throw new Error(`${scale}-${shade} not found in tailwind.config.js`);
  return match[1];
}

const WHITE = '#ffffff';
const SLATE_300 = '#cbd5e1';
const SLATE_500 = '#64748b';
const SLATE_600 = '#475569';
const EMERALD_100 = '#d1fae5';
const EMERALD_300 = '#6ee7b7';

describe('palette contrast (>= 4.5:1 for claimed pairings)', () => {
  it('brand-700 focus colour meets WCAG AA on white', () => {
    expect(contrastRatio(scaleHex('brand', '700'), WHITE)).toBeGreaterThanOrEqual(4.5);
  });

  it('brand-600 is below 4.5:1, documenting why focus rings moved to brand-700', () => {
    const ratio = contrastRatio(scaleHex('brand', '600'), WHITE);
    expect(ratio).toBeLessThan(4.5);
    expect(ratio).toBeGreaterThan(3.5);
  });

  it('white text on brand-700/800/900 backgrounds meets AA', () => {
    for (const shade of ['700', '800', '900']) {
      expect(contrastRatio(WHITE, scaleHex('brand', shade))).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('accent-700 on white and white on accent-700 meet AA', () => {
    const accent700 = scaleHex('accent', '700');
    expect(contrastRatio(accent700, WHITE)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(WHITE, accent700)).toBeGreaterThanOrEqual(4.5);
  });

  it('dark sidebar pairings meet AA (emerald-100 on brand-900, slate-300 on brand-800)', () => {
    expect(contrastRatio(EMERALD_100, scaleHex('brand', '900'))).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(SLATE_300, scaleHex('brand', '800'))).toBeGreaterThanOrEqual(4.5);
  });

  it('dark-surface focus ring emerald-300 meets >= 3:1 on brand-900/800', () => {
    expect(contrastRatio(EMERALD_300, scaleHex('brand', '900'))).toBeGreaterThanOrEqual(3);
    expect(contrastRatio(EMERALD_300, scaleHex('brand', '800'))).toBeGreaterThanOrEqual(3);
  });

  it('Medium risk chart fill amber-700 #b45309 meets AA on white (>= 4.5:1)', () => {
    expect(contrastRatio('#b45309', WHITE)).toBeGreaterThanOrEqual(4.5);
  });

  it('input border slate-500 and muted text slate-600 meet AA on white', () => {
    expect(contrastRatio(SLATE_500, WHITE)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(SLATE_600, WHITE)).toBeGreaterThanOrEqual(4.5);
  });
});
