/**
 * Staffel-Starter („Staggered Start") für die Warteschlangen-Massenauswahl:
 * setzt für die gewählten Zeilen Startzeiten in Queue-Reihenfolge
 * (Basis + Index × Minuten) — der Scheduler hält jeden Auftrag bis dahin
 * zurück (scheduled_future-Hold). Die Route: POST /queue/bulk-stagger.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { CalendarClock } from 'lucide-react';
import { Button } from './Button';
import { api } from '../api/client';
import { useToast } from '../contexts/ToastContext';

interface QueueStaggerButtonProps {
  selectedItems: number[];
  disabled: boolean;
}

export function QueueStaggerButton({ selectedItems, disabled }: QueueStaggerButtonProps) {
  const { t } = useTranslation();
  const toastContext = useToast();
  const showToast = toastContext?.showToast ?? (() => undefined);
  const queryClient = useQueryClient();

  const staggerMutation = useMutation({
    mutationFn: (body: { item_ids: number[]; stagger_seconds: number }) => api.staggerQueue(body),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['queue'] });
      queryClient.invalidateQueries({ queryKey: ['queue-timeline'] });
      showToast(t('queue.stagger.toast', { count: result.scheduled_count }));
    },
    onError: () => showToast(t('queue.toast.updateFailed')),
  });

  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={() => {
        const minutes = Number(
          window.prompt(t('queue.stagger.promptMinutes', 'Minutes between starts'), '10'),
        );
        if (!Number.isFinite(minutes) || minutes <= 0) return;
        staggerMutation.mutate({
          item_ids: selectedItems,
          stagger_seconds: Math.round(minutes * 60),
        });
      }}
      disabled={disabled || staggerMutation.isPending}
      className="flex items-center gap-1.5 sm:gap-2 text-xs sm:text-sm text-violet-700 dark:text-violet-300 hover:text-violet-900 dark:hover:text-violet-200"
      title={t('queue.stagger.title', 'Stagger the start times across the selection')}
    >
      <CalendarClock className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
      <span className="hidden sm:inline">{t('queue.stagger.button', 'Stagger starts')}</span>
    </Button>
  );
}
