import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { api } from '../api/client';

/** Kennzeichen „Erprobung“, bis die Funktion am eigenen Drucker bestätigt ist (Einstellungen → Einrichtung). */
export function TrialBadge({ feature }: { feature: string }) {
  const { t } = useTranslation();
  const { data } = useQuery({
    queryKey: ['acceptance'],
    queryFn: () => api.getAcceptance(),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
  const entry = data?.features?.find((item) => item.key === feature);
  // Solange nichts bekannt ist, lieber kein Kennzeichen als eines, das gleich wieder verschwindet
  if (!entry || entry.result === 'ok') return null;
  return (
    <span
      title={t('trial.hint')}
      className="ml-2 inline-block rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 align-middle text-[10px] font-medium leading-none text-amber-700 dark:text-amber-400"
    >
      {t('trial.label')}
    </span>
  );
}
