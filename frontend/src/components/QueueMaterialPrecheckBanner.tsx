import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, CheckCircle2, Download } from 'lucide-react';
import { API_BASE, getAuthToken, request } from '../api/core';
import { Button } from './Button';
import { useToast } from '../contexts/ToastContext';

interface MaterialRequirementRow {
  material: string;
  required_grams: number;
  available_grams: number;
  deficit_grams: number;
  status: 'ok' | 'low' | 'shortage';
}

interface QueueMaterialPrecheckReport {
  queued_jobs_count: number;
  ready_for_overnight: boolean;
  shortages_count: number;
  materials: MaterialRequirementRow[];
}

export function QueueMaterialPrecheckBanner() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();

  const { data } = useQuery<QueueMaterialPrecheckReport>({
    queryKey: ['queue-material-precheck'],
    queryFn: () => request('/queue-precheck'),
    refetchInterval: 30000,
    staleTime: 10000,
  });

  if (!data || data.queued_jobs_count === 0) {
    return null;
  }

  const downloadReorderCsv = async () => {
    try {
      const headers: Record<string, string> = {};
      const token = getAuthToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await fetch(`${API_BASE}/queue-precheck/reorder.csv`, {
        credentials: 'include',
        headers,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'queue_material_nachbestellung.csv';
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : 'Export fehlgeschlagen', 'error');
    }
  };

  const issues = data.materials.filter((m) => m.status !== 'ok');

  return (
    <div
      className={`mb-3 px-3.5 py-2.5 rounded-xl border text-xs flex flex-wrap items-center justify-between gap-2 ${
        data.ready_for_overnight && issues.length === 0
          ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-200'
          : data.shortages_count > 0
            ? 'bg-red-500/10 border-red-500/30 text-red-200'
            : 'bg-amber-500/10 border-amber-500/30 text-amber-200'
      }`}
    >
      <div className="flex flex-wrap items-center gap-2">
        {data.ready_for_overnight && issues.length === 0 ? (
          <>
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>
              {isDe
                ? `Material-Check: Bestand für alle ${data.queued_jobs_count} Aufträge ausreichend (${data.materials
                    .map((m) => `${m.material}: ${Math.round(m.required_grams)}g/${Math.round(m.available_grams)}g`)
                    .join(', ')})`
                : `Material check OK for ${data.queued_jobs_count} queued jobs`}
            </span>
          </>
        ) : (
          <>
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>
              {isDe ? 'Material-Engpass in Warteschlange: ' : 'Queue material shortage: '}
              {issues
                .map((m) =>
                  m.deficit_grams > 0
                    ? `${m.material} fehlt ${Math.round(m.deficit_grams)} g`
                    : `${m.material} knapp (${Math.round(m.available_grams)} g frei)`,
                )
                .join(' · ')}
            </span>
          </>
        )}
      </div>

      {issues.length > 0 && (
        <Button size="sm" variant="secondary" onClick={() => void downloadReorderCsv()}>
          <Download className="w-3.5 h-3.5" />
          {isDe ? 'Nachbestellliste (CSV)' : 'Reorder CSV'}
        </Button>
      )}
    </div>
  );
}
