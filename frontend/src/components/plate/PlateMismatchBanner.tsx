import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle } from 'lucide-react';
import type { PrinterStatus } from '../../api/client';
import { LazyPlateMismatchDialog } from './LazyPlateMismatchDialog';
import { isPlateMismatch } from './plateFault';

interface PlateMismatchBannerProps {
  printerId: number;
  printerName: string;
  status: PrinterStatus | undefined;
}

/** Auf der Druckerkarte, solange der Drucker „falsche Platte“ meldet. */
export function PlateMismatchBanner({ printerId, printerName, status }: PlateMismatchBannerProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const active = !!status?.connected && !!status.hms_errors?.some(isPlateMismatch);
  if (!active && !open) return null;
  return (
    <>
      {active && (
        <div className="my-3 space-y-2 rounded-lg border border-orange-500/40 bg-orange-500/10 p-2 text-xs" role="status">
          <p className="flex items-start gap-2 text-white">
            <AlertTriangle className="h-4 w-4 flex-shrink-0 text-orange-600 dark:text-orange-400" />
            {t('plateMismatch.banner')}
          </p>
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="w-full rounded-lg bg-bambu-green px-3 py-1.5 font-medium text-white hover:bg-bambu-green-light"
          >
            {t('plateMismatch.toastAction')}
          </button>
        </div>
      )}
      {open && <LazyPlateMismatchDialog printerId={printerId} printerName={printerName} onClose={() => setOpen(false)} />}
    </>
  );
}
