import type { MouseEvent } from 'react';
import type { LibraryFileListItem } from '../api/client';
import { isSlicedLibraryFile } from './libraryFiles';

const IMAGE_TYPES = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'tiff', 'tif']);
const PREVIEWABLE_IMAGE_TYPES = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp']);

export function isSpreadsheetType(fileType: string): boolean {
  return fileType === 'csv' || fileType === 'xlsx' || fileType === 'ods';
}

export function isStepType(fileType: string): boolean {
  return fileType === 'step' || fileType === 'stp';
}

export function isImageType(fileType: string): boolean {
  return IMAGE_TYPES.has(fileType.toLowerCase());
}

export function isPreviewableImageType(fileType: string): boolean {
  return PREVIEWABLE_IMAGE_TYPES.has(fileType.toLowerCase());
}

export function isPreviewableLibraryFile(file: LibraryFileListItem): boolean {
  const type = file.file_type;
  return (
    isSlicedLibraryFile(file) ||
    type === '3mf' ||
    type === 'stl' ||
    isStepType(type) ||
    type === 'pdf' ||
    isSpreadsheetType(type) ||
    PREVIEWABLE_IMAGE_TYPES.has(type.toLowerCase())
  );
}

export function isModelPreview(file: LibraryFileListItem): boolean {
  return isSlicedLibraryFile(file) || file.file_type === '3mf' || file.file_type === 'stl' || isStepType(file.file_type);
}

export const stopRowActivation = {
  onClick: (e: MouseEvent) => e.stopPropagation(),
  onDoubleClick: (e: MouseEvent) => e.stopPropagation(),
};

/** Normalized lowercase stem stripping compound printable suffixes. */
export function modelBaseStem(filename: string): string {
  const lower = (filename || '').trim().toLowerCase();
  for (const suffix of ['.gcode.3mf', '.gcode', '.3mf', '.stl', '.step', '.stp']) {
    if (lower.endsWith(suffix)) {
      return lower.slice(0, -suffix.length);
    }
  }
  const dot = lower.lastIndexOf('.');
  return dot > 0 ? lower.slice(0, dot) : lower;
}

export interface LibraryFileStack {
  key: string;
  primary: LibraryFileListItem;
  variants: LibraryFileListItem[];
}

const SLICED_TYPES = new Set(['gcode.3mf', 'gcode']);

function stackPriority(item: LibraryFileListItem): number {
  const ft = (item.file_type || '').toLowerCase();
  if (ft === 'gcode.3mf') return 3;
  if (ft === 'gcode') return 2;
  if (ft === '3mf') return 1;
  return 0;
}

/**
 * Groups files inside the same folder that share the same normalized model stem
 * (e.g. `Wasted.stl` + `Wasted.gcode.3mf`), promoting a sliced file as primary
 * card while keeping singleton files in their original order.
 */
export function groupLibraryFilesByModel(files: LibraryFileListItem[]): LibraryFileStack[] {
  const buckets = new Map<string, LibraryFileListItem[]>();
  const keyOrder: string[] = [];

  for (const file of files) {
    const stem = modelBaseStem(file.filename);
    const key = `${file.folder_id ?? 'root'}::${stem || `id-${file.id}`}`;
    let bucket = buckets.get(key);
    if (!bucket) {
      bucket = [];
      buckets.set(key, bucket);
      keyOrder.push(key);
    }
    bucket.push(file);
  }

  const result: LibraryFileStack[] = [];
  for (const key of keyOrder) {
    const bucket = buckets.get(key)!;
    const hasMixedModelAndSlice =
      bucket.length >= 2 &&
      (bucket.some((item) => SLICED_TYPES.has((item.file_type || '').toLowerCase())) ||
        new Set(bucket.map((item) => item.file_type)).size > 1);

    if (!hasMixedModelAndSlice) {
      for (const single of bucket) {
        result.push({ key: `single-${single.id}`, primary: single, variants: [] });
      }
      continue;
    }

    const sorted = [...bucket].sort((a, b) => stackPriority(b) - stackPriority(a));
    const [primary, ...variants] = sorted;
    result.push({ key, primary, variants });
  }
  return result;
}
