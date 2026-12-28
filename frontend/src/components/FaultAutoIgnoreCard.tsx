import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { ShieldAlert } from 'lucide-react';

import { api, type HMSError } from '../api/client';
import { Card, CardContent, CardHeader } from './Card';
import { Toggle } from './Toggle';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { TrialBadge } from './TrialBadge';
import { useFaultTexts } from '../hooks/useFaultTexts';
import { formatDateTime } from '../utils/date';

/** Fehler, die PrintLab ohne Nachfrage übergeht. Welche Gruppen es gibt, legt das Backend fest. */
export function FaultAutoIgnoreCard() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const { hasPermission } = useAuth();
  const [pickedId, setPickedId] = useState<number | null>(null);

  const { data: printers } = useQuery({ queryKey: ['printers'], queryFn: api.getPrinters });
  const printerId = (printers?.find((entry) => entry.id === pickedId) ?? printers?.[0])?.id ?? 0;
  const queryKey = ['faultAutoIgnore', printerId];
  const { data } = useQuery({ queryKey, queryFn: () => api.getFaultAutoIgnore(printerId), enabled: printerId > 0 });
  const faultText = useFaultTexts(
    printerId,
    (data?.history ?? []).map((entry) => ({ full_code: entry.code, description: entry.description }) as HMSError),
  );

  const save = useMutation({
    mutationFn: (groups: string[]) => api.setFaultAutoIgnore(printerId, groups),
    onSuccess: (result) => {
      queryClient.setQueryData(queryKey, result);
      showToast(t('common.success'));
    },
    onError: (error: Error) => showToast(error.message, 'error'),
  });

  const canEdit = hasPermission('printers:control') && !save.isPending;
  const enabled = (data?.groups ?? []).filter((group) => group.enabled).map((group) => group.key);

  return (
    <Card id="card-fault-auto-ignore">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-bambu-green" />
            <h2 className="text-lg font-semibold text-white">{t('faultAutoIgnore.title')}<TrialBadge feature="fault_ignore" /></h2>
          </div>
          {printers && printers.length > 1 && (
            <select
              aria-label={t('aiChecks.printer')}
              value={printerId}
              onChange={(event) => setPickedId(Number(event.target.value))}
              className="bg-bambu-dark-tertiary border border-bambu-dark-tertiary rounded-lg px-2 py-1.5 text-white text-sm"
            >
              {printers.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                </option>
              ))}
            </select>
          )}
        </div>
        <p className="text-sm text-bambu-gray mt-2">{t('faultAutoIgnore.subtitle')}</p>
      </CardHeader>
      <CardContent className="space-y-3">
        {data?.groups.map((group) => (
          <div
            key={group.key}
            data-testid={`ignore-${group.key}`}
            className="flex items-start justify-between gap-3 border-t border-bambu-dark-tertiary pt-3 first:border-t-0 first:pt-0"
          >
            <div className="min-w-0">
              <p className="text-sm font-medium text-white">{t(`faultAutoIgnore.groups.${group.key}.label`)}</p>
              <p className={`text-xs ${group.risky ? 'text-amber-600 dark:text-amber-400' : 'text-bambu-gray'}`}>
                {t(`faultAutoIgnore.groups.${group.key}.hint`)}
              </p>
            </div>
            <Toggle
              checked={group.enabled}
              disabled={!canEdit}
              onChange={(on) => save.mutate(on ? [...enabled, group.key] : enabled.filter((key) => key !== group.key))}
            />
          </div>
        ))}
        <p className="text-xs text-bambu-gray border-t border-bambu-dark-tertiary pt-3">{t('faultAutoIgnore.never')}</p>
        {!!data?.history.length && (
          <div>
            <h3 className="text-sm font-medium text-white">{t('faultAutoIgnore.history')}</h3>
            <ul className="mt-1 space-y-1 text-xs text-bambu-gray">
              {data.history.slice(0, 5).map((entry) => (
                <li key={`${entry.at}-${entry.code}`}>
                  {formatDateTime(entry.at)} · {entry.code.slice(0, 4)}-{entry.code.slice(4)}
                  {entry.description && ` · ${faultText({ full_code: entry.code, description: entry.description } as HMSError)}`}
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
