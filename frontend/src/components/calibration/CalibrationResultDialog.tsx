import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Loader2, SlidersHorizontal } from 'lucide-react';
import { api } from '../../api/client';
import { useToast } from '../../contexts/ToastContext';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { BED_TYPE_OPTIONS } from '../../utils/bedType';
import { Button } from '../Button';
import { Card, CardContent } from '../Card';
import {
  CALIBRATION_KEY,
  CALIBRATION_TESTS,
  PENDING_CALIBRATION_KEY,
  parseCalibrationValue,
  sliceCalibrationApi,
  type CalibrationEntry,
  type CalibrationTest,
  type PendingCalibration,
} from './sliceCalibration';

const MATERIALS = ['PLA', 'PETG', 'ABS', 'ASA', 'TPU', 'PLA-CF', 'PETG-CF', 'PETG-HF', 'PC', 'PA'];
const NOZZLES = ['0.2', '0.4', '0.6', '0.8'];
const INPUT =
  'mt-1 w-full rounded-lg bg-bambu-dark border border-bambu-dark-tertiary px-3 py-2 text-sm text-white placeholder:text-bambu-gray/70 focus:outline-none focus:border-bambu-green';

interface CalibrationResultDialogProps {
  test: CalibrationTest;
  /** Fertiger Testdruck, aus dem Material, Düse und Drucker vorbelegt werden. */
  print?: PendingCalibration;
  /** Bestehender Eintrag, der geändert wird. */
  entry?: CalibrationEntry;
  onClose: () => void;
  /** Nur nach einem Druck: nicht mehr nach diesem Ergebnis fragen. */
  onDismiss?: () => void;
}

export function CalibrationResultDialog({ test, print, entry, onClose, onDismiss }: CalibrationResultDialogProps) {
  const { t } = useTranslation();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const fields = CALIBRATION_TESTS.find((item) => item.id === test)?.fields ?? [];
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(entry?.values ?? {}).map(([key, value]) => [key, String(value)])),
  );
  const [material, setMaterial] = useState(entry?.material || print?.material || 'PLA');
  const [nozzle, setNozzle] = useState(entry?.nozzle || (print ? print.nozzle.toFixed(1) : '0.4'));
  const [printerModel, setPrinterModel] = useState(entry?.printer_model ?? print?.printer_model ?? '');
  const [filament, setFilament] = useState(entry?.filament ?? '');
  const [bedType, setBedType] = useState(entry?.bed_type ?? '');

  const printers = useQuery({ queryKey: ['printers'], queryFn: api.getPrinters });
  const models = [...new Set([printerModel, ...(printers.data ?? []).map((p) => p.model ?? '')])].filter(Boolean);

  const save = useMutation({
    mutationFn: () =>
      sliceCalibrationApi.save({
        test,
        values: Object.fromEntries(
          fields
            .map((field) => [field.key, parseCalibrationValue(values[field.key] ?? '', field)] as const)
            .filter((pair): pair is readonly [string, number] => pair[1] !== null),
        ),
        material,
        filament: filament.trim(),
        nozzle: Number(nozzle),
        printer_model: printerModel,
        bed_type: bedType,
        archive_id: print?.archive_id ?? null,
        replace_id: entry?.id ?? '',
      }),
    onSuccess: (state) => {
      queryClient.setQueryData(CALIBRATION_KEY, state);
      queryClient.invalidateQueries({ queryKey: PENDING_CALIBRATION_KEY });
      showToast(t('sliceCalibration.saved'), 'success');
      onClose();
    },
  });

  const invalid = fields.filter(
    (field) => (values[field.key] ?? '').trim() && parseCalibrationValue(values[field.key], field) === null,
  );
  const filled = fields.some((field) => (values[field.key] ?? '').trim());
  const { containerRef } = useFocusTrap<HTMLDivElement>({ isOpen: true, onClose: save.isPending ? () => {} : onClose });

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center p-4 z-50">
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="calibration-dialog-title"
        className="w-full max-w-lg max-h-full overflow-y-auto"
      >
        <Card className="w-full">
          <CardContent className="p-5">
            <form
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                if (filled && invalid.length === 0 && !save.isPending) save.mutate();
              }}
            >
              <div className="flex items-start gap-3">
                <SlidersHorizontal className="w-5 h-5 mt-1 text-bambu-green shrink-0" />
                <div className="min-w-0">
                  <h3 id="calibration-dialog-title" className="text-lg font-semibold text-white">
                    {t(`sliceCalibration.tests.${test}.name`)}
                  </h3>
                  {print && (
                    <p className="text-sm text-bambu-gray break-words">
                      {t('sliceCalibration.printDone', { name: print.name })}
                    </p>
                  )}
                </div>
              </div>
              <p className="text-sm text-bambu-gray">{t(`sliceCalibration.tests.${test}.read`)}</p>

              <div className="grid gap-3 sm:grid-cols-2">
                {fields.map((field) => {
                  const bad = invalid.includes(field);
                  return (
                    <label key={field.key} className="block text-sm text-white">
                      {t(`sliceCalibration.fields.${field.key}`)}
                      {field.unit && ` (${field.unit})`}
                      <input
                        className={`${INPUT} ${bad ? 'border-red-500' : ''}`}
                        inputMode="decimal"
                        aria-invalid={bad}
                        value={values[field.key] ?? ''}
                        onChange={(e) => setValues((old) => ({ ...old, [field.key]: e.target.value }))}
                      />
                      <span className={`text-xs ${bad ? 'text-red-400' : 'text-bambu-gray'}`}>
                        {t('sliceCalibration.range', { min: field.min, max: field.max })}
                      </span>
                    </label>
                  );
                })}
              </div>

              <div className="grid gap-3 sm:grid-cols-3 pt-3 border-t border-bambu-dark-tertiary">
                <label className="block text-sm text-white">
                  {t('sliceCalibration.material')}
                  <select className={INPUT} value={material} onChange={(e) => setMaterial(e.target.value)}>
                    {[...new Set([material, ...MATERIALS])].map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-sm text-white">
                  {t('sliceCalibration.nozzle')}
                  <select className={INPUT} value={nozzle} onChange={(e) => setNozzle(e.target.value)}>
                    {[...new Set([nozzle, ...NOZZLES])].sort().map((size) => (
                      <option key={size} value={size}>
                        {size} mm
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-sm text-white">
                  {t('sliceCalibration.printer')}
                  <select className={INPUT} value={printerModel} onChange={(e) => setPrinterModel(e.target.value)}>
                    <option value="">{t('sliceCalibration.all')}</option>
                    {models.map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label className="block text-sm text-white">
                {t('sliceCalibration.filament')}
                <input
                  className={INPUT}
                  value={filament}
                  maxLength={200}
                  placeholder={t('sliceCalibration.filamentPlaceholder', { material })}
                  onChange={(e) => setFilament(e.target.value)}
                />
              </label>
              {test === 'first_layer' && (
                <label className="block text-sm text-white">
                  {t('sliceCalibration.plate')}
                  <select className={INPUT} value={bedType} onChange={(e) => setBedType(e.target.value)}>
                    <option value="">{t('sliceCalibration.all')}</option>
                    {BED_TYPE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {t(option.labelKey, option.fallback)}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {save.isError && (
                <p role="alert" className="text-sm text-red-400 break-words">
                  {save.error.message}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <Button type="submit" className="flex-1" disabled={!filled || invalid.length > 0 || save.isPending}>
                  {save.isPending && <Loader2 className="w-4 h-4 animate-spin" />}
                  {t('common.save')}
                </Button>
                {onDismiss && (
                  <Button type="button" variant="ghost" onClick={onDismiss} disabled={save.isPending}>
                    {t('sliceCalibration.dontAsk')}
                  </Button>
                )}
                <Button type="button" variant="secondary" onClick={onClose} disabled={save.isPending}>
                  {print ? t('sliceCalibration.later') : t('common.cancel')}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
