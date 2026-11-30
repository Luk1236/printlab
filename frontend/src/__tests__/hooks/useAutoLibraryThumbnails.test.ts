import { renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { LibraryFileListItem } from '../../api/client';
import { api } from '../../api/client';
import { hasServerThumbnail, useAutoLibraryThumbnails } from '../../hooks/useAutoLibraryThumbnails';

function makeFile(overrides: Partial<LibraryFileListItem>): LibraryFileListItem {
  return {
    id: 1,
    folder_id: null,
    filename: 'sample.stl',
    file_path: 'archive/library/files/sample.stl',
    file_type: 'stl',
    file_size: 1024,
    thumbnail_path: null,
    print_count: 0,
    is_external: false,
    external_readonly: false,
    created_at: '2026-11-30T10:00:00Z',
    updated_at: '2026-11-30T10:00:00Z',
    ...overrides,
  };
}

describe('hasServerThumbnail', () => {
  it('supports stl, 3mf, gcode.3mf, gcode, and pdf while excluding spreadsheets/images', () => {
    expect(hasServerThumbnail('stl')).toBe(true);
    expect(hasServerThumbnail('3mf')).toBe(true);
    expect(hasServerThumbnail('gcode.3mf')).toBe(true);
    expect(hasServerThumbnail('gcode')).toBe(true);
    expect(hasServerThumbnail('pdf')).toBe(true);
    expect(hasServerThumbnail('csv')).toBe(false);
    expect(hasServerThumbnail('png')).toBe(false);
  });
});

describe('useAutoLibraryThumbnails', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('requests generation once for missing supported thumbnails and notifies with succeeded IDs', async () => {
    const spy = vi.spyOn(api, 'batchGenerateStlThumbnails').mockResolvedValue({
      processed: 2,
      succeeded: 2,
      failed: 0,
      results: [
        { file_id: 10, filename: 'PLaque letter.stl', success: true },
        { file_id: 11, filename: 'PLaque letter.gcode.3mf', success: true },
      ],
    });
    const onThumbnailsUpdated = vi.fn();
    const files: LibraryFileListItem[] = [
      makeFile({ id: 10, filename: 'PLaque letter.stl', file_type: 'stl', thumbnail_path: null }),
      makeFile({ id: 11, filename: 'PLaque letter.gcode.3mf', file_type: 'gcode.3mf', thumbnail_path: null }),
      makeFile({ id: 12, filename: 'Cute+Modern+Cat.gcode.3mf', file_type: 'gcode.3mf', thumbnail_path: 'thumbs/cat.png' }),
      makeFile({ id: 13, filename: 'bom.csv', file_type: 'csv', thumbnail_path: null }),
    ];

    const canModify = () => true;
    const { rerender } = renderHook(
      ({ items }) =>
        useAutoLibraryThumbnails({
          files: items,
          canModify,
          onThumbnailsUpdated,
        }),
      { initialProps: { items: files } },
    );

    await waitFor(() => {
      expect(spy).toHaveBeenCalledTimes(1);
    });
    expect(spy).toHaveBeenCalledWith({ file_ids: [10, 11] });
    expect(onThumbnailsUpdated).toHaveBeenCalledWith([10, 11]);

    // Re-rendering with the same still-null list must not trigger an infinite loop.
    rerender({ items: [...files] });
    await Promise.resolve();
    expect(spy).toHaveBeenCalledTimes(1);
  });
});
