import { lazy, Suspense, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Box, ChevronDown, Loader2 } from 'lucide-react';
import { api } from '../api/client';
import type { ObjectPositionMap, ObjectRotationMap } from '../utils/objectPlacement';
import type { SliceSource } from './SliceModal';
import { TrialBadge } from './TrialBadge';

// Three.js erst laden, wenn der Bereich wirklich geöffnet wird
const SliceObjectOrientation = lazy(() =>
  import('./SliceObjectOrientation').then((module) => ({ default: module.SliceObjectOrientation })),
);

interface SliceOrientationSectionProps {
  source: SliceSource;
  selectedPlateId: number | null;
  sliceAllPlates: boolean;
  rotations: ObjectRotationMap;
  positions: ObjectPositionMap;
  autoOrient: boolean;
  autoArrange: boolean;
  /** Die Lage bestimmt der Slicer, weil es mehrere Kopien gibt. */
  copiesPlacement: boolean;
  disabled: boolean;
  onRotationsChange: (rotations: ObjectRotationMap) => void;
  onPositionsChange: (positions: ObjectPositionMap) => void;
}

/** Aufklappbarer Bereich „Objekte drehen“ im Slice-Dialog. */
export function SliceOrientationSection({ source, disabled, ...editor }: SliceOrientationSectionProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const capabilities = useQuery({
    queryKey: ['sliceArchiveCapabilities', source.id],
    queryFn: () => api.getArchiveCapabilities(source.id),
    enabled: source.kind === 'archive',
    staleTime: 60_000,
  });
  // Ein Archiv ohne Projektdatei enthält nur fertigen G-Code, daran lässt sich nichts drehen
  const unavailable = source.kind === 'archive' && capabilities.data?.has_source === false;
  const edited = new Set([...Object.keys(editor.rotations), ...Object.keys(editor.positions)]).size;
  const expanded = open && !unavailable;

  return (
    <div className="rounded-md border border-bambu-dark-tertiary bg-bambu-dark/20">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={expanded}
        aria-controls="slice-orientation-editor"
        disabled={disabled || unavailable}
        className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm text-bambu-gray transition-colors hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
      >
        <Box className="h-4 w-4 shrink-0" aria-hidden />
        <span className="text-white">{t('slice.orientation.disclosure')}</span>
        <TrialBadge feature="object_layout" />
        <span className="ml-auto shrink-0 text-xs text-bambu-gray/70">
          {t('slice.orientation.editCount', { count: edited })}
        </span>
        <ChevronDown className={`h-4 w-4 shrink-0 transition-transform ${expanded ? 'rotate-180' : ''}`} aria-hidden />
      </button>
      {unavailable && (
        <p className="border-t border-bambu-dark-tertiary px-3 py-2 text-xs text-bambu-gray/70" role="status">
          {t('slice.orientation.archiveSourceUnavailable')}
        </p>
      )}
      {expanded && (
        <div id="slice-orientation-editor" className="border-t border-bambu-dark-tertiary p-2">
          <Suspense
            fallback={
              <div className="flex items-center gap-2 p-2 text-sm text-bambu-gray" role="status">
                <Loader2 className="h-4 w-4 animate-spin" />
                {t('common.loading')}
              </div>
            }
          >
            <SliceObjectOrientation
              key={`${source.kind}-${source.id}`}
              source={source}
              hasSource={capabilities.data?.has_source}
              disabled={disabled}
              {...editor}
            />
          </Suspense>
        </div>
      )}
    </div>
  );
}
