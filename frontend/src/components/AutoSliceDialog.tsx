/**
 * Auto-Slice: ein Modell (STL oder 3MF-Projekt) liegt auf einer Druckerkarte.
 *
 * Eine optionale Notiz („trägt 3 kg, steht draußen“) passt die Profile vom letzten Slicen für dieses Druckermodell über
 * den Slice-Berater an. PrintLab slict im Hintergrund und reiht den Druck mit „Start per Klick“ ein: gedruckt wird nie
 * von allein. Wer selbst einstellen will, nimmt den Slice-Dialog.
 */
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, Sparkles } from 'lucide-react';
import { Card, CardContent } from './Card';
import { Button } from './Button';
import { useFocusTrap } from '../hooks/useFocusTrap';
import { api } from '../api/client';
import { useSliceJobTracker } from '../contexts/SliceJobTrackerContext';

const MAX_NOTES = 1000;

interface AutoSliceDialogProps {
  file: File;
  printerId: number;
  printerName: string;
  onClose: () => void;
  /** Statt Auto-Slice den gewohnten Slice-Dialog öffnen. */
  onOpenSliceDialog: () => void;
}

export function AutoSliceDialog({ file, printerId, printerName, onClose, onOpenSliceDialog }: AutoSliceDialogProps) {
  const { t, i18n } = useTranslation();
  const { trackJob } = useSliceJobTracker();
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { containerRef } = useFocusTrap<HTMLDivElement>({ isOpen: true, onClose: busy ? () => {} : onClose });

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const lang = i18n.language?.toLowerCase().startsWith('de') ? 'de' : 'en';
      const job = await api.startAutoSlice(file, printerId, notes.trim(), lang);
      trackJob(job.job_id, 'libraryFile', file.name);
      onClose();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t('autoSlice.failed'));
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50" onClick={busy ? undefined : onClose}>
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="auto-slice-title"
        className="w-full max-w-md"
        onClick={(e: React.MouseEvent) => e.stopPropagation()}
      >
        <Card className="w-full">
          <CardContent className="p-6 space-y-4">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-full bg-bambu-dark text-bambu-green">
                <Sparkles className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <h3 id="auto-slice-title" className="text-lg font-semibold text-white">
                  {t('autoSlice.title', { printer: printerName })}
                </h3>
                <p className="text-xs text-bambu-gray truncate">{file.name}</p>
              </div>
            </div>
            <p className="text-sm text-bambu-gray">{t('autoSlice.intro')}</p>
            <label className="block text-sm text-white">
              {t('autoSlice.notesLabel')}
              <textarea
                className="mt-1 w-full rounded-lg bg-bambu-dark border border-bambu-dark-tertiary p-2 text-sm text-white placeholder:text-bambu-gray/70 focus:outline-none focus:border-bambu-green"
                rows={3}
                maxLength={MAX_NOTES}
                value={notes}
                disabled={busy}
                placeholder={t('autoSlice.notesPlaceholder')}
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            {error && (
              <p role="alert" className="text-sm text-red-400 whitespace-pre-line break-words">
                {error}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button onClick={start} disabled={busy} className="flex-1">
                {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
                {busy ? t('autoSlice.starting') : t('autoSlice.start')}
              </Button>
              <Button variant="secondary" onClick={onOpenSliceDialog} disabled={busy}>
                {t('autoSlice.openSliceDialog')}
              </Button>
              <Button variant="ghost" onClick={onClose} disabled={busy}>
                {t('common.cancel')}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
