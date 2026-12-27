import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ClipboardList } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api } from '../api/client';
import type { QueueTodoEntry } from '../api/forkApi';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { Button } from './Button';
import { Card } from './Card';

interface Props {
  /** Startet einen freizugebenden Auftrag; die Seite fragt bei zu wenig Filament selbst nach. */
  onStart: (itemId: number) => void;
  startBusy: boolean;
}

function Filaments({ entry }: { entry: QueueTodoEntry }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      {entry.filaments.map((f) => (
        <span key={`${f.type}${f.color}`} className="inline-flex items-center gap-1">
          {f.color && (
            <span className="w-3 h-3 rounded-full border border-white/30" style={{ backgroundColor: f.color }} title={f.color} />
          )}
          {f.type}
        </span>
      ))}
    </span>
  );
}

/** Oben in der Warteschlange: was zu tun ist, damit die wartenden Aufträge starten. Leer = unsichtbar. */
export function QueueTodoList({ onStart, startBusy }: Props) {
  const { t } = useTranslation();
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const { data: entries = [] } = useQuery({
    queryKey: ['queue', 'todo'],
    queryFn: api.getQueueTodo,
    refetchInterval: 15_000,
  });
  const plate = useMutation({
    mutationFn: (printerId: number) => api.clearPlate(printerId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['queue'] });
      queryClient.invalidateQueries({ queryKey: ['printerStatus'] });
      showToast(t('queue.clearPlateSuccess'));
    },
    onError: (error: Error) => showToast(error.message, 'error'),
  });

  if (entries.length === 0) return null;
  const canStart = hasPermission('queue:update_all') || hasPermission('queue:update_own');

  return (
    <Card className="p-4 mb-6" data-testid="queue-todo">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-white mb-3">
        <ClipboardList className="w-4 h-4 text-bambu-green" />
        {t('queue.todo.title')}
      </h2>
      <ul className="divide-y divide-bambu-dark-tertiary">
        {entries.map((entry) => (
          <li
            key={`${entry.kind}-${entry.printer_id}-${entry.jobs[0].id}-${entry.filaments.map((f) => f.type + f.color).join()}`}
            className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2"
          >
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2 text-sm text-white">
                <span className="font-medium">{t(`queue.todo.${entry.kind}`)}</span>
                {entry.filaments.length > 0 && <Filaments entry={entry} />}
                {entry.detail && <span>{entry.detail}</span>}
              </div>
              <div className="text-xs text-bambu-gray truncate">
                {[entry.printer_name, entry.jobs.map((j) => j.name).join(', ')].filter(Boolean).join(' · ')}
              </div>
            </div>
            {entry.kind === 'plate_clear' && entry.printer_id !== null && (
              <Button
                size="sm"
                variant="secondary"
                disabled={plate.isPending || !hasPermission('printers:clear_plate')}
                onClick={() => plate.mutate(entry.printer_id!)}
              >
                {t('queue.todo.plateDone')}
              </Button>
            )}
            {(entry.kind === 'start' || entry.kind === 'spool_short') && (
              <Button size="sm" variant="secondary" disabled={startBusy || !canStart} onClick={() => onStart(entry.jobs[0].id)}>
                {t('queue.todo.startNow')}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}
