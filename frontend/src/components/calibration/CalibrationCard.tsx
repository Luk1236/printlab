import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Lightbulb, Loader2, Pencil, Play, SlidersHorizontal, Trash2 } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { Button } from '../Button';
import { Card, CardContent, CardHeader } from '../Card';
import { ConfirmModal } from '../ConfirmModal';
import { SliceModal } from '../SliceModal';
import { Toggle } from '../Toggle';
import { CalibrationResultDialog } from './CalibrationResultDialog';
import {
  CALIBRATION_FIELDS,
  CALIBRATION_KEY,
  CALIBRATION_TESTS,
  TOWER_MATERIALS,
  sliceCalibrationApi,
  type CalibrationEntry,
  type CalibrationHint,
  type CalibrationState,
  type CalibrationTest,
} from './sliceCalibration';

/** Die vier Testdrucke, ihre gespeicherten Ergebnisse und Vorschläge, was als Nächstes lohnt. */
export function CalibrationCard({ canUpdate }: { canUpdate: boolean }) {
  const { t, i18n } = useTranslation();
  const { showToast } = useToast();
  const { hasPermission } = useAuth();
  const canStart = hasPermission('library:upload');
  const queryClient = useQueryClient();
  const [towerMaterial, setTowerMaterial] = useState(TOWER_MATERIALS[0]);
  const [dialog, setDialog] = useState<{ test: CalibrationTest; entry?: CalibrationEntry } | null>(null);
  const [deleting, setDeleting] = useState<CalibrationEntry | null>(null);
  const { data, isError } = useQuery({ queryKey: CALIBRATION_KEY, queryFn: sliceCalibrationApi.get });

  const change = useMutation({
    mutationFn: (run: () => Promise<CalibrationState>) => run(),
    onSuccess: (state) => {
      queryClient.setQueryData(CALIBRATION_KEY, state);
      setDeleting(null);
    },
    onError: (error: Error) => showToast(error.message, 'error'),
  });

  const start = useMutation({
    mutationFn: (test: CalibrationTest) => sliceCalibrationApi.provideModel(test, towerMaterial),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['library-files'] }),
    onError: (error: Error) => showToast(error.message, 'error'),
  });

  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 3 });
  const valueText = (values: Record<string, number>) =>
    Object.entries(values)
      .map(([key, value]) => {
        const unit = CALIBRATION_FIELDS[key]?.unit;
        return `${t(`sliceCalibration.fields.${key}`)}: ${number.format(value)}${unit ? ` ${unit}` : ''}`;
      })
      .join(' · ');
  const scopeText = (scope: CalibrationEntry | CalibrationHint) =>
    [
      scope.filament || scope.material,
      `${scope.nozzle} mm`,
      scope.printer_model,
      'bed_type' in scope ? scope.bed_type : '',
    ]
      .filter(Boolean)
      .join(' · ');

  return (
    <Card id="card-slice-calibration">
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-base font-semibold text-white flex items-center gap-2">
            <SlidersHorizontal className="w-5 h-5 text-bambu-green" />
            {t('sliceCalibration.title')}
          </h3>
          {data && (
            <label className="flex items-center gap-2 text-xs text-bambu-gray">
              {t('sliceCalibration.enabled')}
              <Toggle
                checked={data.enabled}
                disabled={!canUpdate || change.isPending}
                onChange={(enabled) => change.mutate(() => sliceCalibrationApi.setEnabled(enabled))}
              />
            </label>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-bambu-gray">{t('sliceCalibration.intro')}</p>
        {isError && <p className="text-sm text-red-400">{t('sliceCalibration.loadFailed')}</p>}

        {data && data.hints.length > 0 && (
          <ul className="space-y-1 rounded-lg bg-bambu-dark p-3 text-sm text-white">
            {data.hints.map((hint) => (
              <li key={`${hint.kind}-${hint.test}-${scopeText(hint)}`} className="flex gap-2">
                <Lightbulb className="w-4 h-4 mt-0.5 shrink-0 text-amber-400" />
                <span>
                  <span className="text-bambu-gray">{scopeText(hint)}: </span>
                  {t(`sliceCalibration.hints.${hint.kind}`, {
                    test: t(`sliceCalibration.tests.${hint.test}.name`),
                    value: hint.value,
                  })}
                </span>
              </li>
            ))}
          </ul>
        )}

        {data && (
          <ol className="space-y-3">
            {CALIBRATION_TESTS.map(({ id }, index) => {
              const entries = data.entries.filter((entry) => entry.test === id);
              return (
                <li key={id} className="rounded-lg border border-bambu-dark-tertiary p-3 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-sm font-medium text-white">
                      {index + 1}. {t(`sliceCalibration.tests.${id}.name`)}
                    </h4>
                    <div className="flex flex-wrap items-center gap-2">
                      {canStart && id === 'temperature' && (
                        <select
                          aria-label={t('sliceCalibration.material')}
                          value={towerMaterial}
                          onChange={(event) => setTowerMaterial(event.target.value)}
                          className="px-2 py-1.5 text-sm bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-white focus:border-bambu-green focus:outline-none"
                        >
                          {TOWER_MATERIALS.map((material) => (
                            <option key={material}>{material}</option>
                          ))}
                        </select>
                      )}
                      {canStart && (
                        <Button size="sm" disabled={start.isPending} onClick={() => start.mutate(id)}>
                          {start.isPending && start.variables === id ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                          ) : (
                            <Play className="w-4 h-4" />
                          )}
                          {t('sliceCalibration.start')}
                        </Button>
                      )}
                      {canUpdate && (
                        <Button size="sm" variant="secondary" onClick={() => setDialog({ test: id })}>
                          {t('sliceCalibration.enter')}
                        </Button>
                      )}
                    </div>
                  </div>
                  <p className="text-xs text-bambu-gray">{t(`sliceCalibration.tests.${id}.print`)}</p>
                  {entries.map((entry) => (
                    <div key={entry.id} className="flex items-center gap-2 border-t border-bambu-dark-tertiary pt-2">
                      <div className={`min-w-0 flex-1 ${entry.active && data.enabled ? '' : 'opacity-50'}`}>
                        <p className="text-sm text-white break-words">{valueText(entry.values)}</p>
                        <p className="text-xs text-bambu-gray break-words">
                          {scopeText(entry)} · {new Date(entry.saved_at).toLocaleDateString(i18n.language)}
                        </p>
                        {entry.history[0] && (
                          <p className="text-xs text-bambu-gray break-words">
                            {t('sliceCalibration.before', { values: valueText(entry.history[0].values) })}
                          </p>
                        )}
                      </div>
                      {canUpdate && (
                        <>
                          <Toggle
                            checked={entry.active}
                            disabled={change.isPending}
                            onChange={(active) => change.mutate(() => sliceCalibrationApi.setActive(entry.id, active))}
                          />
                          <button
                            type="button"
                            className="p-2 text-bambu-gray hover:text-white"
                            aria-label={t('common.edit')}
                            title={t('common.edit')}
                            onClick={() => setDialog({ test: id, entry })}
                          >
                            <Pencil className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            className="p-2 text-bambu-gray hover:text-red-400"
                            aria-label={t('common.delete')}
                            title={t('common.delete')}
                            onClick={() => setDeleting(entry)}
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </>
                      )}
                    </div>
                  ))}
                </li>
              );
            })}
          </ol>
        )}
      </CardContent>
      {dialog && <CalibrationResultDialog {...dialog} onClose={() => setDialog(null)} />}
      {start.data && (
        <SliceModal
          source={{ kind: 'libraryFile', id: start.data.id, filename: start.data.filename }}
          onClose={() => start.reset()}
        />
      )}
      {deleting && (
        <ConfirmModal
          title={t('sliceCalibration.deleteTitle')}
          message={`${valueText(deleting.values)} (${scopeText(deleting)})`}
          confirmText={t('common.delete')}
          variant="danger"
          isLoading={change.isPending}
          onConfirm={() => change.mutate(() => sliceCalibrationApi.remove(deleting.id))}
          onCancel={() => setDeleting(null)}
        />
      )}
    </Card>
  );
}
