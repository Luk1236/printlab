import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { CheckCircle2, Circle, ClipboardCheck, XCircle } from 'lucide-react';

import { api } from '../../api/client';
import type { AcceptanceFeature } from '../../api/forkApi';
import { useToast } from '../../contexts/ToastContext';
import { Button } from '../Button';
import { Card, CardContent, CardHeader } from '../Card';
import { ACCEPTANCE_STEPS } from './acceptanceSteps';

const ICONS = { ok: CheckCircle2, failed: XCircle, open: Circle };
const COLORS = { ok: 'text-bambu-green', failed: 'text-red-700 dark:text-red-400', open: 'text-bambu-gray' };

/** Abnahme am eigenen Drucker: feste Liste, was dort einmal auszuprobieren ist. Bestätigtes verliert „Erprobung“. */
export function AcceptanceCard({ canControl }: { canControl: boolean }) {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const { data } = useQuery({ queryKey: ['acceptance'], queryFn: api.getAcceptance });
  const save = useMutation({
    mutationFn: ({ key, result }: Pick<AcceptanceFeature, 'key' | 'result'>) => api.setAcceptance(key, result),
    onSuccess: (saved) => queryClient.setQueryData(['acceptance'], saved),
    onError: (error: Error) => showToast(error.message, 'error'),
  });

  const byKey = new Map(data?.features.map((entry) => [entry.key, entry]));
  const rows = Object.entries(ACCEPTANCE_STEPS).flatMap(([key, texts]) => {
    const entry = byKey.get(key);
    return entry ? [{ entry, texts: isDe ? texts.de : texts.en }] : [];
  });
  if (rows.length === 0) return null;
  const confirmed = rows.filter(({ entry }) => entry.result === 'ok').length;

  return (
    <Card id="card-acceptance">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold text-white flex items-center gap-2">
            <ClipboardCheck className="w-5 h-5 text-bambu-green" />
            {isDe ? 'Abnahme am Drucker' : 'Printer acceptance test'}
          </h2>
          <span className="text-xs text-bambu-gray">
            {isDe ? `${confirmed} von ${rows.length} bestätigt` : `${confirmed} of ${rows.length} confirmed`}
          </span>
        </div>
        <p className="text-sm text-bambu-gray mt-2">
          {isDe
            ? 'Diese Funktionen sind mit Tests geprüft, aber nur dein Drucker zeigt, ob sie dort klappen. Probiere sie nacheinander aus und bleib beim ersten Mal dabei. Was du bestätigst, verliert das Kennzeichen „Erprobung“.'
            : 'These features are covered by tests, but only your printer shows whether they work there. Try them one by one and stay nearby the first time. What you confirm loses the “Trial” label.'}
        </p>
      </CardHeader>
      <CardContent className="space-y-3">
        {rows.map(({ entry, texts: [title, todo, expected] }) => {
          const state = entry.result ?? 'open';
          const Icon = ICONS[state];
          const answer = (result: AcceptanceFeature['result']) => save.mutate({ key: entry.key, result });
          return (
            <div
              key={entry.key}
              data-testid={`acceptance-${entry.key}`}
              className="flex flex-wrap items-start justify-between gap-3 border-t border-bambu-dark-tertiary pt-3 first:border-t-0 first:pt-0"
            >
              <div className="flex min-w-0 flex-1 basis-72 items-start gap-2">
                <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${COLORS[state]}`} aria-hidden />
                <div className="min-w-0 text-xs text-bambu-gray">
                  <p className="text-sm font-medium text-white">{title}</p>
                  <p>{todo}</p>
                  <p>
                    {isDe ? 'Erwartet: ' : 'Expected: '}
                    {expected}
                  </p>
                  {entry.result && entry.at && (
                    <p className={COLORS[state]}>
                      {entry.result === 'ok' ? (isDe ? 'Klappt' : 'Works') : isDe ? 'Klappt nicht' : 'Does not work'}
                      {` · ${new Date(entry.at).toLocaleDateString(i18n.language)} · v${entry.version}`}
                    </p>
                  )}
                </div>
              </div>
              {canControl && (
                <div className="flex shrink-0 gap-2">
                  {entry.result ? (
                    <Button size="sm" variant="ghost" disabled={save.isPending} onClick={() => answer(null)}>
                      {isDe ? 'Zurücksetzen' : 'Reset'}
                    </Button>
                  ) : (
                    <>
                      <Button size="sm" variant="secondary" disabled={save.isPending} onClick={() => answer('ok')}>
                        {isDe ? 'Klappt' : 'Works'}
                      </Button>
                      <Button size="sm" variant="ghost" disabled={save.isPending} onClick={() => answer('failed')}>
                        {isDe ? 'Klappt nicht' : 'Does not work'}
                      </Button>
                    </>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}
