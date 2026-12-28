import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Layers2, Pencil, Plus, Trash2 } from 'lucide-react';

import { api } from '../../api/client';
import type { BuildPlate, BuildPlateValues } from '../../api/forkApi';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { BED_TYPE_OPTIONS, bedTypeLabel } from '../../utils/bedType';
import { Button } from '../Button';
import { Card, CardContent, CardHeader } from '../Card';
import { ConfirmModal } from '../ConfirmModal';
import { TrialBadge } from '../TrialBadge';

const MATERIALS = ['PLA', 'PETG', 'TPU', 'ABS', 'ASA', 'PC', 'PA', 'PVA'];
const IGNORABLE = ['plate_marker', 'plate_type', 'plate_missing'];
const EMPTY: BuildPlateValues = { name: '', base: 'Textured PEI Plate', bed_temp: null, materials: [], ignore: [] };
const INPUT = 'w-full px-3 py-2 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary text-white text-sm';

const toggled = (list: string[], entry: string) =>
  list.includes(entry) ? list.filter((other) => other !== entry) : [...list, entry];

/** Eigene Druckplatten anlegen und einlegen, auch Nachbauten ohne Markierung von Bambu. */
export function BuildPlatesCard() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const { hasPermission } = useAuth();
  const canEdit = hasPermission('printers:control');
  const [draft, setDraft] = useState<(BuildPlateValues & { id?: string }) | null>(null);
  const [toDelete, setToDelete] = useState<BuildPlate | null>(null);

  const { data: printers } = useQuery({ queryKey: ['printers'], queryFn: api.getPrinters });
  const { data } = useQuery({ queryKey: ['buildPlates'], queryFn: api.getBuildPlates });
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['buildPlates'] });
    queryClient.invalidateQueries({ queryKey: ['printers'] });
  };
  const onError = (error: Error) => showToast(error.message, 'error');

  const save = useMutation({
    mutationFn: ({ id, ...values }: BuildPlateValues & { id?: string }) => api.saveBuildPlate(values, id),
    onSuccess: () => {
      setDraft(null);
      refresh();
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.deleteBuildPlate(id),
    onSuccess: () => {
      setToDelete(null);
      refresh();
    },
    onError,
  });
  const load = useMutation({
    mutationFn: ({ printerId, plateId }: { printerId: number; plateId: string | null }) =>
      api.setLoadedBuildPlate(printerId, plateId),
    onSuccess: refresh,
    onError,
  });

  return (
    <Card id="card-build-plates">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Layers2 className="w-5 h-5 text-bambu-green" />
            <h2 className="text-lg font-semibold text-white">{t('buildPlates.title')}<TrialBadge feature="build_plates" /></h2>
          </div>
          {canEdit && !draft && (
            <Button size="sm" onClick={() => setDraft(EMPTY)}>
              <Plus className="w-4 h-4" />
              {t('buildPlates.add')}
            </Button>
          )}
        </div>
        <p className="text-sm text-bambu-gray mt-2">{t('buildPlates.subtitle')}</p>
      </CardHeader>
      <CardContent className="space-y-3">
        {data?.plates.map((plate) => (
          <div
            key={plate.id}
            data-testid={`plate-${plate.id}`}
            className="flex flex-wrap items-start justify-between gap-3 border-t border-bambu-dark-tertiary pt-3 first:border-t-0 first:pt-0"
          >
            <div className="min-w-0">
              <p className="text-sm font-medium text-white">{plate.name}</p>
              <p className="text-xs text-bambu-gray">
                {[
                  bedTypeLabel(plate.base, t),
                  plate.bed_temp != null && `${plate.bed_temp} °C`,
                  plate.materials.join(', '),
                  ...plate.ignore.map((group) => t(`faultAutoIgnore.groups.${group}.label`)),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
              <div className="flex flex-wrap gap-x-4 gap-y-1 mt-1">
                {printers?.map((printer) => (
                  <label key={printer.id} className="flex items-center gap-2 text-xs text-white">
                    <input
                      type="checkbox"
                      checked={data.loaded[String(printer.id)] === plate.id}
                      disabled={!canEdit || load.isPending}
                      onChange={(event) =>
                        load.mutate({ printerId: printer.id, plateId: event.target.checked ? plate.id : null })
                      }
                    />
                    {t('buildPlates.loadedIn', { printer: printer.name })}
                  </label>
                ))}
              </div>
            </div>
            {canEdit && (
              <div className="flex gap-1">
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`${t('common.edit')}: ${plate.name}`}
                  onClick={() => setDraft(plate)}
                >
                  <Pencil className="w-4 h-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`${t('common.delete')}: ${plate.name}`}
                  onClick={() => setToDelete(plate)}
                >
                  <Trash2 className="w-4 h-4" />
                </Button>
              </div>
            )}
          </div>
        ))}
        {draft && (
          <form
            className="space-y-3 border-t border-bambu-dark-tertiary pt-3"
            onSubmit={(event) => {
              event.preventDefault();
              save.mutate(draft);
            }}
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="text-xs text-bambu-gray">
                {t('buildPlates.name')}
                <input
                  autoFocus
                  required
                  maxLength={60}
                  value={draft.name}
                  onChange={(event) => setDraft({ ...draft, name: event.target.value })}
                  className={INPUT}
                />
              </label>
              <label className="text-xs text-bambu-gray">
                {t('buildPlates.base')}
                <select
                  value={draft.base}
                  onChange={(event) => setDraft({ ...draft, base: event.target.value })}
                  className={INPUT}
                >
                  {BED_TYPE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {t(option.labelKey, option.fallback)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-xs text-bambu-gray">
                {t('buildPlates.bedTemp')}
                <input
                  type="number"
                  min={0}
                  max={120}
                  value={draft.bed_temp ?? ''}
                  onChange={(event) =>
                    setDraft({ ...draft, bed_temp: event.target.value === '' ? null : Number(event.target.value) })
                  }
                  className={INPUT}
                />
              </label>
            </div>
            <fieldset>
              <legend className="text-xs text-bambu-gray mb-1">{t('buildPlates.materials')}</legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                {MATERIALS.map((material) => (
                  <label key={material} className="flex items-center gap-2 text-sm text-white">
                    <input
                      type="checkbox"
                      checked={draft.materials.includes(material)}
                      onChange={() => setDraft({ ...draft, materials: toggled(draft.materials, material) })}
                    />
                    {material}
                  </label>
                ))}
              </div>
            </fieldset>
            <fieldset className="space-y-1">
              <legend className="text-xs text-bambu-gray mb-1">{t('buildPlates.ignore')}</legend>
              {IGNORABLE.map((group) => (
                <label key={group} className="flex items-start gap-2 text-sm text-white">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={draft.ignore.includes(group)}
                    onChange={() => setDraft({ ...draft, ignore: toggled(draft.ignore, group) })}
                  />
                  <span>
                    {t(`faultAutoIgnore.groups.${group}.label`)}
                    <span className="block text-xs text-bambu-gray">{t(`faultAutoIgnore.groups.${group}.hint`)}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={save.isPending || !draft.name.trim()}>
                {t('common.save')}
              </Button>
              <Button type="button" variant="secondary" size="sm" onClick={() => setDraft(null)}>
                {t('common.cancel')}
              </Button>
            </div>
          </form>
        )}
      </CardContent>
      {toDelete && (
        <ConfirmModal
          title={t('common.delete')}
          message={t('buildPlates.confirmDelete', { name: toDelete.name })}
          confirmText={t('common.delete')}
          variant="danger"
          isLoading={remove.isPending}
          onConfirm={() => remove.mutate(toDelete.id)}
          onCancel={() => setToDelete(null)}
        />
      )}
    </Card>
  );
}
