import { request } from '../../api/core';

export type CalibrationTest = 'temperature' | 'first_layer' | 'block' | 'ironing';

export interface CalibrationEntry {
  id: string;
  test: CalibrationTest;
  material: string;
  filament: string;
  nozzle: string;
  printer_model: string;
  bed_type: string;
  values: Record<string, number>;
  active: boolean;
  saved_at: string;
  history: { values: Record<string, number>; saved_at: string }[];
}

export interface CalibrationHint {
  kind: 'edge' | 'repeat' | 'next';
  test: CalibrationTest;
  material: string;
  filament: string;
  nozzle: string;
  printer_model: string;
  value?: number;
}

export interface CalibrationState {
  enabled: boolean;
  entries: CalibrationEntry[];
  hints: CalibrationHint[];
}

export interface PendingCalibration {
  archive_id: number;
  test: CalibrationTest;
  name: string;
  material: string;
  nozzle: number;
  printer_model: string;
  bed_type: string;
}

export interface CalibrationSave {
  test: CalibrationTest;
  values: Record<string, number>;
  material: string;
  filament: string;
  nozzle: number;
  printer_model: string;
  bed_type: string;
  archive_id: number | null;
  replace_id: string;
}

export interface CalibrationField {
  key: string;
  min: number;
  max: number;
  step: number;
  unit: string;
}

/** Reihenfolge = empfohlene Reihenfolge der Testdrucke. Grenzen wie in `services/slice_calibration.py`. */
export const CALIBRATION_TESTS: { id: CalibrationTest; fields: CalibrationField[] }[] = [
  { id: 'temperature', fields: [{ key: 'nozzle_temperature', min: 170, max: 320, step: 1, unit: '°C' }] },
  { id: 'first_layer', fields: [{ key: 'initial_layer_flow_ratio', min: 0.5, max: 1.5, step: 0.01, unit: '' }] },
  {
    id: 'block',
    fields: [
      { key: 'filament_retraction_length', min: 0, max: 6, step: 0.05, unit: 'mm' },
      { key: 'support_threshold_angle', min: 1, max: 89, step: 1, unit: '°' },
      { key: 'xy_hole_compensation', min: -0.5, max: 0.5, step: 0.01, unit: 'mm' },
    ],
  },
  {
    id: 'ironing',
    fields: [
      { key: 'ironing_flow', min: 1, max: 100, step: 1, unit: '%' },
      { key: 'ironing_speed', min: 1, max: 300, step: 1, unit: 'mm/s' },
    ],
  },
];

export const CALIBRATION_FIELDS = Object.fromEntries(
  CALIBRATION_TESTS.flatMap((test) => test.fields).map((field) => [field.key, field]),
) as Record<string, CalibrationField>;

/** Für diese Materialien gibt es einen Temperaturturm (`TOWER_RANGES` in `services/slice_calibration.py`). */
export const TOWER_MATERIALS = ['PLA', 'PETG', 'ABS', 'ASA'];

export const CALIBRATION_KEY = ['slice-calibration'];
export const PENDING_CALIBRATION_KEY = ['slice-calibration-pending'];

const BASE = '/slice-calibration';

export const sliceCalibrationApi = {
  get: () => request<CalibrationState>(BASE),
  save: (body: CalibrationSave) => request<CalibrationState>(BASE, { method: 'POST', body: JSON.stringify(body) }),
  /** Legt den mitgelieferten Testdruck in den Dateien ab. */
  provideModel: (test: CalibrationTest, material: string) =>
    request<{ id: number; filename: string }>(`${BASE}/models/${test}`, {
      method: 'POST',
      body: JSON.stringify({ material }),
    }),
  setEnabled: (enabled: boolean) =>
    request<CalibrationState>(`${BASE}/enabled`, { method: 'PUT', body: JSON.stringify({ enabled }) }),
  setActive: (id: string, active: boolean) =>
    request<CalibrationState>(`${BASE}/entries/${id}`, { method: 'PUT', body: JSON.stringify({ active }) }),
  remove: (id: string) => request<CalibrationState>(`${BASE}/entries/${id}`, { method: 'DELETE' }),
  pending: () => request<PendingCalibration[]>(`${BASE}/pending`),
  dismiss: (archiveId: number) => request<void>(`${BASE}/pending/${archiveId}/dismiss`, { method: 'POST' }),
};

/** „1,05“ und „1.05“ sind beide erlaubt; leer oder kein gültiger Wert ergibt `null`. */
export function parseCalibrationValue(text: string, field: CalibrationField): number | null {
  const trimmed = text.trim().replace(',', '.');
  if (!trimmed) return null;
  const value = Number(trimmed);
  return Number.isFinite(value) && value >= field.min && value <= field.max ? value : null;
}
