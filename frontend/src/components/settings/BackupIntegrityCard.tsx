import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { CheckCircle2, HardDrive, ShieldAlert } from 'lucide-react';
import { request } from '../../api/core';
import { Card, CardContent, CardHeader } from '../Card';
import { Button } from '../Button';

interface BackupEntry {
  filename: string;
  size_bytes: number;
  created_at: string;
}

interface VerifyResult {
  ok: boolean;
  filename: string;
  zip_valid: boolean;
  entries_count: number;
  db_checked: string[];
  db_integrity: Record<string, string>;
  error: string | null;
}

export function BackupIntegrityCard() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const [lastResult, setLastResult] = useState<VerifyResult | null>(null);

  const backupsQuery = useQuery<{ backups: BackupEntry[] }>({
    queryKey: ['local-backups-list'],
    queryFn: () => request('/local-backup/backups'),
    staleTime: 15000,
  });

  const verifyMutation = useMutation({
    mutationFn: (filename: string) =>
      request<VerifyResult>(`/local-backup/backups/${encodeURIComponent(filename)}/verify`, {
        method: 'POST',
      }),
    onSuccess: (res) => setLastResult(res),
    onError: (err: unknown) =>
      setLastResult({
        ok: false,
        filename: '',
        zip_valid: false,
        entries_count: 0,
        db_checked: [],
        db_integrity: {},
        error: err instanceof Error ? err.message : 'Prüfung fehlgeschlagen',
      }),
  });

  const backups = backupsQuery.data?.backups ?? [];

  return (
    <Card className="mb-6">
      <CardHeader>
        <h2 className="text-base font-semibold text-white flex items-center gap-2">
          <HardDrive className="w-5 h-5 text-bambu-green" />
          {isDe ? 'Backup-Integritätsprüfung (ZIP & SQLite)' : 'Backup Integrity Verification (ZIP & SQLite)'}
        </h2>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-xs text-bambu-gray">
          {isDe
            ? 'Prüft gespeicherte Sicherungen auf CRC-Fehler und führt einen echten SQLite-Integritätscheck (PRAGMA integrity_check) durch.'
            : 'Verifies backup ZIP archives and runs SQLite PRAGMA integrity_check on contained databases.'}
        </p>

        {backups.length === 0 ? (
          <p className="text-xs text-bambu-gray">{isDe ? 'Keine lokalen Sicherungen gefunden.' : 'No local backups found.'}</p>
        ) : (
          <div className="space-y-2">
            {backups.slice(0, 5).map((b) => (
              <div
                key={b.filename}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary text-xs"
              >
                <div className="min-w-0">
                  <span className="font-mono text-white truncate">{b.filename}</span>
                  <span className="text-bambu-gray ml-2">
                    ({(b.size_bytes / (1024 * 1024)).toFixed(1)} MB)
                  </span>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={verifyMutation.isPending}
                  onClick={() => verifyMutation.mutate(b.filename)}
                >
                  {isDe ? 'Integrität prüfen' : 'Verify integrity'}
                </Button>
              </div>
            ))}
          </div>
        )}

        {lastResult && (
          <div
            className={`p-3 rounded-lg border text-xs flex items-start gap-2 ${
              lastResult.ok
                ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-300'
                : 'bg-red-500/10 border-red-500/40 text-red-300'
            }`}
          >
            {lastResult.ok ? (
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
            ) : (
              <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
            )}
            <div>
              {lastResult.ok ? (
                <span>
                  {lastResult.filename}: ZIP OK ({lastResult.entries_count} Dateien) · SQLite OK (
                  {lastResult.db_checked.join(', ') || 'keine DB'})
                </span>
              ) : (
                <span>Prüfung fehlgeschlagen: {lastResult.error || 'Integritätsfehler'}</span>
              )}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
