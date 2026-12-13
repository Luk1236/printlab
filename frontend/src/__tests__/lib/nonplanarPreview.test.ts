import { describe, expect, it } from 'vitest';
import { analyzeNonplanar, DEFAULT_HEAD, headClearanceFromProfile, SURFACE } from '../../lib/nonplanarPreview';

type Point = [number, number, number];
const quad = (a: Point, b: Point, c: Point, d: Point) => [...a, ...b, ...c, ...a, ...c, ...d];

/** Quader mit schräger Oberseite: vorne (x0) z0, hinten (x1) z1 hoch. */
function wedge(x0: number, x1: number, y0: number, y1: number, z0: number, z1: number): number[] {
  return [
    ...quad([x0, y0, 0], [x0, y1, 0], [x1, y1, 0], [x1, y0, 0]),
    ...quad([x0, y0, z0], [x1, y0, z1], [x1, y1, z1], [x0, y1, z0]),
    ...quad([x0, y0, 0], [x1, y0, 0], [x1, y0, z1], [x0, y0, z0]),
    ...quad([x1, y0, 0], [x1, y1, 0], [x1, y1, z1], [x1, y0, z1]),
    ...quad([x1, y1, 0], [x0, y1, 0], [x0, y1, z0], [x1, y1, z1]),
    ...quad([x0, y1, 0], [x0, y0, 0], [x0, y0, z0], [x0, y1, z0]),
  ];
}
const analyze = (soup: number[], layerHeight = 0.2) => analyzeNonplanar(new Float32Array(soup), { layerHeight });
const rise = (deg: number, run = 40) => run * Math.tan((deg * Math.PI) / 180);

describe('analyzeNonplanar', () => {
  it('finds nothing on a box: a level top has no steps', () => {
    const result = analyze(wedge(0, 40, 0, 30, 10, 10));
    expect(result.goodAreaCm2).toBe(0);
    expect(result.blockedAreaCm2).toBe(0);
    expect(result.maxStepMm).toBe(0);
    expect([...result.surface].every((kind) => kind === SURFACE.neutral)).toBe(true);
  });

  it('marks a gentle free slope as reachable and measures its area and step width', () => {
    const result = analyze(wedge(0, 40, 0, 30, 4, 4 + rise(5)));
    expect(result.goodAreaCm2).toBeCloseTo((40 / Math.cos((5 * Math.PI) / 180)) * 30 / 100, 1);
    expect(result.blockedAreaCm2).toBe(0);
    expect(result.maxStepMm).toBeCloseTo(0.2 / Math.tan((5 * Math.PI) / 180), 2);
  });

  it('blocks the low end of a slope that climbs higher than the head has room', () => {
    const soup = new Float32Array(wedge(0, 40, 0, 30, 4, 4 + rise(10)));
    const low = analyzeNonplanar(soup, { layerHeight: 0.2, head: { heightMm: 4.2, radiusMm: 72 } });
    const high = analyzeNonplanar(soup, { layerHeight: 0.2, head: { heightMm: 8, radiusMm: 72 } });
    // 10° steigen auf 40 mm um 7 mm: Bei 4,2 mm Düsenhöhe sind nur die oberen 4,2 mm / tan(10°) ≈ 24 mm frei.
    expect(low.goodAreaCm2 / (low.goodAreaCm2 + low.blockedAreaCm2)).toBeCloseTo(24 / 40, 1);
    expect(high.blockedAreaCm2).toBe(0);
  });

  it('halves the step width with half the layer height', () => {
    const soup = wedge(0, 40, 0, 30, 4, 4 + rise(10));
    expect(analyze(soup, 0.1).maxStepMm).toBeCloseTo(analyze(soup, 0.2).maxStepMm / 2, 3);
  });

  it('blocks a slope that is steeper than the nozzle flank', () => {
    const result = analyze(wedge(0, 40, 0, 30, 4, 4 + rise(45)));
    // Ganz oben an der Kante steht nichts Höheres mehr daneben, dort bleibt ein schmaler Rest frei.
    expect(result.goodAreaCm2).toBeLessThan(0.5);
    expect(result.blockedAreaCm2).toBeGreaterThan(10);
  });

  it('ignores near-vertical faces, where steps do not show', () => {
    const result = analyze(wedge(0, 40, 0, 30, 4, 4 + rise(75)));
    expect(result.goodAreaCm2 + result.blockedAreaCm2).toBe(0);
  });

  it('blocks only the part of a slope next to a tower', () => {
    const slope = wedge(0, 120, 0, 30, 4, 4 + rise(1.5, 120));
    const alone = analyze(slope);
    const withTower = analyze([...slope, ...wedge(-10, 0, 0, 30, 40, 40)]);
    expect(withTower.blockedAreaCm2).toBeGreaterThan(0);
    expect(withTower.goodAreaCm2).toBeGreaterThan(0);
    expect(withTower.goodAreaCm2 + withTower.blockedAreaCm2).toBeCloseTo(alone.goodAreaCm2, 1);
    // Frei ist nur, was weiter weg liegt als der Freiraum-Radius.
    for (let t = 0; t < withTower.surface.length; t++) {
      const x = (withTower.positions[t * 9] + withTower.positions[t * 9 + 3] + withTower.positions[t * 9 + 6]) / 3;
      if (withTower.surface[t] === SURFACE.good) expect(x).toBeGreaterThan(DEFAULT_HEAD.radiusMm - 5);
      if (withTower.surface[t] === SURFACE.blocked) expect(x).toBeLessThan(DEFAULT_HEAD.radiusMm + 5);
    }
  });

  it('sees a tower that is thinner than its grid', () => {
    const slope = wedge(0, 200, 0, 200, 4, 4 + rise(1.1, 200));
    expect(analyze(slope).blockedAreaCm2).toBe(0);
    expect(analyze([...slope, ...wedge(100, 100.3, 100, 100.3, 60, 60)]).blockedAreaCm2).toBeGreaterThan(50);
  });

  it('blocks a slope that lies under a roof', () => {
    const slope = wedge(0, 40, 0, 30, 4, 4 + rise(10));
    const roof = wedge(0, 40, 0, 30, 5, 5).map((v, i) => (i % 3 === 2 ? v + 30 : v));
    expect(analyze([...slope, ...roof]).goodAreaCm2).toBe(0);
  });

  it('does not count a face that points down', () => {
    const flipped = wedge(0, 40, 0, 30, 4, 4 + rise(10)).map((v, i) => (i % 3 === 2 ? 20 - v : v));
    const reversed: number[] = [];
    for (let i = 0; i < flipped.length; i += 9) {
      reversed.push(...flipped.slice(i, i + 3), ...flipped.slice(i + 6, i + 9), ...flipped.slice(i + 3, i + 6));
    }
    expect(analyze(reversed).goodAreaCm2).toBe(0);
  });

  it('survives degenerate triangles and rejects broken input', () => {
    expect(analyze([...wedge(0, 10, 0, 10, 5, 5), 1, 1, 1, 1, 1, 1, 1, 1, 1]).goodAreaCm2).toBe(0);
    expect(() => analyze([])).toThrow();
    expect(() => analyze([1, 2, 3])).toThrow();
    expect(() => analyze(wedge(0, 10, 0, 10, 5, 5), 0)).toThrow();
  });
});

describe('headClearanceFromProfile', () => {
  it('reads the P2S values and prefers the newer radius key', () => {
    const values = { nozzle_height: '4.2', extruder_clearance_radius: '72', extruder_clearance_max_radius: '68' };
    expect(headClearanceFromProfile(values)).toEqual({ heightMm: 4.2, radiusMm: 72 });
  });

  it('falls back for missing or unusable values', () => {
    expect(headClearanceFromProfile(undefined)).toEqual(DEFAULT_HEAD);
    expect(headClearanceFromProfile({ nozzle_height: '0', extruder_clearance_max_radius: ['68'] })).toEqual({
      heightMm: DEFAULT_HEAD.heightMm,
      radiusMm: 68,
    });
  });
});
