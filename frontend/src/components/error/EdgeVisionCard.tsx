import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  AlertTriangle,
  Camera,
  CheckCircle2,
  Cpu,
  Download,
  SlidersHorizontal,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Upload,
  Zap,
} from 'lucide-react';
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
  event_id?: string;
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

type EdgeAlertFeedback = 'true_positive' | 'false_positive' | null;

interface EdgeAlertEntry {
  event_id: string;
  printer_id: number | null;
  created_at: string;
  confidence: number;
  threshold: number;
  is_failure: boolean;
  engine: string;
  pattern_id: string | null;
  message: string;
  source: string;
  duration_ms: number | null;
  thumbnail_b64: string | null;
  feedback: EdgeAlertFeedback;
  feedback_at: string | null;
  note: string;
}

interface EdgeAlertsPayload {
  alerts: EdgeAlertEntry[];
  stats: {
    total: number;
    true_positives: number;
    false_positives: number;
    unreviewed: number;
    recommended_threshold: number | null;
    recommendation_reason: string | null;
  };
}

const SENSITIVITY_PRESETS = [
  { id: 'sensitive', labelDe: 'Sensibel (45 %)', labelEn: 'Sensitive (45%)', threshold: 0.45 },
  { id: 'standard', labelDe: 'Standard (65 %)', labelEn: 'Standard (65%)', threshold: 0.65 },
  { id: 'strict', labelDe: 'Streng (80 %)', labelEn: 'Strict (80%)', threshold: 0.80 },
] as const;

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
          expected_sha256: modelSha256.trim().toLowerCase(),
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
  const watchCfg = watchQuery.data?.config;
  const serverThreshold = watchCfg?.edge_threshold ?? 0.65;
  const [thresholdDraftPct, setThresholdDraftPct] = useState<number>(() => Math.round(serverThreshold * 100));

  useEffect(() => {
    setThresholdDraftPct(Math.round(serverThreshold * 100));
  }, [serverThreshold]);

  const alertsQuery = useQuery<EdgeAlertsPayload>({
    queryKey: ['edge-vision-alerts'],
    queryFn: () => request('/error-help/edge/alerts?limit=8'),
    staleTime: 10000,
  });

  const liveScreenMutation = useMutation({
    mutationFn: (pid: number) =>
      request<LiveScreenResult>(
        `/error-help/edge/screen-printer/${pid}?threshold=${(thresholdDraftPct / 100).toFixed(2)}`,
        { method: 'POST' },
      ),
    onSuccess: (res) => {
      setLivePreview(res);
      queryClient.invalidateQueries({ queryKey: ['edge-vision-status'] });
      queryClient.invalidateQueries({ queryKey: ['edge-vision-alerts'] });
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
      queryClient.invalidateQueries({ queryKey: ['edge-vision-alerts'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Speichern fehlgeschlagen', 'error');
    },
  });

  const feedbackMutation = useMutation({
    mutationFn: ({ eventId, feedback }: { eventId: string; feedback: EdgeAlertFeedback }) =>
      request(`/error-help/edge/alerts/${encodeURIComponent(eventId)}/feedback`, {
        method: 'POST',
        body: JSON.stringify({ feedback }),
      }),
    onSuccess: () => {
      showToast(isDe ? 'Feedback gespeichert' : 'Feedback saved', 'success');
      queryClient.invalidateQueries({ queryKey: ['edge-vision-alerts'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Feedback konnte nicht gespeichert werden', 'error');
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
  const mode = watchCfg?.mode ?? 'vlm_only';
  const metrics = status?.metrics;
  const alertsData = alertsQuery.data;
  const recentAlerts = alertsData?.alerts ?? [];
  const alertStats = alertsData?.stats;
  const printerNameMap = new Map(printersList.map((p) => [p.id, p.name]));

  const commitThresholdPct = (nextPct: number) => {
    const clamped = Math.max(20, Math.min(90, nextPct));
    setThresholdDraftPct(clamped);
    saveModeMutation.mutate({ edge_threshold: Number((clamped / 100).toFixed(2)) });
  };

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

            <div className="flex flex-col gap-1.5 text-bambu-gray-light">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1">
                  <SlidersHorizontal className="w-3.5 h-3.5 text-bambu-green" />
                  {isDe ? 'Empfindlichkeit / Edge-Schwelle' : 'Sensitivity / Edge threshold'} ({thresholdDraftPct} %)
                </span>
              </div>
              <input
                type="range"
                min={20}
                max={90}
                step={5}
                disabled={!canConfigure}
                value={thresholdDraftPct}
                aria-label={isDe ? 'Edge-Empfindlichkeit in Prozent' : 'Edge threshold percentage'}
                onChange={(e) => setThresholdDraftPct(Number(e.target.value))}
                onMouseUp={(e) => commitThresholdPct(Number((e.target as HTMLInputElement).value))}
                onTouchEnd={(e) => commitThresholdPct(Number((e.target as HTMLInputElement).value))}
                onKeyUp={(e) => commitThresholdPct(Number((e.target as HTMLInputElement).value))}
                className="accent-bambu-green w-48"
              />
              <div className="flex flex-wrap gap-1">
                {SENSITIVITY_PRESETS.map((preset) => {
                  const active = Math.abs(thresholdDraftPct - Math.round(preset.threshold * 100)) <= 2;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      disabled={!canConfigure || saveModeMutation.isPending}
                      onClick={() => commitThresholdPct(Math.round(preset.threshold * 100))}
                      className={`px-2 py-0.5 rounded text-[11px] border transition ${
                        active
                          ? 'bg-bambu-green/20 border-bambu-green/60 text-bambu-green font-medium'
                          : 'bg-bambu-dark border-bambu-dark-tertiary text-bambu-gray hover:text-white'
                      } disabled:opacity-50`}
                    >
                      {isDe ? preset.labelDe : preset.labelEn}
                    </button>
                  );
                })}
              </div>
            </div>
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
            {catalogQuery.isSuccess && (catalogQuery.data?.models ?? []).length === 0 && (
              <p className="text-bambu-gray">
                {isDe
                  ? 'Noch kein geprüftes Modell hinterlegt. Eigene .onnx-Datei per HTTPS-Adresse installieren, am besten mit SHA-256-Prüfsumme.'
                  : 'No verified model listed yet. Install your own .onnx file from an HTTPS URL, ideally with its SHA-256 checksum.'}
              </p>
            )}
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
                placeholder="SHA-256 (Pflicht, 64 Hex)"
                className="rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary px-2.5 py-1.5 text-white font-mono"
              />
            </div>
            <div className="flex justify-end">
              <Button
                size="sm"
                disabled={!modelUrl.trim() || !/^[0-9a-fA-F]{64}$/.test(modelSha256.trim()) || installUrlMutation.isPending}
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

        {(recentAlerts.length > 0 || alertStats?.recommendation_reason) && (
          <div className="pt-3 border-t border-bambu-dark-tertiary space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-medium text-white flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                {isDe ? 'Warnbild-Verlauf & Kalibrierungs-Feedback' : 'Alert Snapshot History & Feedback'}
              </div>
              {alertStats && (
                <div className="text-[11px] text-bambu-gray">
                  {isDe
                    ? `${alertStats.true_positives} echte Fehler · ${alertStats.false_positives} Fehlalarme`
                    : `${alertStats.true_positives} true · ${alertStats.false_positives} false alarms`}
                </div>
              )}
            </div>

            {alertStats?.recommended_threshold != null &&
              alertStats.recommendation_reason &&
              Math.abs(alertStats.recommended_threshold - serverThreshold) >= 0.02 && (
                <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-200">
                  <span>{alertStats.recommendation_reason}</span>
                  {canConfigure && (
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={saveModeMutation.isPending}
                      onClick={() =>
                        commitThresholdPct(Math.round((alertStats.recommended_threshold ?? 0.65) * 100))
                      }
                    >
                      {isDe
                        ? `Schwelle auf ${Math.round(alertStats.recommended_threshold * 100)} % setzen`
                        : `Apply ${Math.round(alertStats.recommended_threshold * 100)}%`}
                    </Button>
                  )}
                </div>
              )}

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {recentAlerts.slice(0, 6).map((alert) => {
                const printerLabel =
                  alert.printer_id != null
                    ? printerNameMap.get(alert.printer_id) ?? `#${alert.printer_id}`
                    : isDe
                      ? 'Upload'
                      : 'Upload';
                const nextTp = alert.feedback === 'true_positive' ? null : 'true_positive';
                const nextFp = alert.feedback === 'false_positive' ? null : 'false_positive';
                return (
                  <div
                    key={alert.event_id}
                    className="rounded-lg bg-bambu-dark border border-bambu-dark-tertiary p-2 space-y-2"
                  >
                    {alert.thumbnail_b64 ? (
                      <img
                        src={alert.thumbnail_b64}
                        alt={`Edge-Snapshot ${printerLabel}`}
                        className="w-full h-28 object-cover rounded border border-bambu-dark-tertiary"
                      />
                    ) : (
                      <div className="w-full h-28 rounded bg-bambu-dark-secondary flex items-center justify-center text-bambu-gray/60">
                        {isDe ? 'Kein Vorschaubild' : 'No preview'}
                      </div>
                    )}
                    <div className="flex items-center justify-between gap-1 text-[11px]">
                      <span className="text-white font-medium truncate">{printerLabel}</span>
                      <span
                        className={`px-1.5 py-0.5 rounded font-medium ${
                          alert.is_failure
                            ? 'bg-red-500/20 text-red-300'
                            : 'bg-emerald-500/15 text-emerald-300'
                        }`}
                      >
                        {alert.is_failure ? (isDe ? 'Verdacht' : 'Suspect') : 'OK'} · {Math.round(alert.confidence * 100)} %
                      </span>
                    </div>
                    <div className="flex items-center justify-between gap-1 text-[10px] text-bambu-gray">
                      <span>{alert.engine}</span>
                      <span>{new Date(alert.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                    </div>
                    {canConfigure && (
                      <div className="grid grid-cols-2 gap-1.5 pt-1">
                        <button
                          type="button"
                          disabled={feedbackMutation.isPending}
                          onClick={() => feedbackMutation.mutate({ eventId: alert.event_id, feedback: nextTp })}
                          className={`inline-flex items-center justify-center gap-1 px-2 py-1 rounded text-[11px] border transition ${
                            alert.feedback === 'true_positive'
                              ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-300 font-medium'
                              : 'bg-bambu-dark-secondary border-bambu-dark-tertiary text-bambu-gray hover:text-white'
                          }`}
                        >
                          {alert.feedback === 'true_positive' ? (
                            <CheckCircle2 className="w-3 h-3" />
                          ) : (
                            <ThumbsUp className="w-3 h-3" />
                          )}
                          {isDe ? 'Echter Fehler' : 'True failure'}
                        </button>
                        <button
                          type="button"
                          disabled={feedbackMutation.isPending}
                          onClick={() => feedbackMutation.mutate({ eventId: alert.event_id, feedback: nextFp })}
                          className={`inline-flex items-center justify-center gap-1 px-2 py-1 rounded text-[11px] border transition ${
                            alert.feedback === 'false_positive'
                              ? 'bg-amber-500/20 border-amber-500/50 text-amber-300 font-medium'
                              : 'bg-bambu-dark-secondary border-bambu-dark-tertiary text-bambu-gray hover:text-white'
                          }`}
                        >
                          <ThumbsDown className="w-3 h-3" />
                          {isDe ? 'Fehlalarm' : 'False alarm'}
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
