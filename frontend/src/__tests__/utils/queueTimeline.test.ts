import { describe, expect, it } from 'vitest';
import type { QueueTimelineBar } from '../../api/types_queue';
import {
  buildDays, buildTicks, clampStart, freeAt, historyHours, HOUR_MS, placeBars, tickStepMinutes, utilization,
} from '../../utils/queueTimeline';

const NOW = new Date(2026, 11, 24, 12, 0).getTime();
const bar = (kind: QueueTimelineBar['kind'], fromH: number, toH: number) =>
  ({
    kind,
    start: new Date(NOW + fromH * HOUR_MS).toISOString(),
    end: new Date(NOW + toH * HOUR_MS).toISOString(),
  }) as QueueTimelineBar;

describe('queueTimeline', () => {
  it('setzt Zeitmarken auf glatte Uhrzeiten', () => {
    const ticks = buildTicks(NOW - 1.4 * HOUR_MS, NOW + 4 * HOUR_MS, 120);
    expect(ticks.map((ms) => new Date(ms).getHours())).toEqual([12, 14]);
  });

  it('wählt gröbere Schritte bei wenig Platz', () => {
    expect(tickStepMinutes(24, 1200)).toBe(120);
    expect(tickStepMinutes(24, 240)).toBe(360);
    expect(tickStepMinutes(168, 300)).toBe(1440);
  });

  it('teilt den Ausschnitt in Tage', () => {
    const days = buildDays(NOW - 24 * HOUR_MS, NOW + 24 * HOUR_MS);
    expect(days.map((d) => new Date(d.startMs).getDate())).toEqual([23, 24, 25]);
    expect(days[2].endMs).toBe(NOW + 24 * HOUR_MS);
  });

  it('zählt überlappende Drucke einmal und Geplantes gar nicht', () => {
    const bars = placeBars([bar('done', -8, -4), bar('failed', -6, -4), bar('queued', 0, 5)]);
    expect(utilization(bars, NOW - 8 * HOUR_MS, NOW + 8 * HOUR_MS, NOW)).toBe(50);
    expect(utilization(bars, NOW + HOUR_MS, NOW + 2 * HOUR_MS, NOW)).toBeNull();
  });

  it('meldet, wann der Drucker frei wird', () => {
    expect(freeAt(placeBars([bar('active', -1, 1), bar('queued', 1, 3)]), NOW)).toBe(NOW + 3 * HOUR_MS);
    expect(freeAt(placeBars([bar('done', -3, -1)]), NOW)).toBeNull();
  });

  it('lädt weiter zurück, sobald der Ausschnitt es braucht, und bleibt in den Grenzen', () => {
    expect(historyHours(NOW - 8 * HOUR_MS, NOW)).toBe(48);
    expect(historyHours(NOW - 100 * HOUR_MS, NOW)).toBe(168);
    expect(historyHours(NOW - 500 * HOUR_MS, NOW)).toBe(720);
    expect(clampStart(NOW - 9999 * HOUR_MS, NOW, 24)).toBe(NOW - 720 * HOUR_MS);
  });

  it('lässt Balken ohne Startzeit weg', () => {
    expect(placeBars([{ ...bar('queued', 0, 1), start: null }])).toEqual([]);
  });
});
