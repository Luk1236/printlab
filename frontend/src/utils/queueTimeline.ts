import type { QueueTimelineBar } from '../api/types_queue';

/** Rechenteil der Zeitleiste: Ausschnitt, Zeitmarken und Auslastung (ohne Oberfläche, damit er sich prüfen lässt). */

export const HOUR_MS = 3_600_000;
const MINUTE_MS = 60_000;

/** Wählbare Ausschnitte in Stunden. */
export const SPANS = [6, 12, 24, 72, 168] as const;
export type SpanHours = (typeof SPANS)[number];
export const DEFAULT_SPAN: SpanHours = 24;

/** So weit reicht der Rückblick (Grenze der Schnittstelle: 30 Tage) und der Blick nach vorn. */
export const MAX_SHIFT_HOURS = 720;

/** Beim Mitlaufen steht „jetzt“ nach diesem Anteil des Ausschnitts. */
const NOW_POSITION = 0.35;

const STEPS_MIN = [15, 30, 60, 120, 180, 360, 720, 1440];
const MIN_LABEL_PX = 52;

export interface PlacedBar {
  bar: QueueTimelineBar;
  startMs: number;
  endMs: number;
}

export function followStart(nowMs: number, spanHours: number): number {
  return nowMs - spanHours * HOUR_MS * NOW_POSITION;
}

export function clampStart(startMs: number, nowMs: number, spanHours: number): number {
  const earliest = nowMs - MAX_SHIFT_HOURS * HOUR_MS;
  const latest = nowMs + (MAX_SHIFT_HOURS - spanHours) * HOUR_MS;
  return Math.min(latest, Math.max(earliest, startMs));
}

/** Wie viele Stunden Rückblick geladen werden; in Stufen, damit nicht jede Verschiebung neu lädt. */
export function historyHours(startMs: number, nowMs: number): number {
  const needed = (nowMs - startMs) / HOUR_MS;
  return [48, 168].find((step) => needed <= step) ?? MAX_SHIFT_HOURS;
}

export function placeBars(bars: QueueTimelineBar[]): PlacedBar[] {
  return bars.flatMap((bar) => {
    const startMs = bar.start ? Date.parse(bar.start) : NaN;
    if (!Number.isFinite(startMs)) return [];
    const endMs = bar.end ? Date.parse(bar.end) : startMs + (bar.duration_minutes ?? 0) * MINUTE_MS;
    return [{ bar, startMs, endMs: Math.max(startMs, endMs) }];
  });
}

export function visibleBars(bars: PlacedBar[], startMs: number, endMs: number): PlacedBar[] {
  return bars.filter((b) => b.endMs >= startMs && b.startMs < endMs);
}

/** Abstand der Uhrzeiten in Minuten: so fein, wie die Beschriftung lesbar bleibt. */
export function tickStepMinutes(spanHours: number, widthPx: number): number {
  const pxPerMinute = widthPx / (spanHours * 60);
  return STEPS_MIN.find((step) => step * pxPerMinute >= MIN_LABEL_PX) ?? 1440;
}

/** Zeitmarken auf glatten Ortszeiten (auch an Tagen mit Zeitumstellung). */
export function buildTicks(startMs: number, endMs: number, stepMinutes: number): number[] {
  const ticks: number[] = [];
  const day = new Date(startMs);
  day.setHours(0, 0, 0, 0);
  while (day.getTime() < endMs) {
    for (let minute = 0; minute < 1440; minute += stepMinutes) {
      const ms = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 0, minute).getTime();
      if (ms >= startMs && ms < endMs && ms !== ticks[ticks.length - 1]) ticks.push(ms);
    }
    day.setDate(day.getDate() + 1);
  }
  return ticks;
}

/** Die Tage im Ausschnitt, jeweils auf ihn zugeschnitten. */
export function buildDays(startMs: number, endMs: number): { startMs: number; endMs: number }[] {
  const days: { startMs: number; endMs: number }[] = [];
  const day = new Date(startMs);
  day.setHours(0, 0, 0, 0);
  while (day.getTime() < endMs) {
    const from = day.getTime();
    day.setDate(day.getDate() + 1);
    days.push({ startMs: Math.max(startMs, from), endMs: Math.min(endMs, day.getTime()) });
  }
  return days;
}

/** Druckzeit im Ausschnitt bis jetzt; Überschneidungen zählen nur einmal. */
export function printedMs(bars: PlacedBar[], startMs: number, endMs: number, nowMs: number): number {
  const until = Math.min(endMs, nowMs);
  let covered = startMs;
  let total = 0;
  for (const b of bars.filter((b) => b.bar.kind !== 'queued').sort((a, b) => a.startMs - b.startMs)) {
    const from = Math.max(covered, b.startMs);
    const to = Math.min(until, b.endMs);
    if (to > from) {
      total += to - from;
      covered = to;
    }
  }
  return total;
}

/** Auslastung in Prozent für den vergangenen Teil des Ausschnitts; null, wenn er ganz in der Zukunft liegt. */
export function utilization(bars: PlacedBar[], startMs: number, endMs: number, nowMs: number): number | null {
  const past = Math.min(endMs, nowMs) - startMs;
  if (past <= 0) return null;
  return Math.round((printedMs(bars, startMs, endMs, nowMs) / past) * 100);
}

/** Wann der Drucker nach allem Laufenden und Geplanten frei ist; null, wenn er es schon ist. */
export function freeAt(bars: PlacedBar[], nowMs: number): number | null {
  const ends = bars.filter((b) => b.bar.kind === 'active' || b.bar.kind === 'queued').map((b) => b.endMs);
  const last = Math.max(0, ...ends);
  return last > nowMs ? last : null;
}
