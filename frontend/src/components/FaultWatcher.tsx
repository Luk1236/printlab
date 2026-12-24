import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQueryClient } from '@tanstack/react-query';
import { api, type Printer, type PrinterStatus } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { getAmsLabel } from '../utils/amsHelpers';
import { faultsToPrompt } from '../utils/faultRules';

const Modal = lazy(() => import('./HMSErrorModal').then((module) => ({ default: module.HMSErrorModal })));

const STORAGE_KEY = 'printlab:seenFaults';

type Seen = Record<string, string[]>;

function loadSeen(): Seen {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? '{}');
    return value && typeof value === 'object' ? (value as Seen) : {};
  } catch {
    return {};
  }
}

function saveSeen(seen: Seen) {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(seen));
  } catch {
    // Ohne Speicher erscheint das Fenster nach dem Neuladen noch einmal.
  }
}

const promptCodes = (status: PrinterStatus) =>
  faultsToPrompt(status.hms_errors ?? [], status.state).map((error) => error.full_code || `${error.attr}-${error.code}`);

/**
 * Öffnet das Fehlerfenster auf jeder Seite, sobald ein Drucker eine neue Störung meldet, so wie der Druckerbildschirm.
 * Jede Störung kommt einmal; verschwindet sie und tritt wieder auf, kommt sie erneut. Liest den Status mit, den die
 * WebSocket-Verbindung ohnehin ablegt.
 */
export function FaultWatcher() {
  const { t } = useTranslation();
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const seen = useRef<Seen>(loadSeen());
  const [pending, setPending] = useState<ReadonlyMap<number, PrinterStatus>>(new Map());
  const [names, setNames] = useState<Record<number, string>>({});
  const allowed = hasPermission('printers:control');

  useEffect(() => {
    if (!allowed) return;
    const check = (queryKey: readonly unknown[], status: PrinterStatus | undefined) => {
      const id = queryKey[1];
      if (queryKey[0] !== 'printerStatus' || typeof id !== 'number' || !status) return;
      // Ohne Verbindung ist der Status alt: weder neu melden noch als behoben abhaken.
      if (status.connected === false) return;
      const codes = promptCodes(status);
      const before = seen.current[id] ?? [];
      const known = before.filter((code) => codes.includes(code));
      if (known.length !== before.length) {
        seen.current = { ...seen.current, [id]: known };
        saveSeen(seen.current);
      }
      const isNew = codes.some((code) => !known.includes(code));
      setPending((current) => {
        if (!isNew && !current.has(id)) return current;
        const next = new Map(current);
        if (isNew) next.set(id, status);
        else next.delete(id);
        return next;
      });
    };
    const cache = queryClient.getQueryCache();
    cache.findAll({ queryKey: ['printerStatus'] }).forEach((query) => check(query.queryKey, query.state.data as PrinterStatus));
    return cache.subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'success') {
        check(event.query.queryKey, event.query.state.data as PrinterStatus);
      }
    });
  }, [allowed, queryClient]);

  const [id, status] = pending.entries().next().value ?? [null, null];
  const nameKnown = id === null || !!status?.name || !!names[id];
  useEffect(() => {
    if (id === null || nameKnown) return;
    void queryClient
      .ensureQueryData<Printer[]>({ queryKey: ['printers'], queryFn: api.getPrinters })
      .catch((): Printer[] => [])
      .then((printers) => {
        setNames((current) => ({ ...current, [id]: printers.find((printer) => printer.id === id)?.name ?? `#${id}` }));
      });
  }, [id, nameKnown, queryClient]);

  const close = useCallback(() => {
    if (id === null || !status) return;
    seen.current = { ...seen.current, [id]: promptCodes(status) };
    saveSeen(seen.current);
    setPending((current) => {
      const next = new Map(current);
      next.delete(id);
      return next;
    });
  }, [id, status]);

  if (!allowed || id === null || !status) return null;

  const slotLabel = (tray: number | null | undefined): string | null => {
    if (tray === null || tray === undefined) return null;
    if (tray === 254) return t('printers.expectedSlot.external');
    if (tray >= 128 && tray <= 135) return getAmsLabel(tray, 1);
    return t('printers.expectedSlot.label', { ams: getAmsLabel(Math.floor(tray / 4), 4), slot: (tray % 4) + 1 });
  };

  return (
    <Suspense fallback={null}>
      <Modal
        key={id}
        printerId={id}
        printerName={status.name || names[id] || `#${id}`}
        errors={status.hms_errors ?? []}
        state={status.state}
        onClose={close}
        hasPermission={hasPermission}
        runoutGuidance={
          status.state === 'PAUSE'
            ? { expectedSlotLabel: slotLabel(status.expected_tray), ranOutSlotLabel: slotLabel(status.previous_tray) }
            : null
        }
      />
    </Suspense>
  );
}
