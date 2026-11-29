/**
 * PrintLab Slicer-Kernel-Service — three-slicer als Headless-REST (Node).
 *
 * `POST /estimate`  { stl_base64, filament_type, layer_height, nozzle_diameter } →
 *   { ok: true, time_seconds, filament_mm, filament_grams?, layers, warnings }
 * `GET  /health`    → { ok: true, kernel: 'mt'|'st'|null }
 *
 * Der OrcaSlicer-abgeleitete WASM-Kern (three-slicer, AGPL) rechnet die echte
 * Schichtfolge — die Sofort-Kalkulation (Volumenschätzung) verfeinert ihre
 * Zeit-/Materialzahlen damit, wenn dieser Service erreichbar ist. Ohne ihn
 * bleibt die Volumen-Schätzung funktionsfähig (Fail-open).
 *
 * Start: `npm install` ( einmalig, in diesem Ordner ) dann
 * `node server.mjs` (Port 3010, oder PRINTLAB_KERNEL_PORT).
 */

import http from "node:http";
import { createSlicer } from "three-slicer";

const PORT = Number(process.env.PRINTLAB_KERNEL_PORT || 3010);
// Ein Slicer-Handle für alle Requests: der Kernel lebt im WASM-Heap.
const slicer = await createSlicer();
const DENSITY = { PLA: 1.24, PETG: 1.27, ABS: 1.04, ASA: 1.07, TPU: 1.21, "PLA-CF": 1.26 };

function estimateParams(body) {
  const params = {
    layer_height: Number(body.layer_height) || 0.2,
    first_layer_height: Number(body.layer_height) || 0.2,
    line_width: 0.42,
    wall_loops: 2,
    nozzle_diameter: 0.4,
    filament_diameter: 1.75,
  };
  const infill = Number(body.infill_percent);
  if (Number.isFinite(infill)) params.sparse_infill_density = infill;
  return params;
}

function filamentGrams(mm, filament_type) {
  const density = DENSITY[String(filament_type || "PLA").toUpperCase()] || 1.24;
  return (mm * Math.PI * Math.pow(1.75 / 2, 2) * density) / 1000; // Upstream "Before You Ship" #2
}

const server = http.createServer(async (req, res) => {
  if (req.method === "GET" && req.url === "/health") {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ ok: true, kernel: null }));
    return;
  }
  if (req.method === "POST" && req.url === "/estimate") {
    let raw = "";
    for await (const chunk of req) raw += chunk;
    try {
      const body = JSON.parse(raw);
      const stl = Buffer.from(String(body.stl_base64 || ""), "base64");
      if (stl.length < 200) throw new Error("no stl payload");
      const result = slicer.slice(stl, estimateParams(body));
      if (result.error) throw new Error(result.error);
      const stats = result.stats || {};
      res.writeHead(200, { "content-type": "application/json" });
      res.end(
        JSON.stringify({
          ok: true,
          time_seconds: Math.round(stats.time_estimate || 0),
          filament_mm: stats.filament_mm || 0,
          layers: stats.layers || 0,
          filament_grams: filamentGrams(stats.filament_mm || 0, body.filament_type),
          warnings: result.warnings || [],
        }),
      );
    } catch (error) {
      res.writeHead(500, { "content-type": "application/json" });
      res.end(JSON.stringify({ ok: false, error: String(error) }));
    }
    return;
  }
  res.writeHead(404, { "content-type": "application/json" });
  res.end(JSON.stringify({ ok: false, error: "unknown route" }));
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`[slicer-kernel] lauscht auf 127.0.0.1:${PORT}`);
});
