import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Usb } from 'lucide-react';

import { api } from '../../api/client';
import type { ExternalBackupStatus } from '../../api/forkApi';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { Button } from '../Button';
import { Card, CardContent, CardHeader } from '../Card';

const gigabytes = (bytes: number) => Math.round(bytes / 1e9);

/** Tägliche Sicherung auf USB-Stick, Festplatte oder NAS: Datenträger wählen und sofort ausprobieren. */
export function ExternalBackupCard() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const allowed = hasPermission('settings:backup');
  const [picked, setPicked] = useState('');
  const { data } = useQuery({ queryKey: ['externalBackup'], queryFn: api.getExternalBackup, enabled: allowed, retry: false });

  const onSuccess = (saved: ExternalBackupStatus) => {
    queryClient.setQueryData(['externalBackup'], saved);
    queryClient.invalidateQueries({ queryKey: ['setupStatus'] });
  };
  const onError = (error: Error) => showToast(error.message, 'error');
  const choose = useMutation({ mutationFn: (drive: string | null) => api.setExternalBackup(drive), onSuccess, onError });
  const run = useMutation({
    mutationFn: () => api.runExternalBackup(),
    onSuccess: (saved) => {
      onSuccess(saved);
      if (saved.last?.ok) showToast(isDe ? 'Sicherung geschrieben und geprüft' : 'Backup written and verified', 'success');
      else showToast(saved.last?.detail ?? (isDe ? 'Sicherung fehlgeschlagen' : 'Backup failed'), 'error');
    },
    onError,
  });
  if (!data) return null;
  const busy = choose.isPending || run.isPending;
  const drive = picked || data.drives[0]?.path || '';

  return (
    <Card id="card-external-backup" className="mb-6">
      <CardHeader>
        <h2 className="text-base font-semibold text-white flex items-center gap-2">
          <Usb className="w-5 h-5 text-bambu-green" />
          {isDe ? 'Sicherung auf USB-Stick oder NAS' : 'Backup to USB drive or NAS'}
        </h2>
      </CardHeader>
      <CardContent className="space-y-3 text-sm text-white">
        <p className="text-xs text-bambu-gray">
          {isDe
            ? 'Jede Nacht eine geprüfte Kopie auf einen anderen Datenträger, die letzten sieben bleiben. So überstehen deine Daten einen Ausfall der SD-Karte. Die Kopie ist nicht verschlüsselt.'
            : 'A verified copy to another drive every night, keeping the last seven. Your data then survives an SD card failure. The copy is not encrypted.'}
        </p>
        {data.target ? (
          <>
            <p className="break-all">
              {data.target}
              {!data.reachable && (
                <span role="alert" className="block text-red-700 dark:text-red-400">
                  {isDe ? 'Nicht erreichbar. Ist der Datenträger eingesteckt?' : 'Not reachable. Is the drive plugged in?'}
                </span>
              )}
            </p>
            {data.last && (
              <p className={`text-xs ${data.last.ok ? 'text-bambu-green' : 'text-red-700 dark:text-red-400'}`}>
                {new Date(data.last.at).toLocaleString(i18n.language)}
                {': '}
                {data.last.ok ? (isDe ? 'gesichert und geprüft' : 'saved and verified') : data.last.detail}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" disabled={busy || !data.reachable} onClick={() => run.mutate()}>
                {run.isPending ? (isDe ? 'Sichert …' : 'Backing up …') : isDe ? 'Jetzt sichern' : 'Back up now'}
              </Button>
              {data.source === 'app' ? (
                <Button size="sm" variant="secondary" disabled={busy} onClick={() => choose.mutate(null)}>
                  {isDe ? 'Ausschalten' : 'Switch off'}
                </Button>
              ) : (
                <p className="self-center text-xs text-bambu-gray">
                  {isDe ? 'Fest eingetragen in ~/.config/printlab.env' : 'Fixed in ~/.config/printlab.env'}
                </p>
              )}
            </div>
          </>
        ) : data.drives.length === 0 ? (
          <p>
            {isDe
              ? 'Kein Datenträger gefunden. Stecke einen USB-Stick an und hänge ihn unter /media oder /mnt ein, dann erscheint er hier.'
              : 'No drive found. Plug in a USB drive and mount it under /media or /mnt, and it will show up here.'}
          </p>
        ) : (
          <div className="flex flex-wrap gap-2">
            <select
              aria-label={isDe ? 'Datenträger' : 'Drive'}
              value={drive}
              onChange={(event) => setPicked(event.target.value)}
              className="min-w-0 bg-bambu-dark-tertiary border border-bambu-dark-tertiary rounded-lg px-2 py-1.5"
            >
              {data.drives.map((entry) => (
                <option key={entry.path} value={entry.path}>
                  {`${entry.path} (${gigabytes(entry.free_bytes)} GB ${isDe ? 'frei' : 'free'})`}
                </option>
              ))}
            </select>
            <Button size="sm" disabled={busy} onClick={() => choose.mutate(drive)}>
              {isDe ? 'Hierhin sichern' : 'Back up here'}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
