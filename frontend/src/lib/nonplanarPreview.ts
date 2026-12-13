/**
 * Nicht-planar-Vorschau: Wo bekommt ein Modell sichtbare Treppenstufen, und wo könnte die Düse der Schräge folgen,
 * ohne anzustoßen?
 *
 * Reine Geometrie-Auswertung für die Anzeige — hieraus entsteht kein G-Code und kein Druckauftrag. Düsenhöhe und
 * Freiraum-Radius kommen aus dem Druckerprofil; der Flankenwinkel ist eine vorsichtige Annahme. „Erreichbar“ heißt
 * deshalb „lohnt einen Versuch“, nicht „sicher druckbar“.
 */

/** Winkel der Düsenflanke gegen die Waagerechte; steilere Flächen berührt die Flanke selbst. */
const FLANK_DEG = 30;

export interface HeadClearance {
  /** So hoch über der Düsenspitze beginnt der breite Teil des Druckkopfs (mm). */
  heightMm: number;
  /** Bis zu diesem Abstand stößt der Druckkopf an höhere Teile (mm). */
  radiusMm: number;
}

/** Werte aus `BBL/machine/common.json`, wenn das gewählte Profil keine nennt. */
export const DEFAULT_HEAD: HeadClearance = { heightMm: 4, radiusMm: 65 };

/** Freiraum aus den Werten eines Druckerprofils; unbrauchbare Angaben fallen auf `DEFAULT_HEAD` zurück. */
export function headClearanceFromProfile(values: Record<string, unknown> | undefined): HeadClearance {
  const read = (key: string) => {
    const raw = values?.[key];
    const value = Number.parseFloat(String(Array.isArray(raw) ? raw[0] : raw));
    return value > 0 ? value : undefined;
  };
  return {
    heightMm: read('nozzle_height') ?? DEFAULT_HEAD.heightMm,
    radiusMm: read('extruder_clearance_radius') ?? read('extruder_clearance_max_radius') ?? DEFAULT_HEAD.radiusMm,
  };
}

/** Flacher: praktisch eben, keine Stufen. */
const MIN_SLOPE_DEG = 1;
/** Steiler: die Stufen sind schmaler als die halbe Schicht und fallen nicht mehr auf. */
const MAX_SLOPE_DEG = 60;

const GRID_CELLS = 96;
const MIN_CELL_MM = 0.5;
const TOLERANCE_MM = 0.05;
const SUBDIVIDE_PARTS = 48;
const MAX_TRIANGLES_TO_SUBDIVIDE = 300_000;

const TAN = (deg: number) => Math.tan((deg * Math.PI) / 180);

export const SURFACE = { neutral: 0, good: 1, blocked: 2 } as const;
/** Blau und Orange statt Grün und Rot: auch bei Farbfehlsichtigkeit zu unterscheiden. */
export const SURFACE_COLORS = { neutral: '#9ca3af', good: '#3b82f6', blocked: '#f97316' } as const;

export interface NonplanarAnalysis {
  /** Dreiecks-Suppe (N*9); große schräge Dreiecke sind unterteilt, damit die Färbung örtlich stimmt. */
  positions: Float32Array;
  /** Je Dreieck ein Wert aus `SURFACE`. */
  surface: Uint8Array;
  goodAreaCm2: number;
  blockedAreaCm2: number;
  /** Breiteste Treppenstufe auf den schrägen Flächen (mm). */
  maxStepMm: number;
}

interface Facet {
  area: number;
  /** Neigung gegen die Waagerechte; `null` = zeigt nach unten oder ist entartet. */
  slopeDeg: number | null;
}

function facet(p: ArrayLike<number>, o: number): Facet {
  const ux = p[o + 3] - p[o], uy = p[o + 4] - p[o + 1], uz = p[o + 5] - p[o + 2];
  const vx = p[o + 6] - p[o], vy = p[o + 7] - p[o + 1], vz = p[o + 8] - p[o + 2];
  const nx = uy * vz - uz * vy;
  const ny = uz * vx - ux * vz;
  const nz = ux * vy - uy * vx;
  const length = Math.hypot(nx, ny, nz);
  if (!(length > 1e-9) || nz <= 0) return { area: length / 2 || 0, slopeDeg: null };
  return { area: length / 2, slopeDeg: (Math.acos(Math.min(1, nz / length)) * 180) / Math.PI };
}

const hasSteps = (slopeDeg: number | null): slopeDeg is number =>
  slopeDeg != null && slopeDeg > MIN_SLOPE_DEG && slopeDeg <= MAX_SLOPE_DEG;

/** Schräge Dreiecke an der längsten Kante teilen, bis keine Kante länger als `maxEdge` ist. */
function subdivideSlopes(positions: Float32Array, maxEdge: number): Float32Array {
  const out: number[] = [];
  const stack: number[][] = [];
  for (let o = 0; o < positions.length; o += 9) {
    const triangle = Array.from(positions.subarray(o, o + 9));
    if (!hasSteps(facet(triangle, 0).slopeDeg)) {
      for (const value of triangle) out.push(value);
      continue;
    }
    stack.push(triangle);
    while (stack.length > 0) {
      const t = stack.pop() as number[];
      let longest = 0;
      let edge = 0;
      for (let i = 0; i < 3; i++) {
        const a = i * 3, b = ((i + 1) % 3) * 3;
        const length = Math.hypot(t[b] - t[a], t[b + 1] - t[a + 1], t[b + 2] - t[a + 2]);
        if (length > longest) {
          longest = length;
          edge = i;
        }
      }
      if (longest <= maxEdge) {
        for (const value of t) out.push(value);
        continue;
      }
      const a = t.slice(edge * 3, edge * 3 + 3);
      const b = t.slice(((edge + 1) % 3) * 3, ((edge + 1) % 3) * 3 + 3);
      const c = t.slice(((edge + 2) % 3) * 3, ((edge + 2) % 3) * 3 + 3);
      const mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
      stack.push([...a, ...mid, ...c], [...mid, ...b, ...c]);
    }
  }
  return new Float32Array(out);
}

/** Höhenkarte von oben: je Zelle die Höhe in der Zellmitte und der höchste Eckpunkt (fängt dünne Türme). */
class HeightMap {
  readonly cell: number;
  readonly columns: number;
  readonly rows: number;
  private readonly centre: Float32Array;
  private readonly peak: Float32Array;
  private readonly peakXY: Float32Array;
  private readonly minX: number;
  private readonly minY: number;

  constructor(positions: Float32Array, minX: number, minY: number, width: number, depth: number) {
    this.minX = minX;
    this.minY = minY;
    this.cell = Math.max(Math.max(width, depth) / GRID_CELLS, MIN_CELL_MM);
    this.columns = Math.floor(width / this.cell) + 1;
    this.rows = Math.floor(depth / this.cell) + 1;
    const cells = this.columns * this.rows;
    this.centre = new Float32Array(cells).fill(-Infinity);
    this.peak = new Float32Array(cells).fill(-Infinity);
    this.peakXY = new Float32Array(cells * 2);
    for (let o = 0; o < positions.length; o += 9) {
      for (let v = o; v < o + 9; v += 3) this.addVertex(positions[v], positions[v + 1], positions[v + 2]);
      this.addTriangle(positions, o);
    }
  }

  index(x: number, y: number): number {
    const column = Math.min(this.columns - 1, Math.max(0, Math.floor((x - this.minX) / this.cell)));
    const row = Math.min(this.rows - 1, Math.max(0, Math.floor((y - this.minY) / this.cell)));
    return row * this.columns + column;
  }

  private addVertex(x: number, y: number, z: number): void {
    const i = this.index(x, y);
    if (z > this.peak[i]) {
      this.peak[i] = z;
      this.peakXY[i * 2] = x;
      this.peakXY[i * 2 + 1] = y;
    }
  }

  private addTriangle(p: Float32Array, o: number): void {
    const ax = p[o], ay = p[o + 1], az = p[o + 2];
    const bx = p[o + 3], by = p[o + 4], bz = p[o + 5];
    const cx = p[o + 6], cy = p[o + 7], cz = p[o + 8];
    const det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
    if (Math.abs(det) < 1e-9) return; // senkrecht: die Eckpunkte reichen
    const toColumn = (x: number) => (x - this.minX) / this.cell - 0.5;
    const toRow = (y: number) => (y - this.minY) / this.cell - 0.5;
    const c0 = Math.max(0, Math.ceil(toColumn(Math.min(ax, bx, cx))));
    const c1 = Math.min(this.columns - 1, Math.floor(toColumn(Math.max(ax, bx, cx))));
    const r0 = Math.max(0, Math.ceil(toRow(Math.min(ay, by, cy))));
    const r1 = Math.min(this.rows - 1, Math.floor(toRow(Math.max(ay, by, cy))));
    for (let row = r0; row <= r1; row++) {
      const y = this.minY + (row + 0.5) * this.cell;
      for (let column = c0; column <= c1; column++) {
        const x = this.minX + (column + 0.5) * this.cell;
        const wa = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / det;
        const wb = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / det;
        const wc = 1 - wa - wb;
        if (wa < -1e-6 || wb < -1e-6 || wc < -1e-6) continue;
        const z = wa * az + wb * bz + wc * cz;
        const i = row * this.columns + column;
        if (z > this.centre[i]) this.centre[i] = z;
      }
    }
  }

  /** Stößt Düse oder Druckkopf an, wenn die Spitze auf (x, y, z) steht? */
  collides(x: number, y: number, z: number, head: HeadClearance): boolean {
    const reach = Math.ceil(head.radiusMm / this.cell) + 1;
    const home = this.index(x, y);
    const homeColumn = home % this.columns;
    const homeRow = Math.floor(home / this.columns);
    const flank = TAN(FLANK_DEG);
    const hits = (ox: number, oy: number, height: number) => {
      const distance = Math.hypot(ox - x, oy - y);
      if (distance > head.radiusMm) return false;
      return height > z + TOLERANCE_MM + Math.min(distance * flank, head.heightMm);
    };
    for (let row = Math.max(0, homeRow - reach); row <= Math.min(this.rows - 1, homeRow + reach); row++) {
      for (let column = Math.max(0, homeColumn - reach); column <= Math.min(this.columns - 1, homeColumn + reach); column++) {
        const i = row * this.columns + column;
        if (this.peak[i] > z && hits(this.peakXY[i * 2], this.peakXY[i * 2 + 1], this.peak[i])) return true;
        if (
          this.centre[i] > z &&
          hits(this.minX + (column + 0.5) * this.cell, this.minY + (row + 0.5) * this.cell, this.centre[i])
        ) {
          return true;
        }
      }
    }
    return false;
  }
}

/** Wertet eine Dreiecks-Suppe (Z nach oben, mm) aus. */
export function analyzeNonplanar(
  source: Float32Array,
  options: { layerHeight: number; head?: HeadClearance },
): NonplanarAnalysis {
  const head = options.head ?? DEFAULT_HEAD;
  if (source.length === 0 || source.length % 9 !== 0) throw new Error('triangle soup must be a multiple of 9 floats');
  if (!(options.layerHeight > 0)) throw new Error('layer height must be positive');

  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (let i = 0; i < source.length; i += 3) {
    minX = Math.min(minX, source[i]);
    maxX = Math.max(maxX, source[i]);
    minY = Math.min(minY, source[i + 1]);
    maxY = Math.max(maxY, source[i + 1]);
  }
  const extent = Math.max(maxX - minX, maxY - minY);
  const positions =
    source.length / 9 <= MAX_TRIANGLES_TO_SUBDIVIDE
      ? subdivideSlopes(source, Math.max(extent / SUBDIVIDE_PARTS, 1))
      : source;
  const map = new HeightMap(positions, minX, minY, maxX - minX, maxY - minY);

  const triangles = positions.length / 9;
  const surface = new Uint8Array(triangles);
  const facets: { t: number; area: number; cell: number; z: number }[] = [];
  // Geprüft wird einmal je Zelle, am höchsten schrägen Punkt darin; sonst dauern feine Modelle zu lange.
  const top = new Map<number, { x: number; y: number; z: number }>();
  let maxStepMm = 0;
  for (let t = 0; t < triangles; t++) {
    const o = t * 9;
    const { area, slopeDeg } = facet(positions, o);
    if (!hasSteps(slopeDeg)) continue;
    const x = (positions[o] + positions[o + 3] + positions[o + 6]) / 3;
    const y = (positions[o + 1] + positions[o + 4] + positions[o + 7]) / 3;
    const z = (positions[o + 2] + positions[o + 5] + positions[o + 8]) / 3;
    const cell = map.index(x, y);
    const best = top.get(cell);
    if (!best || z > best.z) top.set(cell, { x, y, z });
    facets.push({ t, area, cell, z });
    maxStepMm = Math.max(maxStepMm, options.layerHeight / TAN(slopeDeg));
  }

  const blockedCell = new Map<number, boolean>();
  for (const [cell, point] of top) blockedCell.set(cell, map.collides(point.x, point.y, point.z, head));
  // Deutlich tiefer als der höchste Punkt der Zelle heißt: Die Fläche liegt unter einer anderen.
  const coveredBelow = map.cell * Math.SQRT2 * TAN(MAX_SLOPE_DEG) + TOLERANCE_MM;
  let good = 0;
  let blocked = 0;
  for (const { t, area, cell, z } of facets) {
    const covered = z < (top.get(cell)?.z ?? z) - coveredBelow;
    if (covered || blockedCell.get(cell)) {
      surface[t] = SURFACE.blocked;
      blocked += area;
    } else {
      surface[t] = SURFACE.good;
      good += area;
    }
  }
  return { positions, surface, goodAreaCm2: good / 100, blockedAreaCm2: blocked / 100, maxStepMm };
}
