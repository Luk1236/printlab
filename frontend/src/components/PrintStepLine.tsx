import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { createPortal } from 'react-dom';
import { AlertTriangle, ChevronRight, Loader2, X } from 'lucide-react';
import { api, type PrinterStatus } from '../api/client';
import { useFocusTrap } from '../hooks/useFocusTrap';
import { formatDuration } from '../utils/date';
import { currentStep, isSlowStep, statusLabel, stepLabel } from '../utils/printSteps';

const TICK_MS = 10_000;
const HISTORY_REFRESH_MS = 5_000;

function formatStepTime(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds));
  return whole < 60 ? `${whole}s` : formatDuration(whole);
}

interface PrintStepLineProps {
  printerId: number;
  printerName: string;
  status: PrinterStatus;
}

/** Was der Drucker gerade macht und seit wann; ein Klick zeigt den Verlauf seit dem Druckstart. */
export function PrintStepLine({ printerId, printerName, status }: PrintStepLineProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(() => Date.now() / 1000);
  const step = currentStep(status);
  // „Drucken“ beginnt nach jedem Filamentwechsel neu, die Dauer sagt dort nichts.
  const since = step && step !== '0' ? (status.step_since ?? null) : null;

  useEffect(() => {
    if (since === null) return;
    setNow(Date.now() / 1000);
    const timer = window.setInterval(() => setNow(Date.now() / 1000), TICK_MS);
    return () => window.clearInterval(timer);
  }, [since]);

  const seconds = since === null ? 0 : now - since;
  const slow = since !== null && isSlowStep(step, seconds);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        title={`${statusLabel(status, t)} – ${slow ? t('printSteps.slowHint') : t('printSteps.open')}`}
        aria-label={[statusLabel(status, t), slow ? t('printSteps.slowHint') : null, t('printSteps.open')].filter(Boolean).join(', ')}
        className="group flex min-w-0 items-center gap-1 text-left text-sm text-bambu-gray hover:text-white"
      >
        {slow && <AlertTriangle className="h-3.5 w-3.5 flex-shrink-0 text-orange-600 dark:text-orange-400" />}
        <span className="line-clamp-2 max-[520px]:line-clamp-4 leading-tight">{statusLabel(status, t)}</span>
        {since !== null && <span className="flex-shrink-0 text-xs">{formatStepTime(seconds)}</span>}
        <ChevronRight className="h-3.5 w-3.5 flex-shrink-0 opacity-50 group-hover:opacity-100" />
      </button>
      {open && (
        <PrintStepHistoryDialog printerId={printerId} printerName={printerName} status={status} onClose={() => setOpen(false)} />
      )}
    </>
  );
}

function PrintStepHistoryDialog({ printerId, printerName, status, onClose }: PrintStepLineProps & { onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const { containerRef } = useFocusTrap<HTMLDivElement>({ isOpen: true, onClose });
  const { data, isLoading, isError, dataUpdatedAt } = useQuery({
    queryKey: ['printSteps', printerId],
    queryFn: () => api.getPrintSteps(printerId),
    refetchInterval: HISTORY_REFRESH_MS,
  });
  const now = dataUpdatedAt / 1000;
  const clock = (at: number) =>
    new Date(at * 1000).toLocaleTimeString(i18n.language, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const totals = [...(data?.totals ?? [])].sort((a, b) => b.seconds - a.seconds);
  const currentSeconds = data?.current ? Math.max(0, now - data.current.started_at) : 0;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={(event) => { event.stopPropagation(); onClose(); }}>
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="print-steps-title"
        onClick={(event) => event.stopPropagation()}
        className="flex max-h-[85vh] w-full max-w-md flex-col rounded-lg bg-bambu-dark-secondary shadow-xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-bambu-dark-tertiary p-4">
          <div className="min-w-0">
            <h2 id="print-steps-title" className="text-lg font-semibold text-white">
              {t('printSteps.title', { printer: printerName })}
            </h2>
            {data?.name && <p className="truncate text-sm text-bambu-gray">{data.name}</p>}
          </div>
          <button type="button" onClick={onClose} aria-label={t('common.close')} className="rounded-lg p-1 hover:bg-bambu-dark-tertiary">
            <X className="h-5 w-5 text-bambu-gray" />
          </button>
        </div>
        <div className="flex-1 space-y-4 overflow-y-auto p-4 text-sm">
          {isLoading && <Loader2 className="h-4 w-4 animate-spin text-bambu-gray" />}
          {isError && <p className="text-red-600 dark:text-red-400">{t('printSteps.failed')}</p>}
          <div className="rounded-lg bg-bambu-dark p-3">
            <p className="text-xs text-bambu-gray">{t('printSteps.now')}</p>
            <p className="flex justify-between gap-3 text-white">
              <span>{statusLabel(status, t)}</span>
              {data?.current && <span className="flex-shrink-0">{formatStepTime(currentSeconds)}</span>}
            </p>
            {data?.current && isSlowStep(data.current.step, currentSeconds) && (
              <p className="mt-1 text-xs text-orange-700 dark:text-orange-400">{t('printSteps.slowHint')}</p>
            )}
          </div>
          {data && data.steps.length === 0 && <p className="text-bambu-gray">{t('printSteps.empty')}</p>}
          {data && data.steps.length > 0 && (
            <section>
              <h3 className="mb-1 text-xs text-bambu-gray">{t('printSteps.history')}</h3>
              <ol className="divide-y divide-bambu-dark-tertiary">
                {[...data.steps].reverse().map((entry, index) => (
                  <li key={`${entry.started_at}-${index}`} className="flex gap-3 py-1.5">
                    <span className="flex-shrink-0 tabular-nums text-bambu-gray">{clock(entry.started_at)}</span>
                    <span className="min-w-0 flex-1 text-white">{stepLabel(entry.step, t)}</span>
                    <span className="flex-shrink-0 tabular-nums text-bambu-gray">{formatStepTime(entry.seconds)}</span>
                  </li>
                ))}
              </ol>
            </section>
          )}
          {totals.some((entry) => entry.count > 1) && (
            <section>
              <h3 className="mb-1 text-xs text-bambu-gray">{t('printSteps.totals')}</h3>
              <ul>
                {totals.map((entry) => (
                  <li key={entry.step} className="flex gap-3 py-1">
                    <span className="min-w-0 flex-1 text-white">{stepLabel(entry.step, t)}</span>
                    <span className="flex-shrink-0 tabular-nums text-bambu-gray">{entry.count}×</span>
                    <span className="w-16 flex-shrink-0 text-right tabular-nums text-bambu-gray">{formatStepTime(entry.seconds)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
