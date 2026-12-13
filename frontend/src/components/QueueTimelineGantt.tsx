/**
 * Queue-Gantt: die ganze Farm als Zeitbalken (SimplyPrint-„Queue-timeline“-Idee).
 *
 * Lanes = Drucker (plus „Zuweisen offen“ für Modell-gebundene Aufträge).
 * Balken je Lane:
 *   - done/failed  — der Log-Rückblick (tatsächliche Spannen)
 *   - active       — der laufende Auftrag, Balken bis zum geschätzten Ende
 *   - queued       — die gestapelte Vorschau (Schätzdauer), ab „Zeiger“
 * Das Zeitfenster: `windowHours` zurück plus `forwardHours` voraus; der
 * Zeiger startet bei „jetzt“ bzw. beim geschätzten Ende des Laufenden.
 * Blocker (waiting_reason an gebundenen Zeilen) stehen unter der Lane.
 * Zeitskala in Prozent eines Gesamt-Spannweiten-Divs — keine Grafik-Lib.
 */

import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link2, CalendarClock } from 'lucide-react';
import { api } from '../api/client';

const WINDOW_HOURS = 6;
const FORWARD_HOURS = 18;

const HUE: Record<string, string> = {
  done: 'bg-emerald-600',
  failed: 'bg-red-600',
  active: 'bg-amber-500',
  queued: 'bg-zinc-500/60 border border-zinc-400/40 border-dashed',
};

function parseIso(text: string | null): number | null {
  if (!text) return null;
  const ms = Date.parse(text);
  return Number.isFinite(ms) ? ms : null;
}

export default function QueueTimelineGantt() {
  const { t } = useTranslation();
  const { data } = useQuery({
    queryKey: ['queue-timeline'],
    queryFn: () => api.getQueueTimeline(WINDOW_HOURS),
    refetchInterval: 30_000,
  });

  if (!data || data.printers.length === 0) return null;

  const nowMs = Date.parse(data.now) || Date.now();
  const t0 = nowMs - WINDOW_HOURS * 3_600_000;
  const total = (WINDOW_HOURS + FORWARD_HOURS) * 3_600_000;
  const pct = (ms: number) => Math.min(100, Math.max(0, ((ms - t0) / total) * 100));
  const nowPct = pct(nowMs);

  return (
    <div className="rounded-lg border border-bambu-dark-tertiary bg-bambu-dark-secondary p-4 mb-4">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 mb-3">
        <div className="flex items-center gap-2">
          <CalendarClock className="w-4 h-4 text-bambu-green" />
          <h2 className="text-sm font-semibold text-white uppercase tracking-wide">
            {t('queueTimeline.title', 'Timeline')}
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-bambu-gray">
          <span className="flex items-center gap-1">
            <span className="w-3 h-2.5 rounded-sm bg-emerald-600 inline-block" />
            {t('queueTimeline.done', 'Done')}
          </span>
          <span className="flex items-center gap-1">
            <span className="w-3 h-2.5 rounded-sm bg-amber-500 inline-block" />
            {t('queueTimeline.running', 'Running')}
          </span>
          <span className="flex items-center gap-1">
            <span className="w-3 h-2.5 rounded-sm bg-zinc-500/60 border border-zinc-400/40 inline-block" />
            {t('queueTimeline.planned', 'Planned')}
          </span>
          <span className="flex items-center gap-1">
            <span className="w-px h-3 bg-white/60 inline-block" />
            {t('queueTimeline.now', 'Now')}
          </span>
        </div>
      </div>

      <div className="relative">
        {/* Jetzt-Linie über alle Lanes */}
        <div
          className="absolute top-0 bottom-0 w-px bg-white/50 z-10"
          style={{ left: `${nowPct}%` }}
          title={t('queueTimeline.now', 'Now')}
        />
        {data.printers.map((row) => {
          // Zeiger: laufendes Ende (oder jetzt), dann stapelt die Queue.
          const active = row.bars.find((b) => b.kind === 'active');
          const activeStartMs = parseIso(active?.start ?? null) ?? nowMs;
          const activeDurMs = (active?.duration_minutes ?? 0) * 60_000;
          let cursor = Math.max(nowMs, activeStartMs + activeDurMs);
          return (
            <div key={row.printer_id} className="mb-4 last:mb-0">
              <div className="flex items-center gap-2 mb-1">
                <span className="text-xs text-white font-medium">{row.name}</span>
                {row.location && <span className="text-[11px] text-bambu-gray">{row.location}</span>}
                {row.queue_depth > 0 && (
                  <span className="text-[11px] text-bambu-gray flex items-center gap-1">
                    <Link2 className="w-3 h-3" />
                    {t('queueTimeline.depth', {
                      count: row.queue_depth,
                    })}
                  </span>
                )}
              </div>
              <div className="relative h-5 rounded bg-black/30 overflow-hidden">
                {row.bars.map((bar, index) => {
                  const startMs = bar.kind === 'queued' ? cursor : (parseIso(bar.start ?? null) ?? nowMs);
                  const durMs = (bar.duration_minutes ?? 60) * 60_000;
                  const left = bar.kind === 'queued' ? pct(startMs) : pct(startMs);
                  const barPct = pct(startMs + durMs) - left;
                  if (bar.kind === 'queued') cursor = startMs + durMs;
                  const tooltip = `${bar.label} — ${
                    bar.duration_minutes != null ? `${bar.duration_minutes} min` : t('queueTimeline.estMissing', 'duration unknown')
                  }${bar.stopped_reason ? ` (${bar.stopped_reason})` : ''}`;
                  return (
                    <div
                      key={`${bar.kind}-${bar.item_id ?? index}`}
                      title={tooltip}
                      className={`absolute top-0.5 bottom-0.5 rounded-sm ${HUE[bar.kind] ?? HUE.queued} ${
                        bar.kind === 'queued' ? 'opacity-90' : ''
                      }`}
                      style={{ left: `${left}%`, width: `${Math.max(barPct, 0.6)}%` }}
                    />
                  );
                })}
              </div>
              {row.blockers.length > 0 && (
                <ul className="mt-1 space-y-0.5">
                  {row.blockers.slice(0, 3).map((reason) => (
                    <li key={reason} className="text-[11px] text-amber-400 truncate" title={reason}>
                      ⏸ {reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
