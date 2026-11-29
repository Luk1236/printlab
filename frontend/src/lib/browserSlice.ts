/**
 * In-browser slicing engine — `three-slicer` (0.4.4, AGPL), der OrcaSlicer-Kern
 * als WASM, hier im Arbeitsthread des Slice-Browsers (Worker via
 * `createSlicerClient()`).
 *
 * Warum dieses Modul existiert: der Server-Sidecar ist ein Desktop-Bauskasten
 * (OrcaSlicer CLI im Container). Der Browser-Kern slict **auf diesem Gerät**,
 * ohne Server — dieselbe Engine-Achse, die `lib/sliceEngines.ts` als
 * `'browser'` führt. Der Ablauf:
 *
 *   1. `prepareInput()` — Datei (STL/3MF/OBJ/AMF/PLY) in eine
 *      Dreiecks-Suppe zerlegen (`three-slicer-viewer/loaders`, MIT), um das
 *      Zentrum auf den Ursprung legen und auf das Bett setzen (der Kern
 *      übernimmt die Sitzung selbst — „origin-centered, not bed-centered",
 *      siehe Upstream "Before You Ship" #1) und als Binär-STL in den Kern
 *      zurückgeben.
 *   2. Parameter: die Orca-JSON-Profile (Drucker/Prozess/Filament, dieselbe
 *      Quelle wie der Sidecar-Pfad) → `deriveKernelParams()`.
 *   3. `sliceInBrowser()` — Worker-Slice mit Fortschritt; Ergebnis G-Code +
 *      Stats + Warnungen. Warnungen sind der Kanal für die Stille-Fehler des
 *      Kernels (z. B. `'over_bed_model'`); nichts wird abgefangen.
 *   4. Der G-Code fließt zum Server (`/slice-browser-result`), wo der
 *      Container gebaut und die Datei eingetragen wird.
 *
 * Die Vorschau bleibt bewusst beim G-Code-Viewer: der Kern-G-Code trägt keine
 * `;TYPE:`-Kommente, ein Rollen-Parser würde alles als Wand lesen (upstream
 * "Before You Ship" #3) — das Ergebnis landet in der Bibliothek und dessen
 * Viewer zeigt es, wie der Sidecar-Pfad es auch tut.
 */

import type { SlicerClient } from 'three-slicer/client';

// Die Node-Guards des Emscripten-Glues (node:module / node:worker_threads)
// laufen nur in Node-Pfaden an; im Browser fährt der Kern über fetch/WASM.
// rolldown externalisiert beide Module mit Warnung — die Warnungen für genau
// diese Bausteine dreht die Vite-Konfiguration ab (Muster wie
// occt-import-js, #2976). Der Import-Typ ist reine Typenangabe.

export interface BrowserSliceParams {
  /** Orca-Schema-Maps: Preset-JSONs (Drucker/Prozess/Filament), dieselbe Form,
   * die der Sidecar-Pfad seinem CLI liefert. `deriveKernelParams` füllt die
   * Reste mit Schema-Defaults. */
  orcaSettingsMaps?: (Record<string, unknown> | null | undefined)[];
  /** Reine Overrides (kompakte Dialog-Steuerelemente) — Orca-Schlüssel. */
  overrides?: Record<string, unknown>;
}

/** Loader-Typ lokal gespiegelt (`three-slicer-viewer/loaders`, importiert nur dynamisch). */
export interface LoadedObjectLike {
  name: string;
  /** Dreiecks-Suppe (N*9, model z-up). */
  modelPos: Float32Array;
}

export interface BrowserSliceProgress {
  done: number;
  total: number;
}

export interface BrowserSliceOutcome {
  gcode: string;
  printTimeSeconds: number;
  filamentUsedMm: number;
  filamentUsedG: number;
  /** ein Eintrag pro Extruder (0-basiert `tool`), wie der Intake ihn erwartet */
  breakdown: Array<{ tool: number; used_g: number; type: string; color: string }>;
  layers: number;
  warnings: string[];
  throughput: { ms: number; layersPerSecond: number } | null;
}

let clientPromise: Promise<SlicerClient | null> | null = null;

function getClientPromise(): Promise<SlicerClient | null> {
  clientPromise ??= (async () => {
    try {
      const { createSlicerClient } = await import('three-slicer/client');
      const client = createSlicerClient();
      await client.warmup();
      return client;
    } catch (error) {
      clientPromise = null;
      throw error instanceof Error ? error : new Error(String(error));
    }
  })();
  return clientPromise;
}

/**
 * Lädt den Kernel vor, damit der erste Slice-Klick nicht auf die 6-MB-WASM
 * wartet. True, wenn der Kern bereit ist; false bei jedem Fehler (die
 * Browser-Engine ist dann nicht anwählbar — der Dialog zeigt den Grund).
 */
export async function warmBrowserSlicer(): Promise<boolean> {
  try {
    const client = await getClientPromise();
    return client !== null;
  } catch {
    return false;
  }
}

/**
 * Legt den Klotz um das X/Y-Bounding-Box-Zentrum auf den Ursprung und hebt
 * Z so, dass der tiefste Punkt auf z=0 sitzt. Der Kern sitzt das Modell
 * selbst aufs Bett und nimmt Platten-lokale Koordinaten — eine Voraus-Zentrierung
 * auf die Bettmitte würde den Versatz doppelt addieren und das Teil
 * außerhalb slicen (upstream "Before You Ship" #1).
 *
 * Exportiert bewusst: die Unit-Tests prüfen die Normalisierung einzeln.
 */
export function centeredOnOrigin(objects: LoadedObjectLike[]): Float32Array {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const obj of objects) {
    const pos = obj.modelPos;
    for (let i = 0; i < pos.length; i += 3) {
      for (let axis = 0; axis < 3; axis++) {
        const value = pos[i + axis];
        if (value < min[axis]) min[axis] = value;
        if (value > max[axis]) max[axis] = value;
      }
    }
  }
  const centerY = (min[1] + max[1]) / 2;
  const centerX = (min[0] + max[0]) / 2;
  const zShift = min[2];
  const total = objects.reduce((sum, obj) => sum + obj.modelPos.length, 0);
  const out = new Float32Array(total);
  let offset = 0;
  for (const obj of objects) {
    const pos = obj.modelPos;
    for (let i = 0; i < pos.length; i += 3) {
      out[offset + i] = pos[i] - centerX;
      out[offset + i + 1] = pos[i + 1] - centerY;
      out[offset + i + 2] = pos[i + 2] - zShift;
    }
    offset += pos.length;
  }
  return out;
}

/**
 * Triangle-Suppe → binär STL (uint32 Dreiecke, uint16 Attribut 0, 80-Byte-Header).
 * Der Kern nimmt an der SDK-Grenze nur Binär-STL — das ist der Weg, wie die
 * fünf vom Loader unterstützten Formate dorthin kommen.
 *
 * `mirrorY` bringt die Suppe in den Kern-Frame: der Orca-Kern behandelt die
 * zweite Achse in seiner Drucker-Ebene entgegengesetzt zur Loader-Konvention
 * (nachgemessen am asymmetrischen L-Probe: die Masse verlagert sich auf dem
 * Output auf die andere Bettseite). Gespiegelt wird mit umgekehrter
 * Dreiecks-Winding, damit die aus den Punkten abgeleiteten STL-Normalen nach
 * außen zeigen bleiben.
 */
export function positionsToBinaryStl(positions: Float32Array, mirrorY = true): ArrayBuffer {
  if (positions.length === 0 || positions.length % 9 !== 0) {
    throw new Error('triangle soup must be a multiple of 9 floats');
  }
  const triangles = positions.length / 9;
  const buffer = new ArrayBuffer(84 + triangles * 50);
  const view = new DataView(buffer);
  view.setUint32(80, triangles, true);
  let offset = 84;
  // (a,b,c) -> im Mirror (a,c,b): die Vertexpunkte pro Dreieck liegen an
  // base+0..8; die Indexreihenfolge folgt der Spiegelung.
  const order = mirrorY ? [0, 2, 1] : [0, 1, 2];
  for (let t = 0; t < triangles; t++) {
    const base = t * 9;
    const pts = [
      positions[base + order[0] * 3],
      positions[base + order[0] * 3 + 1],
      positions[base + order[0] * 3 + 2],
      positions[base + order[1] * 3],
      positions[base + order[1] * 3 + 1],
      positions[base + order[1] * 3 + 2],
      positions[base + order[2] * 3],
      positions[base + order[2] * 3 + 1],
      positions[base + order[2] * 3 + 2],
    ];
    const aX = pts[0], aY = mirrorY ? -pts[1] : pts[1], aZ = pts[2];
    const bX = pts[3], bY = mirrorY ? -pts[4] : pts[4], bZ = pts[5];
    const cX = pts[6], cY = mirrorY ? -pts[7] : pts[7], cZ = pts[8];
    // Normale aus dem Kreuzprodukt (STL-Konvention: rechtshändig, mm).
    const uX = bX - aX, uY = bY - aY, uZ = bZ - aZ;
    const vX = cX - aX, vY = cY - aY, vZ = cZ - aZ;
    let nX = uY * vZ - uZ * vY;
    let nY = uZ * vX - uX * vZ;
    let nZ = uX * vY - uY * vX;
    const length = Math.hypot(nX, nY, nZ) || 1;
    nX /= length; nY /= length; nZ /= length;
    view.setFloat32(offset, nX, true); view.setFloat32(offset + 4, nY, true); view.setFloat32(offset + 8, nZ, true);
    view.setFloat32(offset + 12, aX, true); view.setFloat32(offset + 16, aY, true); view.setFloat32(offset + 20, aZ, true);
    view.setFloat32(offset + 24, bX, true); view.setFloat32(offset + 28, bY, true); view.setFloat32(offset + 32, bZ, true);
    view.setFloat32(offset + 36, cX, true); view.setFloat32(offset + 40, cY, true); view.setFloat32(offset + 44, cZ, true);
    view.setUint16(offset + 48, 0, true);
    offset += 50;
  }
  return buffer;
}

/** Datei (STL/OBJ/3MF/AMF/PLY) → Binär-STL für den Kern (siehe oben). */
export async function prepareInput(fileName: string, source: ArrayBuffer | Blob): Promise<ArrayBuffer> {
  const { loadModel } = await import('three-slicer-viewer/loaders');
  const objects = (await loadModel(fileName, source)) as LoadedObjectLike[];
  if (objects.length === 0) throw new Error('model contains no triangles');
  return positionsToBinaryStl(centeredOnOrigin(objects));
}

/** Orca-Maps (+Dialog-Overrides) → Kern-Parameter. Dynamisch importiert, weil
 * das Schema-JSON (0,4 MB) nicht in den Einstiegs-Chunk soll. */
export async function buildKernelParams(settings: BrowserSliceParams): Promise<Record<string, unknown>> {
  const { deriveKernelParams } = await import('three-slicer/settings');
  let merged: Record<string, unknown> = {};
  for (const map of settings.orcaSettingsMaps ?? []) {
    if (map && typeof map === 'object') {
      merged = { ...merged, ...map };
    }
  }
  if (settings.overrides) {
    merged = { ...merged, ...settings.overrides };
  }
  return deriveKernelParams(merged);
}

// PLA-typische Rohdichte als Intake-Standard, wenn kein Profil sie setzt —
// g-Formel aus dem Upstream „Before You Ship" #2.
const DEFAULT_FILAMENT_DENSITY = 1.24;
const DEFAULT_FILAMENT_DIAMETER = 1.75;

function statsNumber(statv: unknown): number {
  const value = typeof statv === 'number' ? statv : Number(statv);
  return Number.isFinite(value) ? value : 0;
}

/**
 * Slicet im Browser. Wirft bei `result.error` mit dem Text des Kern; die
 * Warnungen (z. B. Modell außerhalb des Betts) reisen im Ergebnis weiter.
 */
export async function sliceInBrowser(
  stlBuffer: ArrayBuffer,
  params: Record<string, unknown>,
  onProgress?: (progress: BrowserSliceProgress) => void,
): Promise<BrowserSliceOutcome> {
  const client = await getClientPromise();
  if (!client) throw new Error('browser slicer not available');

  const result = await client.slice(stlBuffer, params, {
    onProgress: (done, total) => onProgress?.({ done, total }),
  });
  if (result.error) {
    throw new Error(result.error);
  }

  const stats = (result.stats ?? {}) as Record<string, unknown>;
  const gcode = result.gcode ?? '';
  const filamentMm = statsNumber(stats.filament_mm);
  const density = statsNumber(params.filament_density) || DEFAULT_FILAMENT_DENSITY;
  const diameter = statsNumber(params.filament_diameter) || DEFAULT_FILAMENT_DIAMETER;
  const areaPerMm = Math.PI * (diameter / 2) * (diameter / 2);
  const usedG = (filamentMm * areaPerMm * density) / 1000;

  const byTool = Array.isArray(stats.filament_mm_by_tool) ? (stats.filament_mm_by_tool as number[]) : [];
  const breakdown = byTool.map((toolMm, tool) => ({
    tool,
    used_g: (statsNumber(toolMm) * areaPerMm * density) / 1000,
    type: '',
    color: '',
  }));

  return {
    gcode,
    printTimeSeconds: Math.round(statsNumber(stats.time_estimate)),
    filamentUsedMm: filamentMm,
    filamentUsedG: breakdown.length > 0 ? breakdown.reduce((sum, entry) => sum + entry.used_g, 0) : usedG,
    breakdown,
    layers: statsNumber(stats.layers),
    warnings: (result.warnings ?? []).map(String),
    throughput: result.throughput
      ? { ms: statsNumber(result.throughput.ms), layersPerSecond: statsNumber(result.throughput.layersPerSecond) }
      : null,
  };
}
