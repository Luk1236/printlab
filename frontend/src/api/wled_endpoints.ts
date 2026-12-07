/* WLED-Endpunkte eines Druckers (#3124): eigenes Modul, damit `endpoints.ts` im Größenbudget bleibt. */

import { request } from './core';
import type { WLEDConnectionInfo, WLEDPreset } from './types_printer';

export const wledEndpoints = {
  getWledPresets: (id: number, baseUrl: string) =>
    request<WLEDPreset[]>(`/printers/${id}/wled/presets`, {
      method: 'POST',
      body: JSON.stringify({ base_url: baseUrl }),
    }),
  testWledConnection: (id: number, baseUrl: string) =>
    request<WLEDConnectionInfo>(`/printers/${id}/wled/test-connection`, {
      method: 'POST',
      body: JSON.stringify({ base_url: baseUrl }),
    }),
  testWledPreset: (id: number, baseUrl: string, presetId: number) =>
    request<{ success: boolean }>(`/printers/${id}/wled/test-preset`, {
      method: 'POST',
      body: JSON.stringify({ base_url: baseUrl, preset_id: presetId }),
    }),
};
