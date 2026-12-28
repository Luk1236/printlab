import { describe, expect, it } from 'vitest';
import { objectEdits } from '../../utils/objectPlacement';

describe('objectEdits', () => {
  it('fasst Drehung und Verschiebung je Objekt zusammen, nach Index sortiert', () => {
    expect(objectEdits({ 10: { x: 0, y: 0, z: 90 }, 2: { x: 5, y: 0, z: 0 } }, { 2: { x: 3, y: -1 } }, false)).toEqual([
      { instance_index: 2, x: 5, y: 0, z: 0, translate_x_mm: 3, translate_y_mm: -1 },
      { instance_index: 10, x: 0, y: 0, z: 90 },
    ]);
  });

  it('lässt Verschiebungen weg, wenn der Slicer die Lage bestimmt', () => {
    expect(objectEdits({}, { 0: { x: 3, y: 0 } }, true)).toEqual([]);
  });
});
