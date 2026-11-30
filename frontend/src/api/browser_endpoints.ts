/* In-browser kernel intake endpoints (three-slicer, T9/T10-Vertiefung).
 *
 * Own module wie `hardware_endpoints.ts`: der Größenbudget-Wächter sieht
 * `endpoints.ts` bei 4050 Zeilen — das Browser-Slicing kam dazu und zieht in
 * sein eigenes Modul statt die Datei über die Grenze zu drücken. Die zwei
 * Endpunkte spiegeln die Browser-Engine: rohe Modellbytes rein (für den
 * WASM-Kern) und das fertige G-Code-Ergebnis zurück (verpackt in
 * `utils/gcode_container.py` und wie ein Slice eingetragen).
 */

import { API_BASE, authToken, request } from './core';
import type { BrowserSliceIntakeBody, SliceArchiveResultResponse, SliceResultResponse } from './types_slicer';

export const browserEndpoints = {
  /** Raw model bytes for the in-browser kernel (STL/OBJ/3MF/AMF/PLY). */
  getLibraryFileBytes: async (fileId: number): Promise<ArrayBuffer> => {
    const headers: Record<string, string> = {};
    if (authToken) {
      headers['Authorization'] = `Bearer ${authToken}`;
    }
    const response = await fetch(`${API_BASE}/library/files/${fileId}/download`, { headers });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.detail || `HTTP ${response.status}`);
    }
    return response.arrayBuffer();
  },

  /** Single-plate binary STL extracted from a multi-plate 3MF for browser slicing. */
  getLibraryFilePlateStl: async (fileId: number, plateId: number): Promise<ArrayBuffer> => {
    const headers: Record<string, string> = {};
    if (authToken) {
      headers['Authorization'] = `Bearer ${authToken}`;
    }
    const response = await fetch(`${API_BASE}/library/files/${fileId}/plates/${plateId}/stl`, { headers });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.detail || `HTTP ${response.status}`);
    }
    return response.arrayBuffer();
  },

  /** Same as above for a print-archive source. */
  getArchiveFileBytes: async (archiveId: number): Promise<ArrayBuffer> => {
    const headers: Record<string, string> = {};
    if (authToken) {
      headers['Authorization'] = `Bearer ${authToken}`;
    }
    const response = await fetch(`${API_BASE}/archives/${archiveId}/download`, { headers });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.detail || `HTTP ${response.status}`);
    }
    return response.arrayBuffer();
  },

  /** POST /library/files/{id}/slice-browser-result — the browser sliced, the
   * server packs the container and files it; synchronous, SliceResponse. */
  sliceLibraryFileBrowserResult: (fileId: number, body: BrowserSliceIntakeBody) =>
    request<SliceResultResponse>(`/library/files/${fileId}/slice-browser-result`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  /** Same path for a print-archive source: the re-slice lands in the archive
   * tree, printer/project metadata inherited from the source. */
  sliceArchiveBrowserResult: (archiveId: number, body: BrowserSliceIntakeBody) =>
    request<SliceArchiveResultResponse>(`/archives/${archiveId}/slice-browser-result`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
};
