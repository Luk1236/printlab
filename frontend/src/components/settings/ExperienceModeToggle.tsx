import { useTranslation } from 'react-i18next';
import { Layers } from 'lucide-react';
import { type ExperienceMode, useExperienceMode } from '../../hooks/useExperienceMode';

const MODES: Array<{ id: ExperienceMode; labelDe: string; labelEn: string }> = [
  { id: 'simple', labelDe: 'Einfach', labelEn: 'Simple' },
  { id: 'standard', labelDe: 'Standard', labelEn: 'Standard' },
  { id: 'expert', labelDe: 'Pro / Admin', labelEn: 'Expert' },
];

export function ExperienceModeToggle() {
  const { i18n } = useTranslation();
  const [mode, setMode] = useExperienceMode();
  const isDe = i18n.language?.toLowerCase().startsWith('de');

  return (
    <div
      className="inline-flex items-center gap-1 rounded-lg border border-bambu-dark-tertiary bg-bambu-dark p-1"
      role="group"
      aria-label={isDe ? 'Ansichtsmodus' : 'UI Complexity Mode'}
      data-testid="experience-mode-toggle"
    >
      <Layers className="w-3.5 h-3.5 text-bambu-gray ml-1.5 mr-1 shrink-0" />
      {MODES.map((entry) => {
        const active = mode === entry.id;
        return (
          <button
            key={entry.id}
            type="button"
            onClick={() => setMode(entry.id)}
            aria-pressed={active}
            className={`px-2 py-1 text-xs rounded-md transition-colors ${
              active
                ? 'bg-bambu-green text-bambu-dark font-semibold'
                : 'text-bambu-gray hover:text-white'
            }`}
          >
            {isDe ? entry.labelDe : entry.labelEn}
          </button>
        );
      })}
    </div>
  );
}
