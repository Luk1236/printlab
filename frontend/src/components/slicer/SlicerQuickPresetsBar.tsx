import { RotateCcw, Sparkles } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { SLICER_QUICK_PRESETS, type QuickPresetId, type SlicerQuickPreset } from '../../lib/slicerQuickPresets';

interface SlicerQuickPresetsBarProps {
  activePresetId: QuickPresetId | null;
  disabled?: boolean;
  hasOverrides: boolean;
  onSelect: (preset: SlicerQuickPreset) => void;
  onReset: () => void;
}

/**
 * Compact 1-click bar for choosing common print profiles without navigating
 * all 348 OrcaSlicer process options by hand.
 */
export function SlicerQuickPresetsBar({
  activePresetId,
  disabled = false,
  hasOverrides,
  onSelect,
  onReset,
}: SlicerQuickPresetsBarProps) {
  const { i18n } = useTranslation();
  const isDe = i18n.language?.toLowerCase().startsWith('de') ?? false;

  return (
    <div className="mb-3 rounded border border-bambu-dark-tertiary bg-bambu-dark/30 p-3">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-medium text-white">
          <Sparkles className="h-3.5 w-3.5 text-bambu-green" />
          <span>{isDe ? 'Schnell-Voreinstellungen (1 Klick)' : 'Quick Print Presets (1 click)'}</span>
        </div>
        {(activePresetId != null || hasOverrides) && (
          <button
            type="button"
            disabled={disabled}
            onClick={onReset}
            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] text-bambu-gray hover:bg-bambu-dark-tertiary/60 hover:text-white disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            <RotateCcw className="h-3 w-3" />
            {isDe ? 'Zurücksetzen' : 'Reset'}
          </button>
        )}
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5" role="group" aria-label={isDe ? 'Slicer-Schnell-Voreinstellungen' : 'Slicer quick presets'}>
        {SLICER_QUICK_PRESETS.map((preset) => {
          const isActive = activePresetId === preset.id;
          const label = isDe ? preset.labelDe : preset.labelEn;
          const badge = isDe ? preset.badgeDe : preset.badgeEn;
          const description = isDe ? preset.descriptionDe : preset.descriptionEn;
          return (
            <button
              key={preset.id}
              type="button"
              disabled={disabled}
              onClick={() => onSelect(preset)}
              title={description}
              aria-pressed={isActive}
              className={`flex flex-col items-start rounded border px-2.5 py-1.5 text-left transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
                isActive
                  ? 'border-bambu-green bg-bambu-green/15 text-white'
                  : 'border-bambu-dark-tertiary bg-bambu-dark-secondary/40 text-bambu-gray hover:border-bambu-gray hover:text-white'
              }`}
            >
              <span className="flex w-full items-center justify-between gap-1 text-xs font-medium">
                <span className="truncate text-white">{label}</span>
                <span className="shrink-0 rounded bg-bambu-dark px-1 py-0.5 text-[10px] text-bambu-green">
                  {badge}
                </span>
              </span>
              <span className="mt-0.5 line-clamp-1 text-[10px] text-bambu-gray/80">{description}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
