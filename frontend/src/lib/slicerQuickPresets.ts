import type { SettingValue } from '../types/slicerSettings';

export type QuickPresetId =
  | 'draft_fast'
  | 'standard_balanced'
  | 'fine_detail'
  | 'strong_functional'
  | 'tree_supports'
  | 'high_adhesion_brim'
  | `custom_${string}`;

export interface SlicerQuickPreset {
  id: QuickPresetId;
  labelDe: string;
  labelEn: string;
  badgeDe: string;
  badgeEn: string;
  descriptionDe: string;
  descriptionEn: string;
  /** Editing values matching SlicerSettingsPanel's SettingValue state. */
  values: Record<string, SettingValue>;
  /** Exact OrcaSlicer CLI / WASM process JSON override strings. */
  serialized: Record<string, string | string[]>;
  isCustom?: boolean;
}

const CUSTOM_PRESETS_KEY = 'printlab_custom_slicer_presets_v1';
const MAX_CUSTOM_PRESETS = 12;

export function loadCustomQuickPresets(): SlicerQuickPreset[] {
  try {
    const raw = window.localStorage.getItem(CUSTOM_PRESETS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is SlicerQuickPreset =>
        Boolean(item) &&
        typeof item.id === 'string' &&
        typeof item.labelDe === 'string' &&
        typeof item.values === 'object' &&
        typeof item.serialized === 'object',
    );
  } catch {
    return [];
  }
}

export function saveCustomQuickPreset(
  name: string,
  values: Record<string, SettingValue>,
  serialized: Record<string, string | string[]>,
): SlicerQuickPreset[] {
  const cleanName = name.trim().slice(0, 40);
  if (!cleanName || Object.keys(serialized).length === 0) {
    return loadCustomQuickPresets();
  }
  const existing = loadCustomQuickPresets();
  const count = Object.keys(serialized).length;
  const created: SlicerQuickPreset = {
    id: `custom_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    labelDe: cleanName,
    labelEn: cleanName,
    badgeDe: `${count} Opt.`,
    badgeEn: `${count} opt.`,
    descriptionDe: 'Eigene gespeicherte Slicer-Voreinstellung',
    descriptionEn: 'Saved custom slicer preset',
    values: { ...values },
    serialized: { ...serialized },
    isCustom: true,
  };
  const next = [created, ...existing].slice(0, MAX_CUSTOM_PRESETS);
  try {
    window.localStorage.setItem(CUSTOM_PRESETS_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota / privacy mode failures.
  }
  return next;
}

export function deleteCustomQuickPreset(id: string): SlicerQuickPreset[] {
  const next = loadCustomQuickPresets().filter((item) => item.id !== id);
  try {
    window.localStorage.setItem(CUSTOM_PRESETS_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota / privacy mode failures.
  }
  return next;
}

/**
 * Schema-verified 1-click process presets for PrintLab's Slicer modal.
 * Kept byte-aligned with `process-schema.json` and `serializeOverrides()`
 * (enforced by unit tests) without eagerly bundling the schema JSON.
 */
export const SLICER_QUICK_PRESETS: readonly SlicerQuickPreset[] = [
  {
    id: 'draft_fast',
    labelDe: 'Schnell / Entwurf',
    labelEn: 'Fast Draft',
    badgeDe: '0,28 mm',
    badgeEn: '0.28 mm',
    descriptionDe: 'Schnelle Prototypen, grobe Schichten, 12 % Infill',
    descriptionEn: 'Fast prototypes, coarse layers, 12% infill',
    values: {
      layer_height: '0.28',
      initial_layer_print_height: '0.24',
      wall_loops: '2',
      top_shell_layers: '3',
      bottom_shell_layers: '3',
      sparse_infill_density: '12',
      sparse_infill_pattern: 'grid',
    },
    serialized: {
      layer_height: '0.28',
      initial_layer_print_height: '0.24',
      wall_loops: '2',
      top_shell_layers: '3',
      bottom_shell_layers: '3',
      sparse_infill_density: '12%',
      sparse_infill_pattern: 'grid',
    },
  },
  {
    id: 'standard_balanced',
    labelDe: 'Standard',
    labelEn: 'Standard',
    badgeDe: '0,20 mm',
    badgeEn: '0.20 mm',
    descriptionDe: 'Ausgewogen für den Alltag: sauber & zuverlässig',
    descriptionEn: 'Balanced everyday quality & reliability',
    values: {
      layer_height: '0.20',
      initial_layer_print_height: '0.20',
      wall_loops: '2',
      top_shell_layers: '4',
      bottom_shell_layers: '3',
      sparse_infill_density: '15',
      sparse_infill_pattern: 'gyroid',
    },
    serialized: {
      layer_height: '0.20',
      initial_layer_print_height: '0.20',
      wall_loops: '2',
      top_shell_layers: '4',
      bottom_shell_layers: '3',
      sparse_infill_density: '15%',
      sparse_infill_pattern: 'gyroid',
    },
  },
  {
    id: 'fine_detail',
    labelDe: 'Fein / Detail',
    labelEn: 'Fine Detail',
    badgeDe: '0,12 mm',
    badgeEn: '0.12 mm',
    descriptionDe: 'Glatte Oberflächen, feine Konturen, 120 mm/s Außenwand',
    descriptionEn: 'Smooth surfaces, sharp details, 120 mm/s outer wall',
    values: {
      layer_height: '0.12',
      initial_layer_print_height: '0.16',
      wall_loops: '3',
      top_shell_layers: '6',
      bottom_shell_layers: '5',
      sparse_infill_density: '15',
      sparse_infill_pattern: 'gyroid',
      outer_wall_speed: ['120'],
    },
    serialized: {
      layer_height: '0.12',
      initial_layer_print_height: '0.16',
      wall_loops: '3',
      top_shell_layers: '6',
      bottom_shell_layers: '5',
      sparse_infill_density: '15%',
      sparse_infill_pattern: 'gyroid',
      outer_wall_speed: ['120'],
    },
  },
  {
    id: 'strong_functional',
    labelDe: 'Stabil / Funktion',
    labelEn: 'Strong Functional',
    badgeDe: '40 % Gyroid',
    badgeEn: '40% Gyroid',
    descriptionDe: 'Belastbare Funktionsteile: 4 Wände & 40 % Gyroid',
    descriptionEn: 'Durable mechanical parts: 4 walls & 40% gyroid',
    values: {
      layer_height: '0.20',
      initial_layer_print_height: '0.20',
      wall_loops: '4',
      top_shell_layers: '5',
      bottom_shell_layers: '5',
      sparse_infill_density: '40',
      sparse_infill_pattern: 'gyroid',
    },
    serialized: {
      layer_height: '0.20',
      initial_layer_print_height: '0.20',
      wall_loops: '4',
      top_shell_layers: '5',
      bottom_shell_layers: '5',
      sparse_infill_density: '40%',
      sparse_infill_pattern: 'gyroid',
    },
  },
  {
    id: 'tree_supports',
    labelDe: 'Mit Baum-Stützen',
    labelEn: 'Tree Supports',
    badgeDe: 'Auto-Tree',
    badgeEn: 'Auto Tree',
    descriptionDe: 'Aktiviert leicht lösbare Baum-Stützen für Überhänge',
    descriptionEn: 'Enables easy-to-remove organic tree supports',
    values: {
      enable_support: true,
      support_type: 'tree(auto)',
      layer_height: '0.20',
      wall_loops: '2',
      sparse_infill_density: '15',
      sparse_infill_pattern: 'gyroid',
    },
    serialized: {
      enable_support: '1',
      support_type: 'tree(auto)',
      layer_height: '0.20',
      wall_loops: '2',
      sparse_infill_density: '15%',
      sparse_infill_pattern: 'gyroid',
    },
  },
  {
    id: 'high_adhesion_brim',
    labelDe: 'Starke Haftung',
    labelEn: 'Strong Adhesion',
    badgeDe: '8 mm Brim',
    badgeEn: '8 mm Brim',
    descriptionDe: '8 mm Außen-Brim gegen Warping & schmale Standflächen',
    descriptionEn: '8 mm outer brim to prevent warping and lifting',
    values: {
      brim_type: 'outer_only',
      brim_width: '8',
      initial_layer_print_height: '0.20',
      layer_height: '0.20',
      wall_loops: '3',
      sparse_infill_density: '15',
    },
    serialized: {
      brim_type: 'outer_only',
      brim_width: '8',
      initial_layer_print_height: '0.20',
      layer_height: '0.20',
      wall_loops: '3',
      sparse_infill_density: '15%',
    },
  },
];
