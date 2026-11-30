import { BookmarkPlus, RotateCcw, Sparkles, X } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  deleteCustomQuickPreset,
  loadCustomQuickPresets,
  saveCustomQuickPreset,
  SLICER_QUICK_PRESETS,
  type QuickPresetId,
  type SlicerQuickPreset,
} from '../../lib/slicerQuickPresets';
import type { SettingValue } from '../../types/slicerSettings';

interface SlicerQuickPresetsBarProps {
  activePresetId: QuickPresetId | null;
  disabled?: boolean;
  hasOverrides: boolean;
  currentValues?: Record<string, SettingValue>;
  currentSerialized?: Record<string, string | string[]>;
  onSelect: (preset: SlicerQuickPreset) => void;
  onReset: () => void;
}

/**
 * Compact 1-click bar for choosing built-in or user-saved print profiles
 * without navigating all 348 OrcaSlicer process options by hand.
 */
export function SlicerQuickPresetsBar({
  activePresetId,
  disabled = false,
  hasOverrides,
  currentValues,
  currentSerialized,
  onSelect,
  onReset,
}: SlicerQuickPresetsBarProps) {
  const { i18n } = useTranslation();
  const isDe = i18n.language?.toLowerCase().startsWith('de') ?? false;
  const [customPresets, setCustomPresets] = useState<SlicerQuickPreset[]>(() => loadCustomQuickPresets());
  const [savingOpen, setSavingOpen] = useState(false);
  const [customName, setCustomName] = useState('');

  const handleSaveCustom = () => {
    if (!customName.trim() || !currentValues || !currentSerialized) return;
    const updated = saveCustomQuickPreset(customName, currentValues, currentSerialized);
    setCustomPresets(updated);
    if (updated[0]) {
      onSelect(updated[0]);
    }
    setCustomName('');
    setSavingOpen(false);
  };

  const handleDeleteCustom = (id: string) => {
    setCustomPresets(deleteCustomQuickPreset(id));
    if (activePresetId === id) {
      onReset();
    }
  };

  const allPresets = [...SLICER_QUICK_PRESETS, ...customPresets];

  return (
    <div className="mb-3 rounded border border-bambu-dark-tertiary bg-bambu-dark/30 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-medium text-white">
          <Sparkles className="h-3.5 w-3.5 text-bambu-green" />
          <span>{isDe ? 'Schnell-Voreinstellungen (1 Klick)' : 'Quick Print Presets (1 click)'}</span>
        </div>
        <div className="flex items-center gap-1.5">
          {hasOverrides && currentValues && currentSerialized && !savingOpen && (
            <button
              type="button"
              disabled={disabled}
              onClick={() => setSavingOpen(true)}
              className="inline-flex items-center gap-1 rounded border border-bambu-green/40 px-1.5 py-0.5 text-[11px] text-bambu-green hover:bg-bambu-green/15 disabled:opacity-50 transition-colors"
            >
              <BookmarkPlus className="h-3 w-3" />
              {isDe ? 'Als Preset speichern' : 'Save preset'}
            </button>
          )}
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
      </div>

      {savingOpen && (
        <div className="mb-2 flex items-center gap-1.5">
          <input
            type="text"
            value={customName}
            onChange={(e) => setCustomName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                handleSaveCustom();
              } else if (e.key === 'Escape') {
                setSavingOpen(false);
              }
            }}
            placeholder={isDe ? 'Name z. B. Lithophane PLA...' : 'Preset name...'}
            className="flex-1 rounded border border-bambu-dark-tertiary bg-bambu-dark px-2 py-1 text-xs text-white placeholder-bambu-gray focus:border-bambu-green focus:outline-none"
            maxLength={40}
            autoFocus
          />
          <button
            type="button"
            onClick={handleSaveCustom}
            disabled={!customName.trim()}
            className="rounded bg-bambu-green px-2 py-1 text-xs font-medium text-bambu-dark disabled:opacity-50"
          >
            {isDe ? 'Speichern' : 'Save'}
          </button>
          <button
            type="button"
            onClick={() => {
              setSavingOpen(false);
              setCustomName('');
            }}
            className="rounded border border-bambu-dark-tertiary px-2 py-1 text-xs text-bambu-gray hover:text-white"
          >
            {isDe ? 'Abbrechen' : 'Cancel'}
          </button>
        </div>
      )}

      <div
        className="grid grid-cols-2 sm:grid-cols-3 gap-1.5"
        role="group"
        aria-label={isDe ? 'Slicer-Schnell-Voreinstellungen' : 'Slicer quick presets'}
      >
        {allPresets.map((preset) => {
          const isActive = activePresetId === preset.id;
          const label = isDe ? preset.labelDe : preset.labelEn;
          const badge = isDe ? preset.badgeDe : preset.badgeEn;
          const description = isDe ? preset.descriptionDe : preset.descriptionEn;
          return (
            <div
              key={preset.id}
              className={`relative flex flex-col rounded border transition-colors ${
                isActive
                  ? 'border-bambu-green bg-bambu-green/15 text-white'
                  : 'border-bambu-dark-tertiary bg-bambu-dark-secondary/40 text-bambu-gray hover:border-bambu-gray hover:text-white'
              }`}
            >
              <button
                type="button"
                disabled={disabled}
                onClick={() => onSelect(preset)}
                title={description}
                aria-pressed={isActive}
                className="flex flex-col items-start px-2.5 py-1.5 text-left w-full disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <span className="flex w-full items-center justify-between gap-1 text-xs font-medium">
                  <span className="truncate text-white">{label}</span>
                  <span className="shrink-0 rounded bg-bambu-dark px-1 py-0.5 text-[10px] text-bambu-green">
                    {badge}
                  </span>
                </span>
                <span className="mt-0.5 line-clamp-1 text-[10px] text-bambu-gray/80">{description}</span>
              </button>
              {preset.isCustom && (
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => handleDeleteCustom(preset.id)}
                  aria-label={isDe ? `Preset ${label} löschen` : `Delete preset ${label}`}
                  title={isDe ? 'Eigenes Preset löschen' : 'Delete custom preset'}
                  className="absolute -right-1 -top-1 rounded-full bg-bambu-dark-secondary border border-bambu-dark-tertiary p-0.5 text-bambu-gray hover:text-red-400"
                >
                  <X className="h-2.5 w-2.5" />
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
