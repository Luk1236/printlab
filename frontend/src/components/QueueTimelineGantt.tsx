/**
 * Zeitleiste der Warteschlange: je Drucker eine Spur mit Uhrzeiten, was war, was läuft und was kommt.
 *
 * Der Ausschnitt (6 Stunden bis 7 Tage) lässt sich verschieben (Knöpfe, Ziehen, Pfeiltasten) und läuft auf Wunsch mit
 * der Uhr mit. Alle Zeiten kommen fertig vom Server (``services/queue_timeline.py``), hier wird nur gezeichnet.
 */

import { useEffect, useRef, useState } from 'react';
import type { KeyboardEvent, PointerEvent, ReactNode } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import {
  Ban, CalendarClock, Check, ChevronLeft, ChevronRight, Clock, GanttChart, List, LocateFixed, Play, TriangleAlert, X,
} from 'lucide-react';
import { api } from '../api/client';
import type { QueueTimelineBar, QueueTimelinePrinterRow } from '../api/types_queue';
import { formatDuration, formatTimeOnly } from '../utils/date';
import type { TimeFormat } from '../utils/date';
import {
  buildDays, buildTicks, clampStart, DEFAULT_SPAN, followStart, freeAt, historyHours, HOUR_MS, placeBars, printedMs,
  SPANS, tickStepMinutes, utilization, visibleBars,
} from '../utils/queueTimeline';
import type { PlacedBar, SpanHours } from '../utils/queueTimeline';

type Kind = QueueTimelineBar['kind'];

const SPAN_KEY = 'queueTimelineSpan';
const VIEW_KEY = 'queueTimelineView';
const LABEL_COLUMN = 'w-28 sm:w-44 shrink-0';
const DRAG_THRESHOLD_PX = 5;

const KINDS: Record<Kind, { color: string; icon: typeof Check; label: string }> = {
  done: { color: '#047857', icon: Check, label: 'printers.queueTimeline.done' },
  active: { color: '#2563eb', icon: Play, label: 'printers.queueTimeline.running' },
  queued: { color: 'transparent', icon: Clock, label: 'printers.queueTimeline.planned' },
  failed: { color: '#dc2626', icon: X, label: 'printers.queueTimeline.failed' },
  cancelled: { color: '#52525b', icon: Ban, label: 'printers.queueTimeline.cancelled' },
};

function readSpan(): SpanHours {
  const saved = Number(localStorage.getItem(SPAN_KEY));
  return SPANS.find((s) => s === saved) ?? DEFAULT_SPAN;
}

function spanLabel(hours: number): string {
  const [value, unit] = hours > 24 ? [hours / 24, 'day'] : [hours, 'hour'];
  return new Intl.NumberFormat(undefined, { style: 'unit', unit, unitDisplay: 'short' }).format(value);
}

function thumbnailUrl(bar: QueueTimelineBar): string | null {
  if (!bar.has_thumbnail) return null;
  if (bar.archive_id != null) return api.getArchiveThumbnail(bar.archive_id);
  return bar.library_file_id != null ? api.getLibraryFileThumbnailUrl(bar.library_file_id) : null;
}

function barKey(lane: number, b: PlacedBar): string {
  return `${lane}:${b.bar.kind}:${b.bar.item_id ?? b.startMs}`;
}

function Swatch({ kind }: { kind: Kind }) {
  const { color, icon: Icon } = KINDS[kind];
  const planned = kind === 'queued';
  return (
    <span
      className={`inline-flex items-center justify-center w-4 h-4 rounded-sm shrink-0 ${
        planned ? 'border border-dashed border-bambu-gray text-bambu-gray' : ''
      }`}
      style={planned ? undefined : { backgroundColor: color, color: '#fff' }}
      aria-hidden
    >
      <Icon className="w-3 h-3" />
    </span>
  );
}

function Thumbnail({ bar, className }: { bar: QueueTimelineBar; className: string }) {
  // Die Bildadresse enthält einen Zeitstempel; einmal merken, sonst lädt jedes Neuzeichnen das Bild neu.
  const [url] = useState(() => thumbnailUrl(bar));
  const [broken, setBroken] = useState(false);
  if (!url || broken) return null;
  return <img src={url} alt="" draggable={false} onError={() => setBroken(true)} className={className} />;
}

export default function QueueTimelineGantt({ timeFormat = 'system' }: { timeFormat?: TimeFormat }) {
  const { t } = useTranslation();
  const [span, setSpan] = useState<SpanHours>(readSpan);
  const [listView, setListView] = useState(() => localStorage.getItem(VIEW_KEY) === 'list');
  // null = läuft mit der Uhr mit
  const [pinnedStart, setPinnedStart] = useState<number | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<{ b: PlacedBar; x: number; y: number } | null>(null);
  const [trackWidth, setTrackWidth] = useState(900);
  const axisRef = useRef<HTMLDivElement | null>(null);
  const drag = useRef<{ x: number; startMs: number; moved: boolean } | null>(null);

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 15_000);
    return () => clearInterval(timer);
  }, []);

  const startMs = pinnedStart ?? followStart(nowMs, span);
  const spanMs = span * HOUR_MS;
  const endMs = startMs + spanMs;
  const loadHours = historyHours(startMs, nowMs);

  const { data } = useQuery({
    queryKey: ['queue-timeline', loadHours],
    queryFn: () => api.getQueueTimeline(loadHours),
    refetchInterval: 30_000,
    placeholderData: keepPreviousData,
  });
  const hasLanes = !!data && data.printers.length > 0;

  useEffect(() => {
    const el = axisRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setTrackWidth(entry.contentRect.width);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasLanes, listView]);

  if (!data || !hasLanes) return null;

  const pct = (ms: number) => ((ms - startMs) / spanMs) * 100;
  const time = (ms: number) => formatTimeOnly(new Date(ms), timeFormat);
  const dayLabel = (ms: number) =>
    new Date(ms).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' });
  const sameDay = (a: number, b: number) => new Date(a).toDateString() === new Date(b).toDateString();
  const moment = (ms: number) => (sameDay(ms, nowMs) ? time(ms) : `${dayLabel(ms)}, ${time(ms)}`);
  const barName = (bar: QueueTimelineBar) =>
    bar.private ? t('printers.queueTimeline.occupied') : bar.label || t('printers.queueTimeline.unnamed');
  const barTimes = (b: PlacedBar) =>
    `${moment(b.startMs)} – ${sameDay(b.startMs, b.endMs) ? time(b.endMs) : moment(b.endMs)}`;
  const laneName = (row: QueueTimelinePrinterRow) =>
    row.printer_id === 0 ? t('queue.timeline.unassigned') : row.name;
  const remaining = (b: PlacedBar) =>
    t('printers.queueTimeline.remaining', { time: formatDuration((b.endMs - nowMs) / 1000) });

  const moveTo = (ms: number) => setPinnedStart(clampStart(ms, nowMs, span));
  const changeSpan = (next: SpanHours) => {
    localStorage.setItem(SPAN_KEY, String(next));
    // Um die Mitte herum vergrößern, damit das Betrachtete im Bild bleibt.
    if (pinnedStart != null) {
      setPinnedStart(clampStart(pinnedStart + (spanMs - next * HOUR_MS) / 2, nowMs, next));
    }
    setSpan(next);
  };
  const toggleList = (list: boolean) => {
    localStorage.setItem(VIEW_KEY, list ? 'list' : 'bars');
    setListView(list);
    setHover(null);
  };

  const onPointerDown = (e: PointerEvent) => {
    if (e.button === 0) drag.current = { x: e.clientX, startMs, moved: false };
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    if (e.buttons === 0) {
      drag.current = null;
      return;
    }
    const dx = e.clientX - d.x;
    if (!d.moved && Math.abs(dx) < DRAG_THRESHOLD_PX) return;
    if (!d.moved) {
      d.moved = true;
      setHover(null);
      e.currentTarget.setPointerCapture?.(e.pointerId);
    }
    moveTo(d.startMs - (dx / trackWidth) * spanMs);
  };
  const onPointerUp = () => {
    // Der Klick nach dem Ziehen kommt erst danach an und soll keinen Balken öffnen.
    setTimeout(() => {
      drag.current = null;
    }, 0);
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Escape') {
      setSelected(null);
      setHover(null);
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      moveTo(startMs + (e.key === 'ArrowLeft' ? -1 : 1) * (spanMs / 12));
    }
  };

  const ticks = buildTicks(startMs, endMs, tickStepMinutes(span, trackWidth));
  const days = buildDays(startMs, endMs);
  const lanes = data.printers.map((row) => {
    const bars = placeBars(row.bars);
    return { row, bars, visible: visibleBars(bars, startMs, endMs) };
  });
  const allVisible = lanes.flatMap(({ row, visible }) => visible.map((b) => ({ row, b })));
  const count = (kind: Kind) => allVisible.filter(({ b }) => b.bar.kind === kind).length;
  const printed = lanes.reduce((sum, lane) => sum + printedMs(lane.bars, startMs, endMs, nowMs), 0);
  const detail = lanes.flatMap(({ row, bars }) => bars.map((b) => ({ row, b }))).find(
    ({ row, b }) => barKey(row.printer_id, b) === selected,
  );
  const nowPct = pct(nowMs);
  // Das Schild an der Jetzt-Linie steht mittig darüber; Uhrzeiten darunter wären nur halb zu lesen.
  const underNowLabel = (ms: number) => {
    const gapPx = ((nowPct - pct(ms)) / 100) * trackWidth;
    return gapPx > -28 && gapPx < 60;
  };

  const facts = (b: PlacedBar): [string, ReactNode][] => {
    const { bar } = b;
    const rows: [string, ReactNode][] = [
      [t('printers.queueTimeline.time'), barTimes(b)],
      [t('printers.queueTimeline.duration'), formatDuration((b.endMs - b.startMs) / 1000)],
    ];
    if (bar.kind === 'active') {
      rows.push([
        t('printers.queueTimeline.running'),
        `${bar.progress != null ? `${Math.round(bar.progress)} % · ` : ''}${remaining(b)}`,
      ]);
    }
    if (bar.filament_type || bar.filament_grams) {
      const grams = bar.filament_grams ? `${Math.round(bar.filament_grams * 10) / 10} g` : null;
      rows.push([t('printers.queueTimeline.filament'), [bar.filament_type, grams].filter(Boolean).join(' · ')]);
    }
    if (bar.stopped_reason) rows.push([t('printers.queueTimeline.reason'), bar.stopped_reason]);
    return rows;
  };

  const factList = (b: PlacedBar) => (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
      {facts(b).map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-bambu-gray">{name}</dt>
          <dd className="text-white tabular-nums break-words min-w-0">{value}</dd>
        </div>
      ))}
    </dl>
  );

  const toolButton = 'p-1.5 rounded text-bambu-gray hover:text-white hover:bg-bambu-dark-tertiary';

  return (
    <section
      className="rounded-lg border border-bambu-dark-tertiary bg-bambu-dark-secondary p-4 mb-4"
      aria-label={t('printers.queueTimeline.title')}
      data-testid="queue-timeline"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-2">
        <div className="flex items-center gap-2 mr-auto">
          <CalendarClock className="w-4 h-4 text-bambu-green" />
          <h2 className="text-sm font-semibold text-white uppercase tracking-wide">{t('printers.queueTimeline.title')}</h2>
        </div>

        <div className="flex items-center gap-1">
          <button type="button" className={toolButton} aria-label={t('printers.queueTimeline.back')}
            title={t('printers.queueTimeline.back')} onClick={() => moveTo(startMs - spanMs / 2)}>
            <ChevronLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            aria-pressed={pinnedStart == null}
            title={t('printers.queueTimeline.followHint')}
            onClick={() => setPinnedStart(pinnedStart == null ? startMs : null)}
            className={`flex items-center gap-1 px-2 py-1 rounded text-xs ${
              pinnedStart == null
                ? 'bg-bambu-green/20 text-bambu-green'
                : 'text-bambu-gray hover:text-white hover:bg-bambu-dark-tertiary'
            }`}
          >
            <LocateFixed className="w-3.5 h-3.5" />
            {t('printers.queueTimeline.now')}
          </button>
          <button type="button" className={toolButton} aria-label={t('printers.queueTimeline.forward')}
            title={t('printers.queueTimeline.forward')} onClick={() => moveTo(startMs + spanMs / 2)}>
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>

        <div className="flex rounded border border-bambu-dark-tertiary overflow-hidden" role="group"
          aria-label={t('printers.queueTimeline.range')}>
          {SPANS.map((hours) => (
            <button
              key={hours}
              type="button"
              aria-pressed={span === hours}
              onClick={() => changeSpan(hours)}
              className={`px-2 py-1 text-xs whitespace-nowrap ${
                span === hours ? 'bg-bambu-dark-tertiary text-white' : 'text-bambu-gray hover:text-white'
              }`}
            >
              {spanLabel(hours)}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1">
          <button type="button" aria-pressed={!listView} title={t('printers.queueTimeline.viewBars')}
            aria-label={t('printers.queueTimeline.viewBars')} onClick={() => toggleList(false)}
            className={`${toolButton} ${listView ? '' : 'bg-bambu-dark-tertiary text-white'}`}>
            <GanttChart className="w-4 h-4" />
          </button>
          <button type="button" aria-pressed={listView} title={t('printers.queueTimeline.viewList')}
            aria-label={t('printers.queueTimeline.viewList')} onClick={() => toggleList(true)}
            className={`${toolButton} ${listView ? 'bg-bambu-dark-tertiary text-white' : ''}`}>
            <List className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mb-3 text-xs text-bambu-gray">
        {(Object.keys(KINDS) as Kind[]).map((kind) => (
          <span key={kind} className="flex items-center gap-1.5">
            <Swatch kind={kind} />
            {t(KINDS[kind].label)}
            <span className="text-white tabular-nums">{count(kind)}</span>
          </span>
        ))}
        <span className="sm:ml-auto tabular-nums" data-testid="timeline-printed">
          {t('printers.queueTimeline.printed', { time: formatDuration(printed / 1000) })}
        </span>
      </div>

      {listView ? (
        <div className="overflow-x-auto max-h-96 overflow-y-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-bambu-gray">
              <tr>
                {['status', 'time', 'print', 'printer', 'duration'].map((column) => (
                  <th key={column} className="font-medium py-1.5 pr-4 whitespace-nowrap">
                    {t(`printers.queueTimeline.${column}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...allVisible].sort((a, b) => b.b.startMs - a.b.startMs).map(({ row, b }) => (
                <tr key={barKey(row.printer_id, b)} className="border-t border-bambu-dark-tertiary text-white">
                  <td className="py-1.5 pr-4 whitespace-nowrap">
                    <span className="flex items-center gap-1.5">
                      <Swatch kind={b.bar.kind} />
                      {t(KINDS[b.bar.kind].label)}
                    </span>
                  </td>
                  <td className="py-1.5 pr-4 whitespace-nowrap tabular-nums">{barTimes(b)}</td>
                  <td className="py-1.5 pr-4 min-w-40 break-words">
                    {b.bar.archive_id != null ? (
                      <Link to={`/archives?highlight=${b.bar.archive_id}`} className="hover:text-bambu-green">
                        {barName(b.bar)}
                      </Link>
                    ) : (
                      barName(b.bar)
                    )}
                    {b.bar.stopped_reason && <span className="block text-bambu-gray">{b.bar.stopped_reason}</span>}
                  </td>
                  <td className="py-1.5 pr-4 whitespace-nowrap">{laneName(row)}</td>
                  <td className="py-1.5 whitespace-nowrap tabular-nums">
                    {formatDuration((b.endMs - b.startMs) / 1000)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div
          className="relative select-none cursor-grab active:cursor-grabbing"
          style={{ touchAction: 'pan-y' }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onKeyDown={onKeyDown}
        >
          {/* Tage und Uhrzeiten */}
          <div className="flex text-[11px] text-bambu-gray">
            <div className={LABEL_COLUMN} />
            <div ref={axisRef} className="relative flex-1 h-10 overflow-hidden border-b border-bambu-dark-tertiary">
              {days.map((day) => (
                <div
                  key={day.startMs}
                  className="absolute top-0 h-5 pl-1 truncate font-medium text-white border-l border-bambu-gray/50"
                  style={{ left: `${pct(day.startMs)}%`, width: `${pct(day.endMs) - pct(day.startMs)}%` }}
                >
                  {dayLabel(day.startMs)}
                </div>
              ))}
              {ticks.map((ms) => (
                <div key={ms} className="absolute top-5 h-5 pl-1 border-l border-bambu-dark-tertiary whitespace-nowrap tabular-nums"
                  style={{ left: `${pct(ms)}%` }}>
                  {underNowLabel(ms) ? null : time(ms)}
                </div>
              ))}
            </div>
          </div>

          {lanes.map(({ row, bars, visible }) => {
            const used = utilization(bars, startMs, endMs, nowMs);
            const free = freeAt(bars, nowMs);
            return (
              <div key={row.printer_id} className="border-b border-bambu-dark-tertiary last:border-b-0">
                <div className="flex">
                  <div className={`${LABEL_COLUMN} py-2 pr-3 min-w-0`}>
                    <div className="text-xs text-white font-medium truncate" title={laneName(row)}>{laneName(row)}</div>
                    {row.location && <div className="text-[11px] text-bambu-gray truncate">{row.location}</div>}
                    {row.printer_id !== 0 && (
                      <div className="text-[11px] text-bambu-gray tabular-nums">
                        <div>
                          {free
                            ? t('printers.queueTimeline.freeAt', { time: moment(free) })
                            : t('printers.queueTimeline.free')}
                        </div>
                        {used != null && <div>{t('printers.queueTimeline.utilization', { percent: used })}</div>}
                      </div>
                    )}
                    {row.queue_depth > 0 && (
                      <div className="text-[11px] text-bambu-gray">
                        {t('printers.queueTimeline.depth', { count: row.queue_depth })}
                      </div>
                    )}
                  </div>
                  <div className="relative flex-1 min-h-16 overflow-hidden bg-black/10">
                    {ticks.map((ms) => (
                      <div key={ms} className="absolute inset-y-0 border-l border-bambu-dark-tertiary/60"
                        style={{ left: `${pct(ms)}%` }} />
                    ))}
                    {visible.length === 0 && (
                      <div className="absolute inset-0 flex items-center justify-center text-[11px] text-bambu-gray">
                        {t('printers.queueTimeline.noBars')}
                      </div>
                    )}
                    {visible.map((b) => {
                      const key = barKey(row.printer_id, b);
                      const { bar } = b;
                      const { color, icon: Icon } = KINDS[bar.kind];
                      const planned = bar.kind === 'queued';
                      // Nur der sichtbare Teil wird gezeichnet, so bleibt der Name auch bei angeschnittenen Balken lesbar.
                      const left = Math.max(0, pct(b.startMs));
                      const width = Math.min(100, pct(b.endMs)) - left;
                      const px = (width / 100) * trackWidth;
                      return (
                        <button
                          key={key}
                          type="button"
                          aria-label={`${barName(bar)}, ${t(KINDS[bar.kind].label)}, ${barTimes(b)}`}
                          aria-expanded={selected === key}
                          onClick={() => {
                            if (!drag.current?.moved) setSelected(selected === key ? null : key);
                          }}
                          onPointerMove={(e) => {
                            if (e.pointerType === 'mouse' && e.buttons === 0) setHover({ b, x: e.clientX, y: e.clientY });
                          }}
                          onPointerLeave={() => setHover(null)}
                          className={`absolute top-2 h-12 rounded overflow-hidden flex items-center gap-1.5 text-left hover:brightness-110 focus-visible:z-10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-bambu-green ${
                            planned ? 'border border-dashed border-bambu-gray bg-bambu-dark-tertiary/60' : ''
                          } ${selected === key ? 'z-10 ring-2 ring-bambu-green' : ''} ${px >= 24 ? 'px-1.5' : ''}`}
                          // 2 px schmaler, damit aufeinanderfolgende Drucke getrennt zu sehen sind
                          style={{
                            left: `${left}%`,
                            width: `max(4px, calc(${width}% - 2px))`,
                            ...(planned ? {} : { backgroundColor: color, color: '#fff' }),
                          }}
                        >
                          {bar.kind === 'active' && b.endMs > b.startMs && (
                            <span
                              className="absolute inset-y-0 right-0 bg-black/35"
                              style={{ left: `${Math.min(100, Math.max(0, ((nowPct - left) / width) * 100))}%` }}
                              aria-hidden
                            />
                          )}
                          {px >= 110 && (
                            <Thumbnail bar={bar} className="relative w-9 h-9 rounded object-cover bg-black/30 shrink-0" />
                          )}
                          {px >= 24 && px < 60 && <Icon className="relative w-3.5 h-3.5 shrink-0" aria-hidden />}
                          {px >= 60 && (
                            <span className={`relative min-w-0 ${planned ? 'text-white' : ''}`}>
                              <span className="flex items-center gap-1 text-xs font-medium">
                                <Icon className="w-3 h-3 shrink-0" aria-hidden />
                                <span className="truncate">{barName(bar)}</span>
                              </span>
                              <span className="block truncate text-[11px] tabular-nums opacity-90">
                                {bar.kind === 'active'
                                  ? `${bar.progress != null ? `${Math.round(bar.progress)} % · ` : ''}${remaining(b)}`
                                  : `${time(b.startMs)}–${time(b.endMs)} · ${formatDuration((b.endMs - b.startMs) / 1000)}`}
                              </span>
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
                {(row.blockers.length > 0 || row.unplanned.length > 0) && (
                  <ul className="pb-2 space-y-0.5 text-[11px] text-bambu-gray">
                    {row.blockers.map((reason, index) => (
                      <li key={`${index}-${reason}`} className="flex items-start gap-1.5">
                        <TriangleAlert className="w-3.5 h-3.5 shrink-0 text-amber-500" aria-hidden />
                        {reason}
                      </li>
                    ))}
                    {row.unplanned.map((entry) => (
                      <li key={entry.item_id} className="flex items-start gap-1.5">
                        <Clock className="w-3.5 h-3.5 shrink-0" aria-hidden />
                        <span>
                          <span className="text-white">
                            {entry.private ? t('printers.queueTimeline.occupied') : entry.label}
                          </span>
                          {' – '}
                          {t(`printers.queueTimeline.unplanned.${entry.reason}`)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            );
          })}

          {/* Jetzt-Linie über alle Spuren */}
          {nowPct >= 0 && nowPct <= 100 && (
            <div className="absolute inset-0 top-5 flex pointer-events-none z-20" data-testid="timeline-now">
              <div className={LABEL_COLUMN} />
              <div className="relative flex-1">
                <div className="absolute inset-y-0 w-0.5 -ml-px bg-red-500" style={{ left: `${nowPct}%` }}>
                  <span
                    className="absolute top-0 left-1/2 -translate-x-1/2 px-1.5 py-0.5 rounded bg-red-600 text-[11px] leading-none tabular-nums whitespace-nowrap"
                    style={{ color: '#fff' }}
                  >
                    {time(nowMs)}
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {detail && !listView && (
        <div className="mt-3 flex items-start gap-3 rounded border border-bambu-dark-tertiary bg-bambu-dark p-3"
          data-testid="timeline-detail">
          <Thumbnail key={selected} bar={detail.b.bar} className="w-20 h-20 rounded object-cover bg-black/30 shrink-0" />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-1.5 text-sm text-white font-medium">
              <Swatch kind={detail.b.bar.kind} />
              <span className="break-words min-w-0">{barName(detail.b.bar)}</span>
            </div>
            {factList(detail.b)}
            {detail.b.bar.archive_id != null && (
              <Link to={`/archives?highlight=${detail.b.bar.archive_id}`}
                className="inline-block mt-2 text-xs text-bambu-green hover:underline">
                {t('printers.queueTimeline.openArchive')}
              </Link>
            )}
          </div>
          <button type="button" className={toolButton} aria-label={t('common.close')} onClick={() => setSelected(null)}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {hover && (
        <div
          role="tooltip"
          className="fixed z-50 w-72 pointer-events-none rounded border border-bambu-dark-tertiary bg-bambu-dark p-2.5 shadow-lg"
          style={{
            left: Math.max(8, Math.min(hover.x + 14, window.innerWidth - 300)),
            ...(hover.y > window.innerHeight - 200
              ? { bottom: window.innerHeight - hover.y + 14 }
              : { top: hover.y + 14 }),
          }}
        >
          <div className="flex items-center gap-2 mb-1 text-xs text-white font-medium">
            <Swatch kind={hover.b.bar.kind} />
            <span className="break-words min-w-0">{barName(hover.b.bar)}</span>
          </div>
          {factList(hover.b)}
        </div>
      )}
    </section>
  );
}
