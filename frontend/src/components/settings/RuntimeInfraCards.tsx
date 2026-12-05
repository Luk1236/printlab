import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Cpu, Database } from 'lucide-react';
import { request } from '../../api/core';
import { Card, CardContent, CardHeader } from '../Card';

export interface DbMigrationStatusResponse {
  current_version: string | null;
  applied_count: number;
  pending_count: number;
}

export interface SlicerWorkerEntry {
  url: string;
  healthy: boolean;
  in_cooldown: boolean;
  consecutive_failures: number;
  avg_latency_ms: number;
  total_requests: number;
  total_failures: number;
}

export interface SlicerWorkerPoolResponse {
  workers: SlicerWorkerEntry[];
  count: number;
}

export function RuntimeInfraCards() {
  const { i18n } = useTranslation();
  const isDe = i18n.language?.toLowerCase().startsWith('de');

  const migrationsQuery = useQuery<DbMigrationStatusResponse>({
    queryKey: ['system-migrations'],
    queryFn: () => request('/system/migrations'),
    staleTime: 30_000,
    retry: false,
  });

  const workersQuery = useQuery<SlicerWorkerPoolResponse>({
    queryKey: ['slicer-workers'],
    queryFn: () => request('/slicer/workers'),
    staleTime: 15_000,
    retry: false,
  });

  if (!migrationsQuery.data && !workersQuery.data) {
    return null;
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4" data-testid="runtime-infra-cards">
      {migrationsQuery.data && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Database className="w-4 h-4 text-bambu-green" />
              <h3 className="text-sm font-semibold text-white">
                {isDe ? 'Schema-Migrationen' : 'Database Migrations'}
              </h3>
            </div>
          </CardHeader>
          <CardContent className="text-xs space-y-1.5">
            <div className="flex justify-between text-bambu-gray">
              <span>{isDe ? 'Aktuelle Version' : 'Current Version'}</span>
              <span className="font-mono text-white">{migrationsQuery.data.current_version ?? '—'}</span>
            </div>
            <div className="flex justify-between text-bambu-gray">
              <span>{isDe ? 'Angewendet / Ausstehend' : 'Applied / Pending'}</span>
              <span className="text-bambu-green font-medium">
                {migrationsQuery.data.applied_count} / {migrationsQuery.data.pending_count}
              </span>
            </div>
          </CardContent>
        </Card>
      )}

      {workersQuery.data && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-bambu-green" />
              <h3 className="text-sm font-semibold text-white">
                {isDe ? 'Slicer-Worker-Pool' : 'Slicer Worker Pool'}
              </h3>
            </div>
          </CardHeader>
          <CardContent className="text-xs space-y-1.5">
            {workersQuery.data.workers.length === 0 ? (
              <p className="text-bambu-gray">
                {isDe ? 'Kein externer Slicer-Sidecar konfiguriert.' : 'No external slicer worker configured.'}
              </p>
            ) : (
              workersQuery.data.workers.map((w) => (
                <div key={w.url} className="flex items-center justify-between gap-2">
                  <span className="font-mono text-white truncate">{w.url}</span>
                  <span className={`shrink-0 ${w.healthy && !w.in_cooldown ? 'text-bambu-green' : 'text-amber-400'}`}>
                    {w.in_cooldown ? 'Cooldown' : w.healthy ? 'OK' : 'Offline'} · {w.avg_latency_ms.toFixed(0)} ms
                  </span>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
