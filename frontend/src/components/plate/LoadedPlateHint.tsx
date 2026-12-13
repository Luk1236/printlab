import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { bedTypeLabel, normalizeBedType } from '../../utils/bedType';

interface LoadedPlateHintProps {
  /** Name des gewählten Druckerprofils, z. B. „Bambu Lab P2S 0.4 nozzle“. */
  printerPresetName: string | null;
  /** Kurzname → Name im Profil, z. B. X1C → „X1 Carbon“ (PrinterCompatibilityIndex). */
  modelNames?: Record<string, string>;
  value: string | null;
  onApply: (bedType: string) => void;
  disabled?: boolean;
}

const words = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

/** Hinter dem Modell darf nur noch die Düse kommen, sonst träfe „A1“ auch „A1 mini“. */
function isForModel(presetName: string, model: string): boolean {
  return new RegExp(`(^| )${words(model)}( \\d|$)`).test(words(presetName));
}

/** Im Slice-Fenster: welche Platte zuletzt im passenden Drucker lag, mit einem Klick übernehmen. */
export function LoadedPlateHint({ printerPresetName, modelNames = {}, value, onApply, disabled }: LoadedPlateHintProps) {
  const { t } = useTranslation();
  const { data: printers } = useQuery({ queryKey: ['printers'], queryFn: api.getPrinters });
  if (!printerPresetName || !Array.isArray(printers)) return null;
  const rows = printers.filter((printer) => {
    const plate = normalizeBedType(printer.loaded_bed_type);
    if (!plate || plate === value || !printer.model) return false;
    return isForModel(printerPresetName, modelNames[printer.model] ?? printer.model);
  });
  if (rows.length === 0) return null;
  return (
    <ul className="space-y-1 text-xs text-bambu-gray">
      {rows.map((printer) => {
        const plate = normalizeBedType(printer.loaded_bed_type)!;
        return (
          <li key={printer.id} className="flex flex-wrap items-center gap-2">
            <span>{t('plateMismatch.lastLoaded', { printer: printer.name, plate: bedTypeLabel(plate, t) })}</span>
            <button
              type="button"
              onClick={() => onApply(plate)}
              disabled={disabled}
              className="text-bambu-green hover:underline disabled:opacity-50"
            >
              {t('plateMismatch.apply')}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
