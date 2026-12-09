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

function paletteHex(spot: '700' | '600'): string {
  const config = readFileSync(join(process.cwd(), 'tailwind.config.js'), 'utf-8');
  const match = config.match(new RegExp(`${spot}:\\s*"(#[0-9a-fA-F]{6})"`));
  if (!match) throw new Error(`brand-${spot} not found in tailwind.config.js`);
  return match[1];
}

describe('brand palette contrast (>= 4.5:1 on white for focus rings)', () => {
  it('brand-700 focus colour meets WCAG AA non-text/large-text contrast', () => {
    const ratio = contrastRatio(paletteHex('700'), '#ffffff');
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it('brand-600 is below 4.5:1, documenting why focus rings moved to brand-700', () => {
    const ratio = contrastRatio(paletteHex('600'), '#ffffff');
    expect(ratio).toBeLessThan(4.5);
    expect(ratio).toBeGreaterThan(3.5);
  });
});
