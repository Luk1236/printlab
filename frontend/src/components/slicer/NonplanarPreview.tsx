import { useMutation } from '@tanstack/react-query';
import { Layers, Loader2 } from 'lucide-react';
import { lazy, Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { analyzeNonplanar, SURFACE_COLORS, type HeadClearance } from '../../lib/nonplanarPreview';

const NonplanarScene = lazy(() => import('./NonplanarScene'));

interface NonplanarPreviewProps {
  /** Lädt Modell und Druckkopf-Maße erst auf Klick. */
  load: () => Promise<{ positions: Float32Array; head: HeadClearance }>;
  layerHeight: number;
  browserEngine: boolean;
  disabled?: boolean;
}

/**
 * Versuch: zeigt am Modell, wo Treppenstufen entstehen und wo die Düse der Schräge folgen könnte.
 * Nur Anzeige — ändert keine Einstellung und erzeugt keinen G-Code.
 */
export function NonplanarPreview({ load, layerHeight, browserEngine, disabled = false }: NonplanarPreviewProps) {
  const { t, i18n } = useTranslation();
  const analysis = useMutation({
    mutationFn: async () => {
      const { positions, head } = await load();
      return { ...analyzeNonplanar(positions, { layerHeight, head }), head, layerHeight };
    },
  });
  const result = analysis.data;
  const number = (value: number, digits = 1) =>
    value.toLocaleString(i18n.language, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const hasSlopes = result != null && result.goodAreaCm2 + result.blockedAreaCm2 >= 0.05;

  return (
    <section
      aria-label={t('nonplanar.title')}
      className="mb-3 rounded border border-bambu-dark-tertiary bg-bambu-dark/30 p-3 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <h4 className="flex items-center gap-1.5 font-medium text-white">
            <Layers className="h-3.5 w-3.5 text-bambu-green" />
            {t('nonplanar.title')}
          </h4>
          <p className="text-bambu-gray/70">{t('nonplanar.hint')}</p>
        </div>
        <button
          type="button"
          disabled={disabled || analysis.isPending}
          onClick={() => analysis.mutate()}
          className="inline-flex shrink-0 items-center gap-1.5 rounded border border-bambu-dark-tertiary px-2.5 py-1 text-white hover:bg-bambu-dark-tertiary/60 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {analysis.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {analysis.isPending ? t('nonplanar.loading') : result ? t('nonplanar.refresh') : t('nonplanar.show')}
        </button>
      </div>

      {analysis.isError && (
        <p role="alert" className="mt-2 text-red-700 dark:text-red-400">
          {t('nonplanar.failed', {
            reason: analysis.error instanceof Error ? analysis.error.message : String(analysis.error),
          })}
        </p>
      )}

      {result && !analysis.isPending && (
        <div className="mt-3 space-y-2" aria-live="polite">
          {hasSlopes ? (
            <>
              <Suspense fallback={<div className="h-64 w-full rounded bg-bambu-dark" />}>
                <NonplanarScene analysis={result} label={t('nonplanar.sceneLabel')} />
              </Suspense>
              <ul className="space-y-1 text-bambu-gray">
                <li className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ backgroundColor: SURFACE_COLORS.good }} />
                  <span>{t('nonplanar.good', { area: number(result.goodAreaCm2) })}</span>
                </li>
                <li className="flex items-center gap-1.5">
                  <span
                    className="h-2.5 w-2.5 shrink-0 rounded-sm"
                    style={{ backgroundColor: SURFACE_COLORS.blocked }}
                  />
                  <span>{t('nonplanar.blocked', { area: number(result.blockedAreaCm2) })}</span>
                </li>
              </ul>
              <p className="text-bambu-gray">
                {t('nonplanar.steps', { width: number(result.maxStepMm), layer: number(result.layerHeight, 2) })}
              </p>
              <p className="text-bambu-gray">
                {t(browserEngine ? 'nonplanar.contouringBrowser' : 'nonplanar.contouring')}
              </p>
            </>
          ) : (
            <p className="text-bambu-gray">{t('nonplanar.noSlopes')}</p>
          )}
          <p className="text-bambu-gray/70">
            {t('nonplanar.assumptions', {
              height: number(result.head.heightMm),
              radius: number(result.head.radiusMm, 0),
            })}
          </p>
        </div>
      )}
    </section>
  );
}
