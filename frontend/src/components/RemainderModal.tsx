import { useEffect, useState } from 'react';
import type { ChangeEvent } from 'react';
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Loader2, Save, Slice, Upload, X } from 'lucide-react';
import { api } from '../api/client';
import { ApiError } from '../api/core';
import { modelMakerApi } from '../api/modelMaker';
import { remainderApi } from '../api/printRemainder';
import { useToast } from '../contexts/ToastContext';
import { useFocusTrap } from '../hooks/useFocusTrap';
import { Button } from './Button';
import { ModelViewer } from './ModelViewer';
import { SliceModal } from './SliceModal';
import { TrialBadge } from './TrialBadge';

const BUILD_DELAY_MS = 500;
/** Fehlercode des Backends → Text. */
const ERROR_KEYS: Record<string, string> = {
  remainder_no_gcode: 'noGcode',
  remainder_by_object: 'byObject',
  remainder_no_source: 'noSource',
  remainder_height: 'height',
  remainder_size: 'size',
  remainder_too_large: 'size',
};

interface RemainderModalProps {
  archiveId: number;
  name: string;
  onClose: () => void;
}

/** Rest drucken: das Modell in der Abbruchhöhe trennen und nur den fehlenden oberen Teil slicen. */
export function RemainderModal({ archiveId, name, onClose }: RemainderModalProps) {
  const { t, i18n } = useTranslation();
  const { showToast } = useToast();
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 2, useGrouping: false });
  const [typed, setTyped] = useState<string | null>(null);
  const [pins, setPins] = useState(false);
  const [chosen, setChosen] = useState<{ id: number; filename: string } | null>(null);
  const [slicing, setSlicing] = useState<{ id: number; filename: string } | null>(null);

  const info = useQuery({
    queryKey: ['archive-remainder', archiveId],
    queryFn: () => remainderApi.info(archiveId),
    retry: false,
    staleTime: 0,
  });
  const source = chosen?.filename ?? info.data?.source ?? null;
  const suggested = info.data?.height ?? null;
  const text = typed ?? (suggested === null ? '' : number.format(suggested));
  const height = Number(text.replace(',', '.'));
  const valid = text.trim() !== '' && height > 0 && height < (info.data?.total_height ?? 0);

  const [wanted, setWanted] = useState<{ height: number; pins: boolean; source_file_id?: number } | null>(null);
  const sourceId = chosen?.id;
  useEffect(() => {
    const next = valid && source ? { height, pins, source_file_id: sourceId } : null;
    const timer = setTimeout(() => setWanted(next), BUILD_DELAY_MS);
    return () => clearTimeout(timer);
  }, [valid, source, height, pins, sourceId]);

  const build = useQuery({
    queryKey: ['archive-remainder', archiveId, 'build', wanted],
    queryFn: () => remainderApi.build(archiveId, wanted!),
    enabled: wanted !== null,
    placeholderData: keepPreviousData,
    retry: false,
    // Der Server hält Vorschauen nur kurz bereit.
    staleTime: 0,
    gcTime: 0,
  });
  const result = wanted && !build.isError ? build.data : undefined;
  const settled =
    Boolean(result) &&
    !build.isFetching &&
    wanted?.height === height &&
    wanted.pins === pins &&
    wanted.source_file_id === sourceId;

  const errorText = (error: Error) =>
    t(`remainder.errors.${(error instanceof ApiError && ERROR_KEYS[error.code ?? '']) || 'unreadable'}`);

  const upload = useMutation({
    mutationFn: (file: File) => api.uploadLibraryFile(file),
    onSuccess: (file) => setChosen({ id: file.id, filename: file.filename }),
    onError: (error: Error) => showToast(error.message, 'error'),
  });

  const save = useMutation<{ id: number; filename: string }, Error, { slice: boolean }>({
    mutationFn: async () => {
      const title = t('remainder.fileName', { name, height: number.format(height) });
      const rest = await modelMakerApi.save(result!.model.id, title);
      if (result!.template) await modelMakerApi.save(result!.template.id, t('remainder.templateName', { name: title }));
      return rest;
    },
    onSuccess: (file, { slice }) => {
      if (result?.template) showToast(t('remainder.templateSaved'), 'info');
      if (slice) {
        setSlicing(file);
      } else {
        showToast(t('modelMaker.saved', { name: file.filename }), 'success');
        onClose();
      }
    },
    onError: (error: Error) => {
      if (error instanceof ApiError && error.code === 'model_maker_expired') {
        showToast(t('modelMaker.errors.expired'), 'error');
        build.refetch();
      } else {
        showToast(error.message, 'error');
      }
    },
  });

  const { containerRef } = useFocusTrap<HTMLDivElement>({
    isOpen: slicing === null,
    onClose: save.isPending ? () => {} : onClose,
  });

  if (slicing) {
    return <SliceModal source={{ kind: 'libraryFile', ...slicing }} onClose={onClose} />;
  }

  const pick = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) upload.mutate(file);
    event.target.value = '';
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="remainder-title"
        className="bg-bambu-dark-secondary rounded-xl border border-bambu-dark-tertiary w-full max-w-4xl max-h-[90vh] flex flex-col"
      >
        <div className="flex items-start justify-between gap-3 px-4 py-3 border-b border-bambu-dark-tertiary">
          <div className="min-w-0">
            <h3 id="remainder-title" className="text-white font-semibold">
              {t('remainder.title')}
              <TrialBadge feature="print_rest" />
            </h3>
            <p className="text-xs text-bambu-gray truncate">{name}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-bambu-gray hover:text-white transition-colors"
            aria-label={t('common.close')}
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-4 overflow-y-auto grid gap-4 md:grid-cols-2">
          <div className="space-y-4">
            <p className="text-sm text-bambu-gray">{t('remainder.intro')}</p>
            {info.isLoading && <Loader2 className="w-5 h-5 animate-spin text-bambu-green" aria-hidden />}
            {info.isError && (
              <p role="alert" className="text-sm text-red-400">
                {errorText(info.error)}
              </p>
            )}
            {info.data && (
              <>
                <p className="text-sm text-white" data-testid="remainder-stopped">
                  {info.data.height !== null
                    ? t('remainder.stopped', {
                        layer: info.data.last_layer,
                        total: info.data.total_layers,
                        height: number.format(info.data.height),
                      })
                    : t('remainder.unknownLayer')}
                </p>
                <div>
                  <label htmlFor="remainder-height" className="block text-sm text-white mb-1">
                    {t('remainder.height')}
                  </label>
                  <input
                    id="remainder-height"
                    inputMode="decimal"
                    className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-white focus:border-bambu-green focus:outline-none"
                    value={text}
                    onChange={(e) => setTyped(e.target.value)}
                    aria-describedby="remainder-height-hint"
                  />
                  <p id="remainder-height-hint" className="text-xs text-bambu-gray mt-1">
                    {t('remainder.heightHint', { max: number.format(info.data.total_height) })}
                  </p>
                </div>
                <div>
                  <p className={`text-sm ${source ? 'text-white' : 'text-yellow-500'}`}>
                    {source ? t('remainder.source', { name: source }) : t('remainder.errors.noSource')}
                  </p>
                  <label className="inline-flex items-center gap-1.5 mt-1 text-sm text-bambu-green hover:underline cursor-pointer focus-within:underline">
                    {upload.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
                    {t('remainder.chooseFile')}
                    <input type="file" accept=".stl,.3mf" className="sr-only" onChange={pick} disabled={upload.isPending} />
                  </label>
                </div>
                <label className="flex items-start gap-2 cursor-pointer">
                  <input type="checkbox" className="mt-1" checked={pins} onChange={(e) => setPins(e.target.checked)} />
                  <span>
                    <span className="block text-sm text-white">{t('remainder.pins')}</span>
                    <span className="block text-xs text-bambu-gray">{t('remainder.pinsHint')}</span>
                  </span>
                </label>
              </>
            )}
          </div>

          <div className="space-y-2">
            <div className="h-64 md:h-80 relative rounded-lg bg-bambu-dark overflow-hidden">
              {result && (
                <ModelViewer
                  key={result.model.id}
                  url={modelMakerApi.stlUrl(result.model.id)}
                  fileType="stl"
                  className="w-full h-full"
                />
              )}
              {build.isFetching && (
                <Loader2 className="w-5 h-5 animate-spin text-bambu-green absolute top-3 right-3" aria-hidden />
              )}
              {wanted && build.isError && (
                <p role="alert" className="text-sm text-red-400 p-4">
                  {errorText(build.error)}
                </p>
              )}
            </div>
            {result && (
              <p className="text-sm text-bambu-gray" data-testid="remainder-size">
                {result.model.size.map((v) => number.format(v)).join(' × ')} mm
              </p>
            )}
            {result && !result.matches && (
              <p role="alert" className="text-sm text-yellow-500 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 mt-0.5 flex-shrink-0" aria-hidden />
                {t('remainder.mismatch')}
              </p>
            )}
            {result && pins && settled && result.pins === 0 && (
              <p className="text-sm text-yellow-500">{t('remainder.noPins')}</p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap justify-end gap-2 px-4 py-3 border-t border-bambu-dark-tertiary">
          <Button variant="secondary" onClick={() => save.mutate({ slice: false })} disabled={!settled || save.isPending}>
            <Save className="w-4 h-4" />
            {t('modelMaker.save')}
          </Button>
          <Button onClick={() => save.mutate({ slice: true })} disabled={!settled || save.isPending}>
            <Slice className="w-4 h-4" />
            {t('modelMaker.saveSlice')}
          </Button>
        </div>
      </div>
    </div>
  );
}
