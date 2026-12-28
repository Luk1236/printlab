import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { api } from '../api/client';
import { ApiError } from '../api/core';
import type { SpoolBackupLink, SpoolBackupSlot, SpoolSlotRef } from '../api/forkApi';
import { useToast } from '../contexts/ToastContext';
import { getAmsLabel, normalizeColor, normalizeColorForId } from '../utils/amsHelpers';
import { TrialBadge } from './TrialBadge';

const sameSlot = (a: SpoolSlotRef, b: SpoolSlotRef) => a.ams_id === b.ams_id && a.tray_id === b.tray_id;
const slotKey = (slot: SpoolSlotRef) => `${slot.ams_id}-${slot.tray_id}`;

/** Der Drucker wechselt zwischen solchen Fächern schon ohne Zutun. */
const alike = (a: SpoolBackupSlot, b: SpoolBackupSlot) =>
  !!a.preset && a.preset === b.preset && normalizeColorForId(a.color) === normalizeColorForId(b.color);

const ERROR_KEYS: Record<string, string> = {
  offline: 'offline', no_answer: 'noAnswer', slot_empty: 'slotEmpty', material: 'material', extruder: 'extruder',
  chip: 'chip', in_use: 'inUse', no_profile: 'noProfile',
};

/** Legt je Fach fest, welche Rolle übernimmt, wenn es während des Drucks leer wird. */
export function SpoolBackupSection({ printerId, canEdit }: { printerId: number; canEdit: boolean }) {
  const { t } = useTranslation();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const queryKey = ['spoolBackup', printerId];
  const { data } = useQuery({ queryKey, queryFn: () => api.getSpoolBackup(printerId), refetchInterval: 5000 });

  const change = useMutation({
    mutationFn: async ({ primary, current, next }: { primary: SpoolSlotRef; current?: SpoolSlotRef; next?: SpoolSlotRef }) => {
      if (current) await api.removeSpoolBackup(printerId, current);
      if (next) await api.setSpoolBackup(printerId, primary, next);
      return !!next;
    },
    onSuccess: (linked) => showToast(t(linked ? 'printers.spoolBackup.saved' : 'printers.spoolBackup.removed')),
    onError: (error: Error) => {
      const key = error instanceof ApiError ? ERROR_KEYS[error.code ?? ''] : undefined;
      showToast(t(`printers.spoolBackup.errors.${key ?? 'rejected'}`), 'error');
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey });
      void queryClient.invalidateQueries({ queryKey: ['printerStatus', printerId] });
    },
  });

  if (!data) return null;
  const { slots, links, free_choice: freeChoice } = data;

  const label = (slot: SpoolSlotRef) => `${getAmsLabel(slot.ams_id, slot.ams_id >= 128 ? 1 : 4)} ${slot.tray_id + 1}`;
  const linkOf = (primary: SpoolSlotRef) => links.find((link) => sameSlot(link.primary, primary));
  // Ein angeglichenes Fach meldet die Angaben der ersten Rolle. Gezeigt wird, was wirklich darin liegt.
  const real = (slot: SpoolBackupSlot): SpoolBackupSlot => {
    const link = links.find((entry) => sameSlot(entry.backup, slot));
    return link?.original ? { ...slot, ...link.original } : slot;
  };

  const rows = slots.flatMap((slot) => {
    const link = linkOf(slot);
    const others = slots.filter((other) => !sameSlot(other, slot) && other.material === slot.material);
    const choices = others.filter((other) => {
      if (link && sameSlot(link.backup, other)) return true;
      return !alike(slot, other) && !links.some((entry) => sameSlot(entry.backup, other));
    });
    const automatic = others.filter((other) => alike(slot, other) && !(link && sameSlot(link.backup, other)));
    return choices.length || automatic.length ? [{ slot, link, choices, automatic }] : [];
  });

  const inactive = (link: SpoolBackupLink | undefined) => !!link && !link.active;

  return (
    <section className="mt-6 pt-5 border-t" style={{ borderColor: 'var(--border-color)' }} data-testid="spool-backup">
      <h3 className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>
        {t('printers.spoolBackup.title')}
        <TrialBadge feature="spool_backup" />
      </h3>
      <p className="text-xs mt-1 mb-3" style={{ color: 'var(--text-secondary)' }}>
        {t(freeChoice ? 'printers.spoolBackup.hintFree' : 'printers.spoolBackup.hintMatched')}
      </p>
      {rows.length === 0 && (
        <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
          {t('printers.spoolBackup.noCandidates')}
        </p>
      )}
      <ul className="space-y-2">
        {rows.map(({ slot, link, choices, automatic }) => {
          const shown = real(slot);
          return (
            <li key={slotKey(slot)} className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1 items-center">
              <span className="flex items-center gap-2 min-w-0 text-sm" style={{ color: 'var(--text-primary)' }}>
                <span
                  className="w-4 h-4 rounded-full border border-black/20 flex-shrink-0"
                  style={{ backgroundColor: normalizeColor(shown.color) }}
                />
                <span className="truncate">
                  {label(slot)} · {shown.name}
                </span>
              </span>
              <select
                aria-label={t('printers.spoolBackup.choose', { slot: label(slot) })}
                value={link ? slotKey(link.backup) : ''}
                disabled={!canEdit || change.isPending || choices.length === 0}
                onChange={(event) =>
                  change.mutate({
                    primary: slot,
                    current: link?.backup,
                    next: choices.find((choice) => slotKey(choice) === event.target.value),
                  })
                }
                className="w-full min-h-11 sm:min-h-0 bg-bambu-dark-tertiary border border-bambu-dark-tertiary rounded-lg px-2 py-1.5 text-white text-sm disabled:opacity-60"
              >
                <option value="">{t('printers.spoolBackup.none')}</option>
                {choices.map((choice) => {
                  // Bei Rollen mit Bambu-Chip gibt der Chip die Angaben vor, sie lassen sich nicht angleichen.
                  const locked = !freeChoice && choice.has_chip && !(link && sameSlot(link.backup, choice));
                  const text = `${label(choice)} · ${real(choice).name}`;
                  return (
                    <option key={slotKey(choice)} value={slotKey(choice)} disabled={locked}>
                      {locked ? t('printers.spoolBackup.chipOption', { slot: text }) : text}
                    </option>
                  );
                })}
              </select>
              {automatic.length > 0 && (
                <p className="sm:col-start-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
                  {t('printers.spoolBackup.automatic', { slots: automatic.map(label).join(', ') })}
                </p>
              )}
              {inactive(link) && (
                <p className="sm:col-start-2 text-xs text-amber-600 dark:text-amber-400" role="status">
                  {t('printers.spoolBackup.inactive')}
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
