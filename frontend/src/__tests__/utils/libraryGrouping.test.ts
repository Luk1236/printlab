import { describe, expect, it } from 'vitest';
import type { LibraryFileListItem } from '../../api/client';
import { groupLibraryFilesByModel, modelBaseStem } from '../../utils/libraryGrouping';

function item(id: number, filename: string, fileType: string, folderId: number | null = 1): LibraryFileListItem {
  return {
    id,
    folder_id: folderId,
    is_external: false,
    filename,
    file_type: fileType,
    file_size: 1000,
    thumbnail_path: null,
    print_count: 0,
    duplicate_count: 0,
    created_by_id: 1,
    created_by_username: 'lukas',
    created_at: '2026-11-30T10:00:00Z',
    fs_modified_at: null,
    print_name: null,
    print_time_seconds: null,
    filament_used_grams: null,
    sliced_for_model: null,
  };
}

describe('modelBaseStem & groupLibraryFilesByModel', () => {
  it('normalizes compound slicer extensions', () => {
    expect(modelBaseStem('PLaque letter.stl')).toBe('plaque letter');
    expect(modelBaseStem('PLaque letter.gcode.3mf')).toBe('plaque letter');
    expect(modelBaseStem('Wasted.GCODE.3MF')).toBe('wasted');
  });

  it('stacks matching model and sliced files in the same folder with sliced file primary', () => {
    const files = [
      item(1, 'Cache arrière.stl', 'stl', 1),
      item(2, 'PLaque letter.stl', 'stl', 1),
      item(3, 'PLaque letter.gcode.3mf', 'gcode.3mf', 1),
      item(4, 'PLaque letter.stl', 'stl', 2),
    ];

    const stacks = groupLibraryFilesByModel(files);
    expect(stacks).toHaveLength(3);

    expect(stacks[0].primary.id).toBe(1);
    expect(stacks[0].variants).toHaveLength(0);

    expect(stacks[1].primary.id).toBe(3);
    expect(stacks[1].variants.map((v) => v.id)).toEqual([2]);

    // Different folder must stay separate.
    expect(stacks[2].primary.id).toBe(4);
    expect(stacks[2].variants).toHaveLength(0);
  });
});
