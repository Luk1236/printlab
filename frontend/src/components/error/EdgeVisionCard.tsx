import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Activity, Camera, Cpu, Download, Trash2, Upload, Zap } from 'lucide-react';
import { API_BASE, getAuthToken, request } from '../../api/core';
import { Button } from '../Button';
import { Card, CardContent } from '../Card';
import { useToast } from '../../contexts/ToastContext';

interface EdgeStatus {
  opencv_available: boolean;
  onnx_available: boolean;
  onnx_model_present: boolean;
  onnx_model_size_bytes?: number;
  onnx_active: boolean;
  active_engine: 'onnx' | 'opencv';
  default_threshold: number;
  metrics?: {
    frames_screened: number;
    failures_detected: number;
    vlm_escalations: number;
    vlm_escalations_saved: number;
    last_duration_ms: number;
    avg_duration_ms: number;
    sub_second_rate_pct: number;
  };
}

interface WatchStatusPayload {
  config: {
    enabled: boolean;
    interval_seconds: number;
    mode?: 'edge_fast' | 'edge_then_vlm' | 'vlm_only';
    edge_threshold?: number;
  };
}

interface PrinterOption {
  id: number;
  name: string;
}

interface LiveScreenResult {
  is_failure: boolean;
  duration_ms: number;
  stage1: {
    stage1_engine?: string;
    confidence?: number;
    chaos_score?: number;
    message?: string;
    debug_image_b64?: string;
    bounding_box?: number[] | null;
  };
}

interface EdgeVisionCardProps {
  canConfigure: boolean;
}

export function EdgeVisionCard({ canConfigure }: EdgeVisionCardProps) {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [selectedPrinterId, setSelectedPrinterId] = useState<number>(0);
  const [livePreview, setLivePreview] = useState<LiveScreenResult | null>(null);
  const [showUrlInstall, setShowUrlInstall] = useState(false);
  const [modelUrl, setModelUrl] = useState('');
  const [modelSha256, setModelSha256] = useState('');

  const catalogQuery = useQuery<{
    models: Array<{ id: string; name: string; default_url: string; sha256: string | null }>;
  }>({
    queryKey: ['edge-vision-catalog'],
    queryFn: () => request('/error-help/edge/models/catalog'),
    enabled: showUrlInstall,
    staleTime: 60000,
  });

  const installUrlMutation = useMutation({
    mutationFn: () =>
      request('/error-help/edge/model/install', {
        method: 'POST',
        body: JSON.stringify({
          url: modelUrl,
          expected_sha256: modelSha256.trim() || null,
        }),
      }),
    onSuccess: () => {
      showToast(isDe ? 'ONNX-Modell per HTTPS installiert' : 'ONNX model installed from URL', 'success');
      setShowUrlInstall(false);
      queryClient.invalidateQueries({ queryKey: ['edge-vision-status'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Installation fehlgeschlagen', 'error');
    },
  });

  const edgeQuery = useQuery<EdgeStatus>({
    queryKey: ['edge-vision-status'],
    queryFn: () => request('/error-help/edge/status'),
    refetchInterval: 15000,
    staleTime: 5000,
  });

  const watchQuery = useQuery<WatchStatusPayload>({
    queryKey: ['ai-watch'],
    queryFn: () => request('/error-help/ai-watch'),
    staleTime: 10000,
  });

  const printersQuery = useQuery<PrinterOption[]>({
    queryKey: ['printers'],
    queryFn: () => request('/printers'),
    staleTime: 30000,
  });

  const printersList = printersQuery.data ?? [];
  const activePrinterId = selectedPrinterId || printersList[0]?.id || 0;

  const liveScreenMutation = useMutation({
    mutationFn: (pid: number) =>
      request<LiveScreenResult>(`/error-help/edge/screen-printer/${pid}`, { method: 'POST' }),
    onSuccess: (res) => {
      setLivePreview(res);
      queryClient.invalidateQueries({ queryKey: ['edge-vision-status'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Live-Kamera-Prüfung fehlgeschlagen', 'error');
    },
  });

  const saveModeMutation = useMutation({
    mutationFn: (payload: {
      enabled?: boolean;
      mode?: 'edge_fast' | 'edge_then_vlm' | 'vlm_only';
      interval_seconds?: number;
      edge_threshold?: number;
    }) =>
      request('/error-help/ai-watch', {
        method: 'PUT',
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      showToast(isDe ? 'Blitz-Überwachung aktualisiert' : 'Edge watch updated', 'success');
      queryClient.invalidateQueries({ queryKey: ['ai-watch'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Speichern fehlgeschlagen', 'error');
    },
  });

  const deleteModelMutation = useMutation({
    mutationFn: () => request('/error-help/edge/model', { method: 'DELETE' }),
    onSuccess: () => {
      showToast(isDe ? 'ONNX-Modell entfernt (OpenCV aktiv)' : 'ONNX model deleted', 'success');
      queryClient.invalidateQueries({ queryKey: ['edge-vision-status'] });
    },
  });

  const handleModelUpload = async (file: File) => {
    try {
      const formData = new FormData();
      formData.append('file', file);
      const headers: Record<string, string> = {};
      const token = getAuthToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await fetch(`${API_BASE}/error-help/edge/model`, {
        method: 'POST',
        credentials: 'include',
        headers,
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      showToast(isDe ? 'ONNX-Modell aktiviert' : 'ONNX model activated', 'success');
      queryClient.invalidateQueries({ queryKey: ['edge-vision-status'] });
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : 'Upload fehlgeschlagen', 'error');
    }
  };

  const status = edgeQuery.data;
  const watchCfg = watchQuery.data?.config;
  const mode = watchCfg?.mode ?? 'vlm_only';
  const metrics = status?.metrics;

  return (
    <Card className="mb-6">
      <CardContent className="p-4 sm:p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-white flex items-center gap-2">
              <Zap className="w-4 h-4 text-bambu-green" />
              {isDe
                ? 'Obico-Speed: < 1s Edge-Fehlererkennung (OpenCV / ONNX)'
                : 'Obico-Speed: < 1s Edge Defect Detection (OpenCV / ONNX)'}
            </h2>
            <p className="text-xs text-bambu-gray mt-1">
              {isDe
                ? 'Erkennt Spaghetti & Fehldrucke lokal in unter 50 ms auf der CPU und spart langsame VLM-Läufe, bis wirklich ein Verdacht vorliegt.'
                : 'Screens frames locally in under 50 ms on CPU and only escalates to VLM when a failure is suspected.'}
            </p>
          </div>
          <span
            className={`text-xs font-medium px-2.5 py-1 rounded-full border ${
              status?.onnx_active
                ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                : 'bg-sky-500/15 border-sky-500/40 text-sky-300'
            }`}
          >
            {status?.onnx_active ? 'ONNX-Modell aktiv (< 1s)' : 'OpenCV-Entropie aktiv (< 50 ms)'}
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="rounded-lg bg-bambu-dark border border-bambu-dark-tertiary p-2.5">
            <div className="text-bambu-gray">Ø Analysezeit</div>
            <div className="text-sm font-semibold text-white tabular-nums mt-0.5">
              {metrics ? `${metrics.avg_duration_ms.toFixed(1)} ms` : '–'}
            </div>
          </div>
          <div className="rounded-lg bg-bambu-dark border border-bambu-dark-tertiary p-2.5">
            <div className="text-bambu-gray">Unter 1 Sekunde</div>
            <div className="text-sm font-semibold text-bambu-green tabular-nums mt-0.5">
              {metrics ? `${metrics.sub_second_rate_pct.toFixed(0)} %` : '100 %'}
            </div>
          </div>
          <div className="rounded-lg bg-bambu-dark border border-bambu-dark-tertiary p-2.5">
            <div className="text-bambu-gray">Geprüfte Bilder</div>
            <div className="text-sm font-semibold text-white tabular-nums mt-0.5">
              {metrics?.frames_screened ?? 0}
            </div>
          </div>
          <div className="rounded-lg bg-bambu-dark border border-bambu-dark-tertiary p-2.5">
            <div className="text-bambu-gray">Gesparte VLM-Läufe</div>
            <div className="text-sm font-semibold text-white tabular-nums mt-0.5">
              {metrics?.vlm_escalations_saved ?? 0}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="flex flex-col gap-1 text-bambu-gray-light">
              <span>Modus der Dauerüberwachung</span>
              <select
                value={mode}
                disabled={!canConfigure || saveModeMutation.isPending}
                onChange={(e) =>
                  saveModeMutation.mutate({
                    mode: e.target.value as 'edge_fast' | 'edge_then_vlm' | 'vlm_only',
                  })
                }
                className="rounded-lg bg-bambu-dark border border-bambu-dark-tertiary px-2.5 py-1.5 text-sm text-white"
              >
                <option value="edge_fast">Blitz-Edge (&lt; 1s, rein lokal)</option>
                <option value="edge_then_vlm">Edge (&lt; 1s) + VLM nur bei Verdacht</option>
                <option value="vlm_only">Nur Vision-LLM (klassisch)</option>
              </select>
            </label>

            <label className="flex flex-col gap-1 text-bambu-gray-light">
              <span>Edge-Schwelle ({((watchCfg?.edge_threshold ?? 0.65) * 100).toFixed(0)} %)</span>
              <input
                type="range"
                min={30}
                max={95}
                step={5}
                disabled={!canConfigure}
                defaultValue={Math.round((watchCfg?.edge_threshold ?? 0.65) * 100)}
                onMouseUp={(e) =>
                  saveModeMutation.mutate({ edge_threshold: Number((e.target as HTMLInputElement).value) / 100 })
                }
                className="accent-bambu-green"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {printersList.length > 0 && (
              <div className="flex items-center gap-1.5">
                <select
                  value={activePrinterId}
                  onChange={(e) => setSelectedPrinterId(Number(e.target.value))}
                  className="rounded-lg bg-bambu-dark border border-bambu-dark-tertiary px-2 py-1.5 text-xs text-white"
                >
                  {printersList.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!activePrinterId || liveScreenMutation.isPending}
                  onClick={() => activePrinterId && liveScreenMutation.mutate(activePrinterId)}
                >
                  <Camera className="w-3.5 h-3.5" />
                  Live testen (&lt; 1s)
                </Button>
              </div>
            )}
            {canConfigure && (
              <>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".onnx"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleModelUpload(f);
                  }}
                />
                <Button size="sm" variant="secondary" onClick={() => fileRef.current?.click()}>
                  <Upload className="w-3.5 h-3.5" />
                  ONNX-Modell laden
                </Button>
                <Button size="sm" variant="secondary" onClick={() => setShowUrlInstall((v) => !v)}>
                  <Download className="w-3.5 h-3.5" />
                  {isDe ? 'Per URL installieren' : 'Install from URL'}
                </Button>
                {status?.onnx_model_present && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => deleteModelMutation.mutate()}
                    title="ONNX-Modell entfernen"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </Button>
                )}
                <Button
                  size="sm"
                  disabled={saveModeMutation.isPending}
                  onClick={() =>
                    saveModeMutation.mutate({
                      enabled: true,
                      mode: 'edge_fast',
                      interval_seconds: 15,
                    })
                  }
                >
                  <Activity className="w-3.5 h-3.5" />
                  {watchCfg?.enabled && mode === 'edge_fast'
                    ? 'Blitz-Schutz aktiv (15s)'
                    : 'Blitz-Überwachung aktivieren (15s)'}
                </Button>
              </>
            )}
            {!status?.onnx_available && (
              <span className="inline-flex items-center gap-1 text-[11px] text-bambu-gray">
                <Cpu className="w-3 h-3" />
                onnxruntime optional
              </span>
            )}
          </div>
        </div>

        {showUrlInstall && canConfigure && (
          <div className="p-3 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary space-y-2.5 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {(catalogQuery.data?.models ?? []).map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => {
                    setModelUrl(preset.default_url);
                    setModelSha256(preset.sha256 ?? '');
                  }}
                  className="px-2 py-1 rounded bg-bambu-dark-secondary hover:bg-bambu-dark-tertiary border border-bambu-dark-tertiary text-gray-200 transition"
                >
                  {preset.name}
                </button>
              ))}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                type="url"
                value={modelUrl}
                onChange={(e) => setModelUrl(e.target.value)}
                placeholder="https://.../spaghetti.onnx"
                className="sm:col-span-2 rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary px-2.5 py-1.5 text-white"
              />
              <input
                type="text"
                value={modelSha256}
                onChange={(e) => setModelSha256(e.target.value)}
                placeholder="SHA-256 (optional, 64 Hex)"
                className="rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary px-2.5 py-1.5 text-white font-mono"
              />
            </div>
            <div className="flex justify-end">
              <Button
                size="sm"
                disabled={!modelUrl.trim() || installUrlMutation.isPending}
                onClick={() => installUrlMutation.mutate()}
              >
                <Download className="w-3.5 h-3.5" />
                {isDe ? 'Modell herunterladen & aktivieren' : 'Download & activate model'}
              </Button>
            </div>
          </div>
        )}

        {livePreview && (
          <div className="p-3 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className={livePreview.is_failure ? 'text-red-400 font-semibold' : 'text-emerald-400 font-semibold'}>
                {livePreview.is_failure ? 'Fehldruck-Verdacht erkannt' : 'Schichtbild unauffällig'} ({livePreview.duration_ms} ms)
              </span>
              <span className="text-bambu-gray">
                Engine: {livePreview.stage1?.stage1_engine} · Score: {(livePreview.stage1?.chaos_score ?? livePreview.stage1?.confidence ?? 0).toFixed(2)}
                {livePreview.stage1?.bounding_box ? ` · Box: [${livePreview.stage1.bounding_box.join(', ')}]` : ''}
              </span>
            </div>
            {livePreview.stage1?.debug_image_b64 && (
              <img
                src={livePreview.stage1.debug_image_b64}
                alt="Edge-Vision Bounding-Box Vorschau"
                className="w-full max-w-md rounded-lg border border-bambu-dark-tertiary"
              />
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
