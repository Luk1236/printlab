import { describe, expect, it, vi } from 'vitest';
import processSchemaJson from '../../data/slicer/process-schema.json';
import { buildKernelParams } from '../../lib/browserSlice';
import {
  deleteCustomQuickPreset,
  loadCustomQuickPresets,
  saveCustomQuickPreset,
  SLICER_QUICK_PRESETS,
} from '../../lib/slicerQuickPresets';
import { serializeOverrides } from '../../lib/slicerSettings';
import type { ProcessSchema } from '../../types/slicerSettings';

const schema = processSchemaJson as unknown as ProcessSchema;

describe('SLICER_QUICK_PRESETS', () => {
  it('provides 6 unique standard presets with localized labels', () => {
    expect(SLICER_QUICK_PRESETS).toHaveLength(6);
    const ids = new Set(SLICER_QUICK_PRESETS.map((p) => p.id));
    expect(ids.size).toBe(6);

    for (const preset of SLICER_QUICK_PRESETS) {
      expect(preset.labelDe.trim().length).toBeGreaterThan(0);
      expect(preset.labelEn.trim().length).toBeGreaterThan(0);
      expect(preset.descriptionDe.trim().length).toBeGreaterThan(0);
      expect(preset.descriptionEn.trim().length).toBeGreaterThan(0);
    }
  });

  it('uses only valid process-schema.json keys and allowed enum values', () => {
    for (const preset of SLICER_QUICK_PRESETS) {
      for (const [key, value] of Object.entries(preset.values)) {
        const opt = schema[key];
        expect(opt, `missing schema key ${key} in preset ${preset.id}`).toBeDefined();
        if (opt.type === 'coEnum' && opt.enum_values) {
          expect(opt.enum_values, `invalid enum ${String(value)} for ${key}`).toContain(String(value));
        }
      }
    }
  });

  it('matches serializeOverrides(preset.values, processSchema) exactly', () => {
    for (const preset of SLICER_QUICK_PRESETS) {
      expect(serializeOverrides(preset.values, schema)).toEqual(preset.serialized);
    }
  });

  it('forwards serialized overrides cleanly into browser slicer kernel params', async () => {
    const functional = SLICER_QUICK_PRESETS.find((p) => p.id === 'strong_functional');
    expect(functional).toBeDefined();
    const baseline = await buildKernelParams({ orcaSettingsMaps: [{}] });
    const withPreset = await buildKernelParams({
      orcaSettingsMaps: [{}],
      overrides: functional?.serialized,
    });
    expect(Object.keys(withPreset).length).toBeGreaterThan(0);
    expect(withPreset).not.toEqual(baseline);
  });

  it('persists and deletes custom user quick presets in localStorage', () => {
    const store = new Map<string, string>();
    vi.mocked(window.localStorage.getItem).mockImplementation((key: string) => store.get(key) ?? null);
    vi.mocked(window.localStorage.setItem).mockImplementation((key: string, value: string) => {
      store.set(key, String(value));
    });
    vi.mocked(window.localStorage.removeItem).mockImplementation((key: string) => {
      store.delete(key);
    });
    vi.mocked(window.localStorage.clear).mockImplementation(() => {
      store.clear();
    });

    try {
      expect(loadCustomQuickPresets()).toEqual([]);

      const saved = saveCustomQuickPreset(
        'Lithophane PLA',
        { layer_height: '0.12', sparse_infill_density: '100' },
        { layer_height: '0.12', sparse_infill_density: '100%' },
      );
      expect(saved).toHaveLength(1);
      expect(saved[0].labelDe).toBe('Lithophane PLA');
      expect(saved[0].isCustom).toBe(true);
      expect(loadCustomQuickPresets()).toHaveLength(1);

      const remaining = deleteCustomQuickPreset(saved[0].id);
      expect(remaining).toHaveLength(0);
      expect(loadCustomQuickPresets()).toEqual([]);
    } finally {
      vi.mocked(window.localStorage.getItem).mockReset();
      vi.mocked(window.localStorage.setItem).mockReset();
      vi.mocked(window.localStorage.removeItem).mockReset();
      vi.mocked(window.localStorage.clear).mockReset();
    }
  });
});
