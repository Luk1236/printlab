/**
 * Unit-Tests für die In-Browser-Slicing-Hilfen (three-slicer-Kern, T9/T10-Vertiefung).
 *
 * Getestet werden die reinen Teile — STL-Kodierung, Normalisierung und die
 * Parameter-Ableitung —, nicht ein echter Kernel-Lauf (der braucht die 6-MB-WASM
 * und läuft im Worker; er ist durch die CI-Bau-Integrität und die
 * Upstream-Invarianten-Tests gedekt).
 */

import { describe, it, expect } from 'vitest';
import {
  positionsToBinaryStl,
  centeredOnOrigin,
  buildKernelParams,
  transformAndCenterOnOrigin,
  resolveBrowserCatalogMaps,
  mergeBrowserProfileMaps,
  validateBrowserGeneratedGcode,
  analyzeBrowserGcodePreflight,
  type LoadedObjectLike,
} from '../../lib/browserSlice';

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

describe('resolveBrowserCatalogMaps & mergeBrowserProfileMaps', () => {
  it('fetches catalog profiles on demand and protects catalog start G-code against empty server overrides', async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('slot=printer')) {
        return new Response(
          JSON.stringify({
            found: true,
            name: 'Bambu Lab P2S 0.4 nozzle',
            default_bed_type: 'Textured PEI Plate',
            values: {
              printable_area: ['0x0', '256x0', '256x256', '0x256'],
              machine_start_gcode: 'M1002 gcode_claim_action : 1\nG28\nM620 S0A\n',
              machine_end_gcode: 'M400\nM104 S0\n',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('slot=filament')) {
        return new Response(
          JSON.stringify({
            found: true,
            name: 'Bambu PLA Basic @BBL P2S',
            default_bed_type: null,
            values: {
              filament_type: ['PLA'],
              nozzle_temperature: ['220'],
              textured_plate_temp: ['55'],
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify({ found: true, name: '0.20mm Standard @BBL P2S', default_bed_type: null, values: { layer_height: '0.2' } }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }) as typeof fetch;

    try {
      const catalog = await resolveBrowserCatalogMaps({
        printerName: 'Bambu Lab P2S 0.4 nozzle',
        processName: '0.20mm Standard @BBL P2S',
        filamentName: 'Bambu PLA Basic @BBL P2S',
        filamentType: 'PLA',
      });
      expect(catalog.matchedPrinterName).toBe('Bambu Lab P2S 0.4 nozzle');
      expect(String(catalog.printerMap.machine_start_gcode || '')).toContain('M620');
      expect(String(catalog.printerMap.machine_start_gcode || '')).toContain('gcode_claim_action');
      expect(String(catalog.printerMap.machine_start_gcode || '')).toContain('G28');
      expect(String(catalog.printerMap.machine_end_gcode || '')).toContain('M400');

      const merged = mergeBrowserProfileMaps({
        catalog,
        serverPrinterValues: { machine_start_gcode: '', machine_end_gcode: null },
        serverProcessValues: {},
        serverFilamentValues: {},
      });
      const params = await buildKernelParams({ orcaSettingsMaps: [merged] });
      expect(params.bed_width).toBe(256);
      expect(params.bed_depth).toBe(256);
      expect(Number(params.nozzle_temp)).toBeGreaterThanOrEqual(215);
      expect(Number(params.bed_temp)).toBeGreaterThanOrEqual(50);
      expect(String(params.machine_start_gcode || '')).toContain('M620');
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it('normalizes stringified printable_area and percentage infill from server presets', async () => {
    const params = await buildKernelParams({
      orcaSettingsMaps: [
        {
          printable_area: ['0x0', '256x0', '256x256', '0x256'],
          sparse_infill_density: '15%',
          nozzle_temperature: ['220'],
          textured_plate_temp: ['55'],
          curr_bed_type: 'Textured PEI Plate',
        },
      ],
    });
    expect(params.bed_width).toBe(256);
    expect(params.bed_depth).toBe(256);
    expect(params.infill_density).toBeCloseTo(0.15, 5);
    expect(params.nozzle_temp).toBe(220);
    expect(params.bed_temp).toBe(55);
  });
});

describe('validateBrowserGeneratedGcode', () => {
  it('rejects mini-kernel preamble without homing or AMS load', () => {
    expect(() =>
      validateBrowserGeneratedGcode(
        'M140 S45\nM104 S200\n; (no G28 homing — mini-kernel preamble)\nG92 E0\n',
        false,
      ),
    ).toThrow(/Start-G-Code/i);
  });

  it('rejects Bambu slices missing M620 or gcode_claim_action and accepts complete ones', () => {
    expect(() => validateBrowserGeneratedGcode('G28\nM104 S220\n', true)).toThrow(/M620/);
    expect(() =>
      validateBrowserGeneratedGcode(
        'M1002 gcode_claim_action : 1\nG28\nM620 S0A\nM621 S0A\nG1 X10 Y10 E0.5\n',
        true,
      ),
    ).not.toThrow();
  });
});

describe('analyzeBrowserGcodePreflight', () => {
  it('detects complete Bambu start/end G-code and nozzle/bed temperatures', () => {
    const gcode = [
      'M1002 gcode_claim_action : 1',
      'M140 S70',
      'M104 S250',
      'M620 S0A',
      'G28',
      'G1 X10 Y10 E0.4',
      'M400',
      'M104 S0',
      'M140 S0',
    ].join('\n');
    const summary = analyzeBrowserGcodePreflight(gcode, true);
    expect(summary.status).toBe('ok');
    expect(summary.hasG28).toBe(true);
    expect(summary.hasM620).toBe(true);
    expect(summary.hasEndGcode).toBe(true);
    expect(summary.nozzleTempC).toBe(250);
    expect(summary.bedTempC).toBe(70);
    expect(summary.issues).toEqual([]);
  });

  it('flags missing start sequence and temps cleanly', () => {
    const summary = analyzeBrowserGcodePreflight('; (no G28 homing — mini-kernel preamble)\nG1 X1 Y1', true);
    expect(summary.status).toBe('error');
    expect(summary.issues.length).toBeGreaterThanOrEqual(2);
  });
});
