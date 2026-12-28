import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle } from 'lucide-react';
import { api } from '../../api/client';
import { BED_TYPE_OPTIONS } from '../../utils/bedType';

interface BedTypeDropdownProps {
  value: string | null;
  /** Gewählte eigene Platte; `value` ist dann ihr Grundtyp. */
  plateId: string | null;
  onChange: (bedType: string | null, plateId: string | null) => void;
  /** Materialien der gewählten Filamente, für den Hinweis auf nicht vorgesehene. */
  materials: (string | null | undefined)[];
  /** Der Browser-Slicer rechnet nicht mit eigenen Platten. */
  ownPlates: boolean;
  disabled?: boolean;
}

const OWN = 'own:';
/** „PLA-CF“ und „PLA Silk“ zählen als PLA, „PAHT“ aber nicht als PA. */
const isFamily = (material: string, family: string) => new RegExp(`^${family}(?![A-Z])`).test(material.toUpperCase());

/** Druckplatte im Slice-Fenster: die Platten von Bambu und die eigenen. */
export function BedTypeDropdown({ value, plateId, onChange, materials, ownPlates, disabled }: BedTypeDropdownProps) {
  const { t } = useTranslation();
  const { data } = useQuery({ queryKey: ['buildPlates'], queryFn: api.getBuildPlates, enabled: ownPlates });
  const plates = (ownPlates && data?.plates) || [];
  const loaded = new Set(Object.values(data?.loaded ?? {}));
  const chosen = plates.find((plate) => plate.id === plateId);
  const unsuitable = chosen?.materials.length
    ? [...new Set(materials.filter((entry): entry is string => !!entry))].filter(
        (material) => !chosen.materials.some((family) => isFamily(material, family)),
      )
    : [];

  return (
    <div>
      <label className="block">
        <span className="block text-xs text-bambu-gray mb-1">{t('slice.bedType.label')}</span>
        <select
          value={chosen ? OWN + chosen.id : (value ?? '')}
          onChange={(event) => {
            const picked = event.target.value;
            const plate = plates.find((entry) => OWN + entry.id === picked);
            onChange(plate ? plate.base : picked || null, plate?.id ?? null);
          }}
          disabled={disabled}
          className="flex-1 min-w-0 px-3 py-2 rounded-md bg-bambu-dark border border-bambu-dark-tertiary text-white text-sm focus:outline-none focus:border-bambu-gray disabled:opacity-50"
        >
          <option value="">{t('slice.bedType.auto')}</option>
          {plates.length > 0 && (
            <optgroup label={t('buildPlates.title')}>
              {plates.map((plate) => (
                <option key={plate.id} value={OWN + plate.id}>
                  {plate.name}
                  {loaded.has(plate.id) && ` (${t('buildPlates.loaded')})`}
                </option>
              ))}
            </optgroup>
          )}
          {BED_TYPE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {t(option.labelKey, option.fallback)}
            </option>
          ))}
        </select>
      </label>
      {chosen && unsuitable.length > 0 && !disabled && (
        <p role="alert" className="mt-1 flex items-start gap-1 text-xs text-amber-600 dark:text-amber-400">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          {t('buildPlates.unsuitable', { plate: chosen.name, materials: unsuitable.join(', ') })}
        </p>
      )}
    </div>
  );
}
