import { describe, expect, it } from 'vitest';
import type { UnifiedPreset, UnifiedPresetsResponse } from '../../api/client';
import { ownBrandsFirst, pickPrinterDefault } from '../../utils/slicePresetPicker';
import { buildCompatibilityIndex } from '../../utils/slicerPrinterMatch';

const preset = (name: string, source: UnifiedPreset['source'] = 'standard') => ({ id: name, name, source }) as UnifiedPreset;
const none = { printer: [], process: [], filament: [] };
const presets = {
  local: none,
  orca_cloud: none,
  cloud: { ...none, printer: [preset('Bambu Lab A1 0.4 nozzle', 'cloud'), preset('Mein X1C', 'cloud')] },
  standard: {
    ...none,
    printer: ['A1 mini 0.4', 'P2S 0.4', 'P2S 0.6', 'X1 Carbon 0.4'].map((n) => preset(`Bambu Lab ${n} nozzle`)),
  },
} as unknown as UnifiedPresetsResponse;
const index = buildCompatibilityIndex({ 'Bambu Lab X1 Carbon': 'X1C', 'Bambu Lab P2S': 'P2S' });
const pick = (embedded: string | null, ...own: [string, string | null][]) =>
  pickPrinterDefault(presets, embedded, own.map(([model, nozzle]) => ({ model, nozzle })), index)?.id;

describe('pickPrinterDefault', () => {
  it('takes the own printer with its mounted nozzle before the first listed preset', () => {
    expect(pick(null, ['P2S', '0.6'])).toBe('Bambu Lab P2S 0.6 nozzle');
    expect(pick(null, ['N7', null])).toBe('Bambu Lab P2S 0.4 nozzle');
    expect(pick(null, ['X1C', '0.4'])).toBe('Bambu Lab X1 Carbon 0.4 nozzle');
  });

  it('follows the file only to a printer the user has', () => {
    expect(pick('Bambu Lab A1 mini 0.4 nozzle', ['P2S', '0.4'])).toBe('Bambu Lab P2S 0.4 nozzle');
    expect(pick('Bambu Lab A1 mini 0.4 nozzle', ['P2S', '0.4'], ['A1 Mini', '0.4'])).toBe('Bambu Lab A1 mini 0.4 nozzle');
    expect(pick('Bambu Lab P2S 0.6 nozzle', ['P2S', null])).toBe('Bambu Lab P2S 0.6 nozzle');
    expect(pick('Bambu Lab P2S 0.6 nozzle', ['P2S', '0.4'])).toBe('Bambu Lab P2S 0.4 nozzle');
  });

  it('falls back to the file, then the list, without a known printer', () => {
    expect(pick('Bambu Lab P2S 0.4 nozzle')).toBe('Bambu Lab P2S 0.4 nozzle');
    expect(pick(null)).toBe('Bambu Lab A1 0.4 nozzle');
    expect(pick(null, ['Voron', null])).toBe('Bambu Lab A1 0.4 nozzle');
  });
});

it('lists the brands from the spool inventory first', () => {
  const names = ['Bambu PLA', 'eSUN PLA', 'SUNLU PETG', 'SUNLU PLA'].map((n) => preset(n));
  expect(ownBrandsFirst(names, ['Sunlu', ' ']).map((p) => p.name)).toEqual(['SUNLU PETG', 'SUNLU PLA', 'Bambu PLA', 'eSUN PLA']);
});
