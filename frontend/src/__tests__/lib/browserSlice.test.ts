/**
 * Unit-Tests für die In-Browser-Slicing-Hilfen (three-slicer-Kern, T9/T10-Vertiefung).
 *
 * Getestet werden die reinen Teile — STL-Kodierung, Normalisierung und die
 * Parameter-Ableitung —, nicht ein echter Kernel-Lauf (der braucht die 6-MB-WASM
 * und läuft im Worker; er ist durch die CI-Bau-Integrität und die
 * Upstream-Invarianten-Tests gedekt).
 */

import { describe, it, expect } from 'vitest';
import { positionsToBinaryStl, centeredOnOrigin, buildKernelParams, transformAndCenterOnOrigin } from '../../lib/browserSlice';

describe('positionsToBinaryStl', () => {
  const cube = new Float32Array([
    // ein Dreieck: Unterebene
    0, 0, 0, 1, 0, 0, 0, 1, 0,
    // zweites Dreieck, gleiche Ebene
    1, 1, 0, 0, 1, 0, 1, 0, 0,
  ]);

  it('writes an 84-byte header and one facet per triangle', () => {
    const stl = positionsToBinaryStl(cube);
    expect(stl.byteLength).toBe(84 + 2 * 50);
    const view = new DataView(stl);
    expect(view.getUint32(80, true)).toBe(2);
  });

  it('encodes a unit normal and the three vertices per facet', () => {
    const stl = positionsToBinaryStl(cube);
    const view = new DataView(stl);
    const nx = view.getFloat32(84, true);
    const ny = view.getFloat32(88, true);
    const nz = view.getFloat32(92, true);
    // Normalenlänge 1 (Kreuzprodukt normalisiert).
    expect(Math.hypot(nx, ny, nz)).toBeCloseTo(1, 5);
    // Erste Eckpunkt-Spur landet am erwarteten Offset (84 + 12).
    expect(view.getFloat32(96, true)).toBe(0);
    // Attribut-Byte-Paar auf 0.
    expect(view.getUint16(84 + 48, true)).toBe(0);
  });

  it('refuses a non-triangle float count', () => {
    expect(() => positionsToBinaryStl(new Float32Array(8))).toThrow(/multiple of 9/);
  });
});

describe('centeredOnOrigin', () => {
  it('centers x/y on the bounding box and re-bases z to 0', () => {
    const soup = new Float32Array([
      10, 20, 5, 14, 20, 5, 10, 30, 5,
    ]);
    const out = centeredOnOrigin([objectLike(soup)]);
    // X-Center 12, Y-Center 25 → erster Vertex (10,20,5) → (-2,-5,0).
    expect(out[0]).toBeCloseTo(-2, 5);
    expect(out[1]).toBeCloseTo(-5, 5);
    expect(out[2]).toBeCloseTo(0, 5);
  });

  it('handles several objects as one soup', () => {
    const a = new Float32Array([0, 0, 2, 2, 0, 2, 0, 2, 2]);
    const b = new Float32Array([4, 4, 6, 6, 4, 6, 4, 6, 6]);
    const out = centeredOnOrigin([objectLike(a), objectLike(b)]);
    // Bounding-Box X: 0..6 -> Center 3; Z: 2..6 -> min 2.
    expect(out[0]).toBeCloseTo(-3, 5);
    expect(out[out.length - 1]).toBeCloseTo(4, 5);
  });
});

function objectLike(pos: Float32Array): LoadedObjectLike {
  return { name: 'm', modelPos: pos };
}

describe('buildKernelParams', () => {
  it('derives kernel params from one Orca map', async () => {
    const params = await buildKernelParams({
      orcaSettingsMaps: [{ layer_height: 0.25, sparse_infill_density: 15, wall_loops: 3 }],
    });
    expect(params.layer_height).toBe(0.25);
    expect(params.wall_loops).toBe(3);
  });

  it('merges printer, process and filament maps without one clobbering the other', async () => {
    const params = await buildKernelParams({
      orcaSettingsMaps: [
        { nozzle_diameter: 0.4 },
        { layer_height: 0.2 },
        { filament_diameter: 1.75 },
      ],
    });
    expect(params.nozzle_diameter).toBe(0.4);
    expect(params.layer_height).toBe(0.2);
    expect(params.filament_diameter).toBe(1.75);
  });

  it('dialog overrides win last', async () => {
    const params = await buildKernelParams({
      orcaSettingsMaps: [{ layer_height: 0.2 }],
      overrides: { layer_height: 0.32 },
    });
    expect(params.layer_height).toBe(0.32);
  });
});

describe('transformAndCenterOnOrigin', () => {
  it('scales coordinates and rotates 90 degrees around X while keeping Z min at 0', () => {
    const bar = new Float32Array([
      0, 0, 0,
      10, 0, 0,
      10, 20, 5,
    ]);
    const scaled = transformAndCenterOnOrigin([{ name: 'bar', modelPos: bar }], { scalePercent: 200 });
    const xs = [scaled[0], scaled[3], scaled[6]];
    const ys = [scaled[1], scaled[4], scaled[7]];
    const zs = [scaled[2], scaled[5], scaled[8]];
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(20, 4);
    expect(Math.max(...ys) - Math.min(...ys)).toBeCloseTo(40, 4);
    expect(Math.min(...zs)).toBeCloseTo(0, 4);
    expect(Math.max(...zs)).toBeCloseTo(10, 4);

    const rotX = transformAndCenterOnOrigin([{ name: 'bar', modelPos: bar }], { rotateXDeg: 90 });
    const rys = [rotX[1], rotX[4], rotX[7]];
    const rzs = [rotX[2], rotX[5], rotX[8]];
    // After 90 deg around X, original Y(20) and Z(5) extents swap.
    expect(Math.max(...rys) - Math.min(...rys)).toBeCloseTo(5, 4);
    expect(Math.min(...rzs)).toBeCloseTo(0, 4);
    expect(Math.max(...rzs)).toBeCloseTo(20, 4);
  });
});
