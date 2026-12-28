import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Layers } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api } from '../api/client';
import { useToast } from '../contexts/ToastContext';
import { TrialBadge } from './TrialBadge';

/** Schalter „Eingelegtes zuerst“: Aufträge, deren Filament fehlt, lassen den nächsten vor. */
export function QueueLoadedFirstToggle({ enabled }: { enabled: boolean }) {
  const { t } = useTranslation();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const toggle = useMutation({
    mutationFn: () => api.updateSettings({ queue_loaded_filament_first: !enabled }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['settings'] }),
    onError: (error: Error) => showToast(error.message, 'error'),
  });
  return (
    <button
      onClick={() => toggle.mutate()}
      disabled={toggle.isPending}
      aria-pressed={enabled}
      className={`flex items-center gap-1 px-2 py-1.5 text-xs rounded-lg border transition-colors ${
        enabled
          ? 'bg-bambu-green/20 border-bambu-green text-bambu-green'
          : 'bg-bambu-dark-secondary border-bambu-dark-tertiary text-bambu-gray hover:text-white hover:border-bambu-gray'
      }`}
      title={t('queue.loadedFirst.tooltip')}
    >
      <Layers className="w-4 h-4" />
      <span>{t('queue.loadedFirst.label')}</span>
      <TrialBadge feature="loaded_first" />
      <span className={`w-1.5 h-1.5 rounded-full ${enabled ? 'bg-bambu-green' : 'bg-bambu-gray'}`} />
    </button>
  );
}
