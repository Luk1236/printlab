import type { TFunction } from 'i18next';

// Map slicer bed-type strings to icon assets shipped under /bed-icons/.
// Source values come straight from the 3MF (curr_bed_type in slice_info.config
// or project_settings.config). BambuStudio and OrcaSlicer disagree on a few
// labels for the same physical plate, so this map normalises both spellings
// to a single icon.

const ICON_BASE = '/img/bed';

interface BedTypeInfo {
  icon: string;
  label: string;
}

const BED_TYPE_MAP: Record<string, BedTypeInfo> = {
  'cool plate': { icon: `${ICON_BASE}/bed_cool.png`, label: 'Cool Plate' },
  'pc plate': { icon: `${ICON_BASE}/bed_cool.png`, label: 'Cool Plate' },
  'cool plate (supertack)': { icon: `${ICON_BASE}/bed_cool_supertack.png`, label: 'Cool Plate SuperTack' },
  'supertack plate': { icon: `${ICON_BASE}/bed_cool_supertack.png`, label: 'Cool Plate SuperTack' },
  'bambu cool plate supertack': { icon: `${ICON_BASE}/bed_cool_supertack.png`, label: 'Cool Plate SuperTack' },
  'engineering plate': { icon: `${ICON_BASE}/bed_engineering.png`, label: 'Engineering Plate' },
  'high temp plate': { icon: `${ICON_BASE}/bed_high_templ.png`, label: 'High Temp Plate' },
  'textured pei plate': { icon: `${ICON_BASE}/bed_pei.png`, label: 'Textured PEI Plate' },
  'pei plate': { icon: `${ICON_BASE}/bed_pei.png`, label: 'PEI Plate' },
  'smooth pei plate': { icon: `${ICON_BASE}/bed_pei_cool.png`, label: 'Smooth PEI Plate' },
};

export function getBedTypeInfo(bedType: string | null | undefined): BedTypeInfo | null {
  if (!bedType) return null;
  return BED_TYPE_MAP[bedType.trim().toLowerCase()] ?? null;
}

// Build-plate options offered in the SliceModal (#1337). Values are the
// canonical strings the slicer's StaticPrintConfig validator accepts as
// `curr_bed_type` — BambuStudio is the default sidecar, so this matches its
// enum; OrcaSlicer accepts the same set with a Supertack alias that users
// can target via the same dropdown if they re-import their presets.
export const BED_TYPE_OPTIONS: { value: string; labelKey: string; fallback: string }[] = [
  { value: 'Cool Plate', labelKey: 'slice.bedType.coolPlate', fallback: 'Cool Plate' },
  {
    value: 'Cool Plate (SuperTack)',
    labelKey: 'slice.bedType.coolPlateSuperTack',
    fallback: 'Cool Plate SuperTack',
  },
  { value: 'Engineering Plate', labelKey: 'slice.bedType.engineering', fallback: 'Engineering Plate' },
  { value: 'High Temp Plate', labelKey: 'slice.bedType.highTemp', fallback: 'High Temp Plate' },
  { value: 'Textured PEI Plate', labelKey: 'slice.bedType.texturedPEI', fallback: 'Textured PEI Plate' },
  { value: 'Smooth PEI Plate', labelKey: 'slice.bedType.smoothPEI', fallback: 'Smooth PEI Plate' },
];

const CANONICAL: Record<string, string> = {
  'pc plate': 'Cool Plate',
  'supertack plate': 'Cool Plate (SuperTack)',
  'bambu cool plate supertack': 'Cool Plate (SuperTack)',
  'pei plate': 'Textured PEI Plate',
};

/** Einheitliche Schreibweise einer Platte; `null`, wenn sie unbekannt ist (gleich wie services/plate_type.py). */
export function normalizeBedType(bedType: string | null | undefined): string | null {
  const key = (bedType ?? '').trim().toLowerCase();
  if (!key) return null;
  return BED_TYPE_OPTIONS.find((option) => option.value.toLowerCase() === key)?.value ?? CANONICAL[key] ?? null;
}

// So heißen diese Platten beim Slicer (gleich wie services/slicer_cli.py). Unbekannte Namen behandelt er als "Cool Plate".
const SLICER_NAMES: Record<string, string> = {
  'Smooth PEI Plate': 'High Temp Plate',
  'Cool Plate (SuperTack)': 'Supertack Plate',
};

export function slicerBedType(bedType: string): string {
  const known = normalizeBedType(bedType) ?? bedType;
  return SLICER_NAMES[known] ?? known;
}

/** Nur wahr, wenn beide Platten bekannt und verschieden sind. */
export function platesDiffer(a: string | null | undefined, b: string | null | undefined): boolean {
  const left = normalizeBedType(a);
  const right = normalizeBedType(b);
  return left !== null && right !== null && slicerBedType(left) !== slicerBedType(right);
}

export function bedTypeLabel(bedType: string | null | undefined, t: TFunction): string {
  const option = BED_TYPE_OPTIONS.find((entry) => entry.value === normalizeBedType(bedType));
  return option ? t(option.labelKey, option.fallback) : (bedType ?? '');
}
