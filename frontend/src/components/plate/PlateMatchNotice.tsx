import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle } from 'lucide-react';
import { api, type Printer } from '../../api/client';
import type { PlateResliceTarget } from '../../api/forkApi';
import { useAuth } from '../../contexts/AuthContext';
import { bedTypeLabel, normalizeBedType, platesDiffer } from '../../utils/bedType';
import { LazyPlateMismatchDialog } from './LazyPlateMismatchDialog';

interface PlateMatchNoticeProps {
  /** Platte, für die die Datei geslicet wurde. */
  bedType: string | null | undefined;
  printers: Printer[] | undefined;
  selectedPrinterIds: number[];
  target: PlateResliceTarget;
  onPrinted: () => void;
}

/**
 * Warnung vor dem Druck: zuletzt lag in diesem Drucker eine andere Platte. Sperrt nichts - PrintLab kennt die Platte
 * nur aus dem letzten Druck, und der Benutzer kann sie gewechselt haben.
 */
export function PlateMatchNotice({ bedType, printers, selectedPrinterIds, target, onPrinted }: PlateMatchNoticeProps) {
  const { t } = useTranslation();
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState<Printer | null>(null);
  const confirm = useMutation({
    mutationFn: (printerId: number) => api.setLoadedPlate(printerId, normalizeBedType(bedType)),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['printers'] }),
  });
  const affected = (printers ?? []).filter(
    (printer) => selectedPrinterIds.includes(printer.id) && platesDiffer(printer.loaded_bed_type, bedType),
  );
  if (affected.length === 0 && !open) return null;

  return (
    <>
      {affected.map((printer) => (
        <div
          key={printer.id}
          role="alert"
          className="rounded-lg border border-orange-500/40 bg-orange-500/10 p-3 text-sm"
        >
          <p className="flex items-start gap-2 text-white">
            <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0 text-orange-600 dark:text-orange-400" />
            <span>
              {t('plateMismatch.before', {
                printer: printer.name,
                loaded: bedTypeLabel(printer.loaded_bed_type, t),
                plate: bedTypeLabel(bedType, t),
              })}
            </span>
          </p>
          <div className="mt-2 flex flex-wrap gap-2 pl-6">
            {hasPermission('library:upload') && (
              <button
                type="button"
                onClick={() => setOpen(printer)}
                className="rounded-lg bg-bambu-green px-3 py-1.5 text-xs font-medium text-white hover:bg-bambu-green-light"
              >
                {t('plateMismatch.resliceFor', { plate: bedTypeLabel(printer.loaded_bed_type, t) })}
              </button>
            )}
            {hasPermission('printers:clear_plate') && (
              <button
                type="button"
                onClick={() => confirm.mutate(printer.id)}
                disabled={confirm.isPending}
                className="rounded-lg border border-bambu-dark-tertiary px-3 py-1.5 text-xs text-bambu-gray hover:text-white disabled:opacity-50"
              >
                {t('plateMismatch.isLoaded', { plate: bedTypeLabel(bedType, t) })}
              </button>
            )}
          </div>
        </div>
      ))}
      {open && (
        <LazyPlateMismatchDialog
          printerId={open.id}
          printerName={open.name}
          target={target}
          onClose={() => setOpen(null)}
          onPrinted={onPrinted}
        />
      )}
    </>
  );
}
