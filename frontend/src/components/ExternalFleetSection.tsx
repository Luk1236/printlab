import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { CheckCircle2, Loader2, Pause, Play, Plus, Printer, Square, Trash2, Upload, WifiOff, X } from 'lucide-react';
import { API_BASE, getAuthToken, request } from '../api/core';
import { Button } from './Button';
import { Card, CardContent } from './Card';
import { useToast } from '../contexts/ToastContext';

type ExternalBackendType = 'moonraker' | 'prusalink' | 'creality' | 'octoprint';

export interface ExternalFleetPrinter {
  id: string;
  name: string;
  backend_type: ExternalBackendType;
  base_url: string;
  api_key_set?: boolean;
  connected: boolean;
  state: string;
  progress: number;
  bed_temp: number | null;
  nozzle_temp: number | null;
  current_file: string | null;
  remaining_seconds: number | null;
  error: string | null;
  camera_snapshot_url: string | null;
}

const BACKEND_BADGE: Record<ExternalBackendType, { label: string; cls: string }> = {
  moonraker: { label: 'Klipper / Voron', cls: 'bg-sky-500/20 text-sky-300 border-sky-500/30' },
  prusalink: { label: 'PrusaLink', cls: 'bg-orange-500/20 text-orange-300 border-orange-500/30' },
  creality: { label: 'Creality', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' },
  octoprint: { label: 'OctoPrint', cls: 'bg-violet-500/20 text-violet-300 border-violet-500/30' },
};

export function ExternalFleetSection() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [showAdd, setShowAdd] = useState(false);
  const [name, setName] = useState('');
  const [backendType, setBackendType] = useState<ExternalBackendType>('moonraker');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [testResult, setTestResult] = useState<{ reachable: boolean; error?: string | null } | null>(null);

  const fleetQuery = useQuery<{ printers: ExternalFleetPrinter[]; count: number }>({
    queryKey: ['external-printers-fleet'],
    queryFn: () => request('/external-printers/fleet/statuses'),
    refetchInterval: 10000,
    staleTime: 5000,
  });

  const testMutation = useMutation({
    mutationFn: () =>
      request<{ reachable: boolean; status: ExternalFleetPrinter }>('/external-printers/test', {
        method: 'POST',
        body: JSON.stringify({ name: name || 'Probe', backend_type: backendType, base_url: baseUrl, api_key: apiKey }),
      }),
    onSuccess: (res) => {
      setTestResult({ reachable: res.reachable, error: res.status.error });
    },
    onError: (err: unknown) => {
      setTestResult({ reachable: false, error: err instanceof Error ? err.message : 'Test fehlgeschlagen' });
    },
  });

  const addMutation = useMutation({
    mutationFn: () =>
      request('/external-printers', {
        method: 'POST',
        body: JSON.stringify({ name, backend_type: backendType, base_url: baseUrl, api_key: apiKey }),
      }),
    onSuccess: () => {
      showToast(isDe ? 'Externer Drucker hinzugefügt' : 'External printer added', 'success');
      setShowAdd(false);
      setName('');
      setBaseUrl('');
      setApiKey('');
      setTestResult(null);
      queryClient.invalidateQueries({ queryKey: ['external-printers-fleet'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Fehler beim Hinzufügen', 'error');
    },
  });

  const controlMutation = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'pause' | 'resume' | 'stop' }) =>
      request(`/external-printers/${encodeURIComponent(id)}/${action}`, { method: 'POST' }),
    onSuccess: (_res, vars) => {
      showToast(`${vars.action.toUpperCase()} gesendet`, 'success');
      queryClient.invalidateQueries({ queryKey: ['external-printers-fleet'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Befehl fehlgeschlagen', 'error');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => request(`/external-printers/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    onSuccess: () => {
      showToast(isDe ? 'Drucker entfernt' : 'Printer removed', 'success');
      queryClient.invalidateQueries({ queryKey: ['external-printers-fleet'] });
    },
  });

  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploadTargetId, setUploadTargetId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const handlePrintFileSelected = async (file: File) => {
    if (!uploadTargetId) return;
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append('file', file);
      const headers: Record<string, string> = {};
      const token = getAuthToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await fetch(`${API_BASE}/external-printers/${encodeURIComponent(uploadTargetId)}/print`, {
        method: 'POST',
        credentials: 'include',
        headers,
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      showToast(isDe ? `Druck gestartet: ${file.name}` : `Print started: ${file.name}`, 'success');
      queryClient.invalidateQueries({ queryKey: ['external-printers-fleet'] });
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : 'Druckstart fehlgeschlagen', 'error');
    } finally {
      setUploading(false);
      setUploadTargetId(null);
    }
  };

  const normalizedQuery = useQuery<{ printers: Array<{ id: string; ready_for_job: boolean }>; count: number; ready_count: number }>({
    queryKey: ['external-printers-normalized'],
    queryFn: () => request('/external-printers/normalized-statuses'),
    refetchInterval: 10000,
    staleTime: 5000,
  });

  const autoDispatchRef = useRef<HTMLInputElement>(null);

  const handleAutoDispatchSelected = async (file: File) => {
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append('file', file);
      const headers: Record<string, string> = {};
      const token = getAuthToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await fetch(`${API_BASE}/external-printers/dispatch-file`, {
        method: 'POST',
        credentials: 'include',
        headers,
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      showToast(
        isDe
          ? `Auto-Dispatch gestartet auf ${data.printer_name || 'Drucker'}: ${file.name}`
          : `Auto-dispatched to ${data.printer_name || 'printer'}: ${file.name}`,
        'success',
      );
      queryClient.invalidateQueries({ queryKey: ['external-printers-fleet'] });
      queryClient.invalidateQueries({ queryKey: ['external-printers-normalized'] });
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : 'Auto-Dispatch fehlgeschlagen', 'error');
    } finally {
      setUploading(false);
    }
  };

  const printers = fleetQuery.data?.printers ?? [];
  const readyCount = normalizedQuery.data?.ready_count ?? 0;

  return (
    <section className="mt-6 space-y-3" aria-label={isDe ? 'Gemischte Druckerflotte' : 'Mixed Printer Fleet'}>
      <input
        ref={fileInputRef}
        type="file"
        accept=".gcode,.bgcode,.gco,.3mf"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handlePrintFileSelected(f);
          e.target.value = '';
        }}
      />
      <input
        ref={autoDispatchRef}
        type="file"
        accept=".gcode,.bgcode,.gco,.3mf"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handleAutoDispatchSelected(f);
          e.target.value = '';
        }}
      />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Printer className="w-4 h-4 text-bambu-green" />
          <h2 className="text-sm font-semibold text-white">
            {isDe
              ? 'Gemischte Druckerflotte (Klipper / Voron / Prusa / Creality / OctoPrint)'
              : 'Mixed Fleet (Klipper / Voron / Prusa / Creality / OctoPrint)'}
          </h2>
          {printers.length > 0 && (
            <span className="text-xs px-2 py-0.5 rounded-full bg-bambu-dark-tertiary text-bambu-gray-light">
              {printers.length}
            </span>
          )}
          {readyCount > 0 && (
            <span className="text-xs px-2 py-0.5 rounded-full bg-bambu-green/20 text-bambu-green">
              {readyCount} {isDe ? 'frei' : 'ready'}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {readyCount > 0 && (
            <Button size="sm" variant="primary" disabled={uploading} onClick={() => autoDispatchRef.current?.click()}>
              <Play className="w-3.5 h-3.5" />
              Auto-Dispatch
            </Button>
          )}
          <Button size="sm" variant="secondary" onClick={() => setShowAdd(true)}>
            <Plus className="w-4 h-4" />
            {isDe ? 'Fremddrucker verbinden' : 'Add external printer'}
          </Button>
        </div>
      </div>

      {printers.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {printers.map((p) => {
            const badge = BACKEND_BADGE[p.backend_type] ?? BACKEND_BADGE.moonraker;
            return (
              <Card key={p.id}>
                <CardContent className="p-4 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                            p.connected ? 'bg-bambu-green' : 'bg-red-500'
                          }`}
                        />
                        <h3 className="font-semibold text-white truncate">{p.name}</h3>
                      </div>
                      <p className="text-xs text-bambu-gray truncate mt-0.5">{p.base_url}</p>
                    </div>
                    <span className={`text-[11px] font-medium px-2 py-0.5 rounded border shrink-0 ${badge.cls}`}>
                      {badge.label}
                    </span>
                  </div>

                  <div className="flex items-center justify-between text-xs text-bambu-gray-light">
                    <span className="font-medium">
                      {p.connected ? p.state : (
                        <span className="inline-flex items-center gap-1 text-red-400">
                          <WifiOff className="w-3.5 h-3.5" />
                          OFFLINE
                        </span>
                      )}
                    </span>
                    <div className="flex items-center gap-3 tabular-nums">
                      <span>Düse: {p.nozzle_temp != null ? `${p.nozzle_temp.toFixed(0)}°C` : '–'}</span>
                      <span>Bett: {p.bed_temp != null ? `${p.bed_temp.toFixed(0)}°C` : '–'}</span>
                    </div>
                  </div>

                  {p.current_file && (
                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-bambu-gray truncate">{p.current_file}</span>
                        <span className="text-white font-medium tabular-nums">{p.progress.toFixed(0)}%</span>
                      </div>
                      <div className="w-full h-1.5 rounded-full bg-bambu-dark overflow-hidden">
                        <div
                          className="h-full bg-bambu-green transition-all"
                          style={{ width: `${Math.min(100, Math.max(0, p.progress))}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {!p.connected && p.error && (
                    <p className="text-[11px] text-red-400/90 truncate" title={p.error}>
                      {p.error}
                    </p>
                  )}

                  <div className="flex items-center justify-between gap-2 pt-1 border-t border-bambu-dark-tertiary/60">
                    <div className="flex items-center gap-1.5">
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={!p.connected || uploading}
                        onClick={() => {
                          setUploadTargetId(p.id);
                          fileInputRef.current?.click();
                        }}
                        title={isDe ? 'G-Code / bgcode hochladen & drucken' : 'Upload & print'}
                      >
                        <Upload className="w-3.5 h-3.5" />
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={!p.connected || controlMutation.isPending}
                        onClick={() => controlMutation.mutate({ id: p.id, action: p.state === 'PAUSE' ? 'resume' : 'pause' })}
                        title={p.state === 'PAUSE' ? 'Fortsetzen' : 'Pause'}
                      >
                        {p.state === 'PAUSE' ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={!p.connected || controlMutation.isPending}
                        onClick={() => controlMutation.mutate({ id: p.id, action: 'stop' })}
                        title="Stopp"
                      >
                        <Square className="w-3.5 h-3.5" />
                      </Button>
                    </div>
                    <button
                      type="button"
                      onClick={() => deleteMutation.mutate(p.id)}
                      className="p-1.5 rounded hover:bg-bambu-dark-tertiary text-bambu-gray hover:text-red-400 transition-colors"
                      title={isDe ? 'Entfernen' : 'Remove'}
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {showAdd && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-bambu-dark-secondary border border-bambu-dark-tertiary rounded-xl w-full max-w-md p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-white">
                {isDe ? 'Externen Drucker hinzufügen' : 'Connect external printer'}
              </h3>
              <button
                type="button"
                onClick={() => setShowAdd(false)}
                className="p-1 rounded hover:bg-bambu-dark-tertiary text-bambu-gray"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3 text-sm">
              <label className="block space-y-1">
                <span className="text-xs text-bambu-gray-light">System / Protokoll</span>
                <select
                  value={backendType}
                  onChange={(e) => setBackendType(e.target.value as ExternalBackendType)}
                  className="w-full rounded-lg bg-bambu-dark border border-bambu-dark-tertiary px-3 py-2 text-white"
                >
                  <option value="moonraker">Voron / Klipper (Moonraker)</option>
                  <option value="prusalink">Prusa MK4 / Core One / XL (PrusaLink)</option>
                  <option value="creality">Creality K1 / K2 / Ender-3 V3 KE</option>
                  <option value="octoprint">OctoPrint (Marlin / Legacy)</option>
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-bambu-gray-light">Name</span>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="z. B. Voron 2.4 oder Prusa MK4S"
                  className="w-full rounded-lg bg-bambu-dark border border-bambu-dark-tertiary px-3 py-2 text-white"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-bambu-gray-light">LAN-URL</span>
                <input
                  type="url"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="http://192.168.1.50:7125"
                  className="w-full rounded-lg bg-bambu-dark border border-bambu-dark-tertiary px-3 py-2 text-white"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-bambu-gray-light">API-Schlüssel (optional)</span>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="X-Api-Key"
                  className="w-full rounded-lg bg-bambu-dark border border-bambu-dark-tertiary px-3 py-2 text-white"
                />
              </label>

              {testResult && (
                <div
                  className={`text-xs rounded-lg p-2.5 flex items-center gap-2 border ${
                    testResult.reachable
                      ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-300'
                      : 'bg-red-500/10 border-red-500/40 text-red-300'
                  }`}
                >
                  {testResult.reachable ? (
                    <>
                      <CheckCircle2 className="w-4 h-4 shrink-0" />
                      <span>Verbindung erfolgreich hergestellt.</span>
                    </>
                  ) : (
                    <span>Nicht erreichbar: {testResult.error || 'Keine Antwort'}</span>
                  )}
                </div>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="secondary"
                disabled={!baseUrl || testMutation.isPending}
                onClick={() => testMutation.mutate()}
              >
                {testMutation.isPending && <Loader2 className="w-4 h-4 animate-spin" />}
                Verbindung testen
              </Button>
              <Button
                type="button"
                disabled={!name.trim() || !baseUrl.trim() || addMutation.isPending}
                onClick={() => addMutation.mutate()}
              >
                Hinzufügen
              </Button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
