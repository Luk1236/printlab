import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQueryClient } from '@tanstack/react-query';
import { api, type Printer, type PrinterStatus } from '../../api/client';
import { useToast } from '../../contexts/ToastContext';
import { LazyPlateMismatchDialog } from './LazyPlateMismatchDialog';
import { isPlateMismatch } from './plateFault';

/** Lange genug, um vom Drucker zurück an den Bildschirm zu kommen. */
const TOAST_MS = 60_000;

/**
 * Meldet auf jeder Seite, sobald ein Drucker die falsche Druckplatte erkennt, und öffnet von dort das Menü zum
 * Neu-Slicen. Liest den Status mit, den die WebSocket-Verbindung ohnehin ablegt.
 */
export function PlateMismatchWatcher() {
  const { t } = useTranslation();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const reported = useRef(new Set<number>());
  const [open, setOpen] = useState<{ id: number; name: string } | null>(null);

  useEffect(() => {
    const check = (queryKey: readonly unknown[], status: PrinterStatus | undefined) => {
      const id = queryKey[1];
      if (queryKey[0] !== 'printerStatus' || typeof id !== 'number' || !status) return;
      // Ohne Verbindung ist der Status alt: weder neu melden noch als behoben abhaken.
      if (status.connected === false) return;
      if (!status.hms_errors?.some(isPlateMismatch)) {
        reported.current.delete(id);
        return;
      }
      if (reported.current.has(id)) return;
      reported.current.add(id);
      void (async () => {
        let name = status.name;
        if (!name) {
          const printers = await queryClient
            .ensureQueryData<Printer[]>({ queryKey: ['printers'], queryFn: api.getPrinters })
            .catch(() => []);
          name = printers.find((printer) => printer.id === id)?.name ?? `#${id}`;
        }
        showToast(t('plateMismatch.toast', { printer: name }), 'warning', {
          action: { label: t('plateMismatch.toastAction'), onClick: () => setOpen({ id, name }) },
          durationMs: TOAST_MS,
        });
      })();
    };
    const cache = queryClient.getQueryCache();
    cache.findAll({ queryKey: ['printerStatus'] }).forEach((query) => check(query.queryKey, query.state.data as PrinterStatus));
    return cache.subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'success') {
        check(event.query.queryKey, event.query.state.data as PrinterStatus);
      }
    });
  }, [queryClient, showToast, t]);

  return open ? <LazyPlateMismatchDialog printerId={open.id} printerName={open.name} onClose={() => setOpen(null)} /> : null;
}
