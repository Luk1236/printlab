import { useEffect, useRef } from 'react';
import { api, type LibraryFileListItem } from '../api/client';

/**
 * File types the backend can generate or extract a preview thumbnail for
 * (matches `SERVER_THUMBNAIL_FILE_TYPES` in `library_thumbnail_service.py`).
 */
export const SERVER_THUMBNAIL_TYPES = new Set(['stl', '3mf', 'gcode.3mf', 'gcode', 'pdf']);

export function hasServerThumbnail(fileType: string): boolean {
  return SERVER_THUMBNAIL_TYPES.has((fileType || '').toLowerCase());
}

const MAX_AUTO_THUMBNAIL_BATCH = 12;

interface UseAutoLibraryThumbnailsOptions {
  files: LibraryFileListItem[] | undefined;
  canModify: (resource: string, action: 'update' | 'delete', ownerId?: number | null) => boolean;
  onThumbnailsUpdated: (fileIds: number[]) => void;
}

/**
 * Automatically backfills missing thumbnails for visible library items in small
 * background batches so existing `.stl`, `.3mf`, `.gcode.3mf`, `.gcode`, and
 * `.pdf` objects show previews without manual regeneration clicks.
 */
export function useAutoLibraryThumbnails({
  files,
  canModify,
  onThumbnailsUpdated,
}: UseAutoLibraryThumbnailsOptions): void {
  const attemptedRef = useRef<Set<number>>(new Set());
  const inFlightRef = useRef(false);
  const callbackRef = useRef(onThumbnailsUpdated);

  useEffect(() => {
    callbackRef.current = onThumbnailsUpdated;
  }, [onThumbnailsUpdated]);

  useEffect(() => {
    if (!files || files.length === 0 || inFlightRef.current) return;

    const pendingIds: number[] = [];
    for (const file of files) {
      if (
        !file.thumbnail_path &&
        hasServerThumbnail(file.file_type) &&
        canModify('library', 'update', file.created_by_id) &&
        !attemptedRef.current.has(file.id)
      ) {
        pendingIds.push(file.id);
        if (pendingIds.length >= MAX_AUTO_THUMBNAIL_BATCH) break;
      }
    }

    if (pendingIds.length === 0) return;

    for (const id of pendingIds) {
      attemptedRef.current.add(id);
    }
    inFlightRef.current = true;
    let cancelled = false;

    api
      .batchGenerateStlThumbnails({ file_ids: pendingIds })
      .then((res) => {
        if (cancelled) return;
        const succeededIds = res.results.filter((r) => r.success).map((r) => r.file_id);
        if (succeededIds.length > 0) {
          callbackRef.current(succeededIds);
        }
      })
      .catch(() => {
        // Best-effort background backfill; manual single/batch generation remains available.
      })
      .finally(() => {
        inFlightRef.current = false;
      });

    return () => {
      cancelled = true;
    };
  }, [files, canModify]);
}
