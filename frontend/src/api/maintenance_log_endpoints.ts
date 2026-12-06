/* Wartungsprotokoll (#3557): eigenes Modul wie `browser_endpoints.ts`, damit `endpoints.ts` im Größenbudget bleibt. */

import { API_BASE, authToken, parseContentDispositionFilename, request } from './core';
import type { MaintenanceLogPage } from './types_maintenance';

export const maintenanceLogEndpoints = {
  getMaintenanceLog: (printerId: number, options?: { limit?: number; offset?: number }) => {
    const params = new URLSearchParams();
    if (options?.limit !== undefined) params.set('limit', String(options.limit));
    if (options?.offset !== undefined) params.set('offset', String(options.offset));
    const query = params.toString();
    return request<MaintenanceLogPage>(`/maintenance/printers/${printerId}/log${query ? `?${query}` : ''}`);
  },
  // Ein Drucker, oder ohne Drucker die ganze Farm samt gelöschter Drucker.
  downloadMaintenanceLog: async (printerId?: number): Promise<void> => {
    const headers: Record<string, string> = {};
    if (authToken) {
      headers['Authorization'] = `Bearer ${authToken}`;
    }
    const path = printerId === undefined ? '/maintenance/log/export' : `/maintenance/printers/${printerId}/log/export`;
    const response = await fetch(`${API_BASE}${path}`, { headers });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.detail || `HTTP ${response.status}`);
    }
    const filename = parseContentDispositionFilename(response.headers.get('Content-Disposition')) || 'maintenance_log.csv';
    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    window.URL.revokeObjectURL(url);
  },
  cleanUpMaintenanceLog: (olderThanDays: number, printerId?: number) => {
    const path = printerId === undefined ? '/maintenance/log' : `/maintenance/printers/${printerId}/log`;
    return request<{ deleted: number }>(`${path}?older_than_days=${olderThanDays}`, { method: 'DELETE' });
  },
  deleteMaintenanceLogEntry: (entryId: number) =>
    request<{ status: string; id: number }>(`/maintenance/log/${entryId}`, { method: 'DELETE' }),
};
