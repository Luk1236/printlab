import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Loader2, X } from 'lucide-react';
import { api } from '../../api/client';
import type { PlateResliceTarget } from '../../api/forkApi';
import type { SliceJobState } from '../../api/types_slicer';
import { useAuth } from '../../contexts/AuthContext';
import { useSliceJobTracker } from '../../contexts/SliceJobTrackerContext';
import { useToast } from '../../contexts/ToastContext';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { BED_TYPE_OPTIONS, bedTypeLabel, getBedTypeInfo, normalizeBedType, platesDiffer } from '../../utils/bedType';
import { formatDuration } from '../../utils/date';
import { Button } from '../Button';
import { PrintModal } from '../PrintModal';
import { SliceModal } from '../SliceModal';

interface PlateMismatchDialogProps {
  printerId: number;
  printerName: string;
  /** Ohne Ziel geht es um den Druck, der auf dem Drucker gerade steht. */
  target?: PlateResliceTarget;
  onClose: () => void;
  /** Wird gerufen, wenn der neue Druck angelegt ist (schließt z. B. den Druckdialog darunter). */
  onPrinted?: () => void;
}

interface ResliceJob {
  id: number;
  kind: 'libraryFile' | 'archive';
  name: string;
  plate: string;
}

const POLL_MS = 1500;

/** Platte passt nicht zur Datei: eingelegte Platte wählen, mit denselben Einstellungen neu slicen, neu starten. */
export function PlateMismatchDialog({ printerId, printerName, target, onClose, onPrinted }: PlateMismatchDialogProps) {
  const { t } = useTranslation();
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const { trackJob } = useSliceJobTracker();
  const queryClient = useQueryClient();
  const [picked, setPicked] = useState<string | null>(null);
  const [job, setJob] = useState<ResliceJob | null>(null);
  const [openSlicer, setOpenSlicer] = useState(false);
  const [openPrint, setOpenPrint] = useState(false);

  const reslice = useQuery({
    queryKey: ['plateReslice', printerId, target ?? null],
    queryFn: () => api.getPlateReslice(printerId, target),
    // Der Stand beim Öffnen gilt; ein Nachladen mitten im Ablauf würde die Auswahl unter der Hand ändern.
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
  const data = reslice.data;
  const slicedFor = normalizeBedType(data?.sliced_for);
  const remembered = data && platesDiffer(data.loaded_bed_type, data.sliced_for) ? data.loaded_bed_type : null;
  const plate = picked ?? remembered;

  const { data: settings } = useQuery({ queryKey: ['settings'], queryFn: api.getSettings });

  const jobQuery = useQuery({
    queryKey: ['plateResliceJob', job?.id],
    queryFn: () => api.getSliceJob(job!.id),
    enabled: job !== null,
    refetchInterval: (query) => {
      const status = (query.state.data as SliceJobState | undefined)?.status;
      return status === 'completed' || status === 'failed' ? false : POLL_MS;
    },
  });
  const jobState = jobQuery.data;
  const running = job !== null && jobState?.status !== 'completed' && jobState?.status !== 'failed';
  const result = jobState?.status === 'completed' ? jobState.result : undefined;
  // Der Slicer kann auf die Einstellungen der Datei zurückfallen und liefert dann wieder die alte Platte.
  const wrongPlate = !!result && job !== null && platesDiffer(result.bed_type, job.plate);

  useEffect(() => {
    if (jobState?.status !== 'completed') return;
    queryClient.invalidateQueries({ queryKey: ['library-files'] });
    queryClient.invalidateQueries({ queryKey: ['archives'] });
  }, [jobState?.status, queryClient]);

  const remember = async (bedType: string) => {
    if (!hasPermission('printers:clear_plate')) return;
    try {
      await api.setLoadedPlate(printerId, bedType);
      queryClient.invalidateQueries({ queryKey: ['printers'] });
    } catch {
      // Nur eine Merkhilfe; das Slicen hängt nicht davon ab.
    }
  };

  const start = useMutation({
    mutationFn: async (bedType: string) => {
      const source = data!.source!;
      await remember(bedType);
      const body = { ...data!.request!, bed_type: bedType };
      const queued = source.kind === 'libraryFile'
        ? await api.sliceLibraryFile(source.id, body)
        : await api.sliceArchive(source.id, body);
      return { id: queued.job_id, kind: source.kind, name: source.filename, plate: bedType };
    },
    onSuccess: setJob,
  });

  const stopOld = useMutation({
    mutationFn: () => api.stopPrint(printerId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['printerStatus', printerId] });
      setOpenPrint(true);
    },
    onError: (error: Error) => showToast(error.message || t('printers.toast.failedToStopPrint'), 'error'),
  });

  // Wer schließt, während der Slicer rechnet, bekommt das Ergebnis über die übliche Slice-Meldung.
  const handedOver = useRef(false);
  const close = () => {
    if (running && job && !handedOver.current) {
      handedOver.current = true;
      trackJob(job.id, job.kind, job.name);
    }
    onClose();
  };
  const nested = openSlicer || openPrint;
  const { containerRef } = useFocusTrap<HTMLDivElement>({ isOpen: !nested, onClose: close });

  if (openSlicer && data?.source) {
    return <SliceModal source={data.source} initialBedType={plate} onClose={onClose} />;
  }
  if (openPrint && result) {
    const ids = 'library_file_id' in result ? { libraryFileId: result.library_file_id } : { archiveId: result.archive_id };
    return (
      <PrintModal
        mode="create"
        {...ids}
        archiveName={result.name}
        initialSelectedPrinterIds={[printerId]}
        onClose={onClose}
        onSuccess={() => {
          onClose();
          onPrinted?.();
        }}
      />
    );
  }

  const progress = jobState?.progress && jobState.progress.total_percent > 0 ? Math.round(jobState.progress.total_percent) : null;
  const startError = start.error ? (start.error as Error).message : null;
  const failed = jobState?.status === 'failed';
  const canSlice = hasPermission('library:upload');

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" onClick={close}>
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="plate-mismatch-title"
        onClick={(event) => event.stopPropagation()}
        className="flex max-h-[90vh] w-full max-w-lg flex-col rounded-lg bg-bambu-dark-secondary shadow-xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-bambu-dark-tertiary p-4">
          <div className="flex min-w-0 items-start gap-2">
            <AlertTriangle className="mt-0.5 h-5 w-5 flex-shrink-0 text-orange-600 dark:text-orange-400" />
            <div className="min-w-0">
              <h2 id="plate-mismatch-title" className="text-lg font-semibold text-white">
                {t('plateMismatch.title', { printer: printerName })}
              </h2>
              {data?.name && <p className="truncate text-sm text-bambu-gray">{data.name}</p>}
            </div>
          </div>
          <button type="button" onClick={close} aria-label={t('common.close')} className="rounded-lg p-1 hover:bg-bambu-dark-tertiary">
            <X className="h-5 w-5 text-bambu-gray" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-4 text-sm">
          {reslice.isLoading && (
            <p className="flex items-center gap-2 text-bambu-gray">
              <Loader2 className="h-4 w-4 animate-spin" />
              {t('common.loading')}
            </p>
          )}
          {reslice.isError && <p className="text-red-600 dark:text-red-400">{(reslice.error as Error).message}</p>}

          {data && !result && (
            <>
              <p className="text-white">
                {slicedFor
                  ? t('plateMismatch.slicedFor', { plate: bedTypeLabel(slicedFor, t) })
                  : t('plateMismatch.slicedForUnknown')}
              </p>
              <fieldset disabled={running || start.isPending}>
                <legend className="mb-2 text-bambu-gray">{t('plateMismatch.question')}</legend>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {BED_TYPE_OPTIONS.map((option) => {
                    const isFilePlate = option.value === slicedFor;
                    const selected = option.value === plate;
                    return (
                      <button
                        key={option.value}
                        type="button"
                        aria-pressed={selected}
                        disabled={isFilePlate}
                        onClick={() => setPicked(option.value)}
                        className={`flex flex-col items-center gap-1 rounded-lg border p-2 text-center text-xs transition-colors disabled:cursor-not-allowed ${
                          selected
                            ? 'border-bambu-green bg-bambu-green/10 text-white'
                            : 'border-bambu-dark-tertiary text-bambu-gray enabled:hover:border-bambu-gray'
                        } ${isFilePlate ? 'opacity-50' : ''}`}
                      >
                        <img src={getBedTypeInfo(option.value)?.icon} alt="" className="h-10 w-10 object-contain" />
                        <span>{t(option.labelKey, option.fallback)}</span>
                        {isFilePlate && <span className="text-[11px]">{t('plateMismatch.fromFile')}</span>}
                      </button>
                    );
                  })}
                </div>
              </fieldset>
              {data.is_active_print && <p className="text-xs text-bambu-gray">{t('plateMismatch.swapHint')}</p>}
              {data.mode === 'none' && (
                <p className="rounded-lg bg-bambu-dark p-3 text-bambu-gray">{t('plateMismatch.noModel')}</p>
              )}
              {data.mode === 'dialog' && (
                <p className="rounded-lg bg-bambu-dark p-3 text-bambu-gray">
                  {t('plateMismatch.needsSlicer')}
                  {data.is_active_print && ` ${t('plateMismatch.stopLater')}`}
                </p>
              )}
              {!canSlice && <p className="text-bambu-gray">{t('plateMismatch.noPermission')}</p>}
              {running && (
                <p className="flex items-center gap-2 text-white" role="status">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  {t('plateMismatch.slicing', { plate: bedTypeLabel(job!.plate, t) })}
                  {progress !== null && ` ${progress} %`}
                </p>
              )}
              {(failed || startError) && (
                <div className="rounded-lg border border-red-500/40 p-3">
                  <p className="text-red-600 dark:text-red-400">{t('plateMismatch.failed')}</p>
                  <p className="mt-1 whitespace-pre-wrap break-words text-xs text-bambu-gray">
                    {startError ?? jobState?.error_detail}
                  </p>
                </div>
              )}
            </>
          )}

          {result && wrongPlate && (
            <p className="text-red-600 dark:text-red-400">
              {t('plateMismatch.stillWrong', { plate: bedTypeLabel(result.bed_type, t) })}
            </p>
          )}
          {result && !wrongPlate && job && (
            <>
              <p className="flex items-start gap-2 text-white" role="status">
                <CheckCircle2 className="mt-0.5 h-4 w-4 flex-shrink-0 text-bambu-green" />
                <span>
                  {t('plateMismatch.done', { plate: bedTypeLabel(job.plate, t) })}
                  <span className="block text-bambu-gray">
                    {formatDuration(result.print_time_seconds)} · {result.filament_used_g.toFixed(1)} g
                  </span>
                </span>
              </p>
              {data?.is_active_print && <p className="text-bambu-gray">{t('plateMismatch.stopFirst')}</p>}
              {data?.is_active_print && settings?.require_plate_clear && (
                <p className="text-bambu-gray">{t('plateMismatch.clearHint')}</p>
              )}
            </>
          )}
        </div>

        <div className="flex flex-wrap justify-end gap-2 border-t border-bambu-dark-tertiary p-4">
          <Button variant="secondary" onClick={close}>
            {t('common.close')}
          </Button>
          {data && !result && data.mode === 'direct' && canSlice && (
            <Button onClick={() => plate && start.mutate(plate)} disabled={!plate || running || start.isPending}>
              {failed || startError ? t('plateMismatch.retry') : t('plateMismatch.reslice')}
            </Button>
          )}
          {data && !result && data.mode === 'dialog' && canSlice && (
            <Button
              disabled={!plate}
              onClick={() => {
                if (!plate) return;
                void remember(plate);
                setOpenSlicer(true);
              }}
            >
              {t('plateMismatch.openSlicer')}
            </Button>
          )}
          {result && !wrongPlate && hasPermission('queue:create') && (
            data?.is_active_print ? (
              <Button
                variant="danger"
                onClick={() => stopOld.mutate()}
                disabled={stopOld.isPending || !hasPermission('printers:control')}
              >
                {t('plateMismatch.stopAndPrint')}
              </Button>
            ) : (
              <Button onClick={() => setOpenPrint(true)}>{t('plateMismatch.print')}</Button>
            )
          )}
        </div>
      </div>
    </div>
  );
}
