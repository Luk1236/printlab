import { request } from './core';
import type { BuiltModel } from './modelMaker';

export interface RemainderInfo {
  /** Schicht, an der der Drucker beim Abbruch war; null bei Drucken von vor v2.9.0. */
  last_layer: number | null;
  total_layers: number;
  /** Oberkante der letzten fertigen Schicht in mm. */
  height: number | null;
  total_height: number;
  /** Dateiname des gefundenen Originals. */
  source: string | null;
}

export interface BuiltRemainder {
  model: BuiltModel;
  template: BuiltModel | null;
  pins: number;
  matches: boolean;
  source: string;
}

export const remainderApi = {
  info: (archiveId: number) => request<RemainderInfo>(`/archives/${archiveId}/remainder`),
  build: (archiveId: number, body: { height: number; pins: boolean; source_file_id?: number }) =>
    request<BuiltRemainder>(`/archives/${archiveId}/remainder`, { method: 'POST', body: JSON.stringify(body) }),
};

/** Nur nicht fertig gedruckte, geslicte Drucke haben einen Rest. */
export const hasRemainder = (status: string) => ['failed', 'aborted', 'cancelled', 'stopped'].includes(status);
