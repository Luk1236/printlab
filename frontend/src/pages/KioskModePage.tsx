import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  ArrowLeft,
  CheckCircle2,
  Flame,
  Lightbulb,
  Loader2,
  Lock,
  OctagonX,
  RefreshCw,
  Unlock,
} from 'lucide-react';
import { request } from '../api/core';
import { useToast } from '../contexts/ToastContext';

interface KioskPrinterStatus {
  id: number;
  name: string;
  model: string | null;
  state: string;
  progress_percent: number;
  nozzle_temp: number | null;
  bed_temp: number | null;
  current_layer: number;
  total_layers: number;
  current_job: string | null;
}

interface KioskStatusResponse {
  printers: KioskPrinterStatus[];
  total_printers: number;
  active_printing_count: number;
  attention_needed_count: number;
  sd_wear_guard: {
    active?: boolean;
    writes_saved?: number;
  };
}

interface QuickActionResponse {
  success: boolean;
  printer_id: number;
  action: string;
  message: string;
}

const STATE_LABELS: Record<string, [string, string]> = {
  IDLE: ['Bereit', 'Idle'],
  PREPARE: ['Bereitet vor', 'Preparing'],
  SLICING: ['Bereitet vor', 'Preparing'],
  RUNNING: ['Druckt', 'Printing'],
  PAUSE: ['Pausiert', 'Paused'],
  FINISH: ['Fertig', 'Finished'],
  FAILED: ['Abgebrochen', 'Failed'],
  OFFLINE: ['Nicht verbunden', 'Offline'],
};

const degrees = (value: number | null) => (value == null ? '–' : `${Math.round(value)}°C`);

export function KioskModePage() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [locked, setLocked] = useState(false);
  const [eStopConfirm, setEStopConfirm] = useState(false);

  const { data, isLoading, isFetching, refetch } = useQuery<KioskStatusResponse>({
    queryKey: ['kiosk-status'],
    queryFn: () => request('/kiosk/status'),
    refetchInterval: 5000,
    staleTime: 2500,
  });

  const printers = useMemo(() => data?.printers ?? [], [data?.printers]);
  useEffect(() => {
    if (printers.length > 0 && (selectedId === null || !printers.some((p) => p.id === selectedId))) {
      setSelectedId(printers[0].id);
    }
  }, [printers, selectedId]);

  const active = printers.find((p) => p.id === selectedId) ?? printers[0] ?? null;

  const actionMutation = useMutation({
    mutationFn: async (payload: {
      printerId: number;
      action: 'e_stop' | 'plate_clear' | 'toggle_light' | 'preheat' | 'ams_sync';
      preset?: string;
      confirmed?: boolean;
    }) =>
      request<QuickActionResponse>(`/kiosk/printers/${payload.printerId}/quick-action`, {
        method: 'POST',
        body: JSON.stringify({
          action: payload.action,
          preset: payload.preset,
          confirmed: payload.confirmed ?? false,
        }),
      }),
    onSuccess: (res) => {
      showToast(res.message, res.action === 'e_stop' ? 'warning' : 'success');
      if (res.action === 'e_stop') setEStopConfirm(false);
      queryClient.invalidateQueries({ queryKey: ['kiosk-status'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : isDe ? 'Aktion fehlgeschlagen' : 'Action failed', 'error');
    },
  });

  const handleExit = () => {
    if (window.history.length > 1) {
      window.history.back();
    } else {
      window.location.href = '/';
    }
  };

  const stateLabel = (state: string) => STATE_LABELS[state]?.[isDe ? 0 : 1] ?? state;

  const stateBadgeClass = (s: string) => {
    if (s === 'RUNNING') return 'bg-emerald-500/20 text-emerald-400';
    if (s === 'PAUSE' || s === 'FAILED' || s === 'OFFLINE') return 'bg-rose-500/20 text-rose-400';
    if (s === 'FINISH') return 'bg-sky-500/20 text-sky-400';
    return 'bg-white/10 text-gray-300';
  };

  return (
    <div className="min-h-screen bg-[#0c0e12] text-gray-100 p-4 md:p-6 select-none flex flex-col justify-between gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-[#151821] px-4 md:px-5 py-3.5 rounded-2xl border border-white/10">
        <div className="flex items-center gap-3 md:gap-4">
          <button
            type="button"
            onClick={handleExit}
            className="flex items-center gap-2 px-4 py-3 rounded-xl bg-white/5 hover:bg-white/10 active:scale-95 transition text-sm font-medium"
          >
            <ArrowLeft className="w-5 h-5" />
            {isDe ? 'Zurück' : 'Exit'}
          </button>
          <div>
            <h1 className="text-lg md:text-xl font-bold tracking-tight flex items-center gap-2">
              <Activity className="w-5 h-5 text-emerald-400" />
              PrintLab Kiosk
              {data && (
                <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-white/10 text-gray-300">
                  {data.active_printing_count}/{data.total_printers} {isDe ? 'aktiv' : 'active'}
                </span>
              )}
            </h1>
            <p className="text-xs text-gray-400">
              {isDe ? 'Touch-Modus · Live-Flottenstatus' : 'Touch mode · Live fleet status'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => void refetch()}
            className="flex items-center gap-2 px-3.5 py-3 rounded-xl bg-white/5 hover:bg-white/10 active:scale-95 transition text-sm font-medium"
            title={isDe ? 'Aktualisieren' : 'Refresh'}
          >
            <RefreshCw className={`w-4 h-4 ${isFetching ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            onClick={() => setLocked(!locked)}
            className={`flex items-center gap-2 px-4 py-3 rounded-xl text-sm font-semibold active:scale-95 transition ${
              locked ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40' : 'bg-white/5 hover:bg-white/10'
            }`}
          >
            {locked ? <Lock className="w-5 h-5" /> : <Unlock className="w-5 h-5" />}
            {locked ? (isDe ? 'Gesperrt' : 'Locked') : isDe ? 'Sperren' : 'Lock'}
          </button>
        </div>
      </div>

      {isLoading ? (
        <div className="flex-1 flex items-center justify-center bg-[#151821] rounded-3xl border border-white/10 min-h-[320px]">
          <Loader2 className="w-8 h-8 animate-spin text-emerald-400" />
        </div>
      ) : !active ? (
        <div className="flex-1 flex flex-col items-center justify-center bg-[#151821] rounded-3xl border border-white/10 min-h-[320px] p-6 text-center">
          <p className="text-lg font-semibold text-gray-200">
            {isDe ? 'Keine Drucker konfiguriert' : 'No printers configured'}
          </p>
          <p className="text-sm text-gray-400 mt-1">
            {isDe
              ? 'Füge einen Drucker auf der Drucker-Seite hinzu, um den Kiosk zu nutzen.'
              : 'Add a printer on the Printers page to use Kiosk mode.'}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 flex-1">
          <div className="lg:col-span-2 bg-[#151821] rounded-3xl p-6 border border-white/10 flex flex-col justify-between">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <div className="flex items-center gap-2.5 flex-wrap">
                  <span className="text-2xl md:text-3xl font-extrabold truncate">{active.name}</span>
                  <span className={`px-3 py-1 rounded-full text-xs font-bold ${stateBadgeClass(active.state)}`}>
                    {stateLabel(active.state)}
                  </span>
                </div>
                <p className="text-base md:text-lg text-gray-400 mt-1 truncate">
                  {active.current_job || (isDe ? 'Kein aktiver Druckauftrag' : 'No active print job')}
                </p>
              </div>
              <div className="text-right shrink-0">
                <span className="text-4xl md:text-5xl font-black text-emerald-400">
                  {Math.round(active.progress_percent)}%
                </span>
                {active.total_layers > 0 && (
                  <div className="text-xs text-gray-400 mt-1">
                    Layer {active.current_layer}/{active.total_layers}
                  </div>
                )}
              </div>
            </div>

            <div className="w-full h-7 bg-black/50 rounded-full overflow-hidden border border-white/5 my-5">
              <div
                className="h-full bg-gradient-to-r from-emerald-500 to-teal-400 rounded-full transition-all duration-500"
                style={{ width: `${Math.max(0, Math.min(100, active.progress_percent))}%` }}
              />
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 mb-5">
              <div className="bg-black/30 rounded-2xl p-4 border border-white/5">
                <div className="text-xs uppercase tracking-wider text-gray-400">{isDe ? 'Düse' : 'Nozzle'}</div>
                <div className="text-2xl md:text-3xl font-bold mt-1 text-orange-400">
                  {degrees(active.nozzle_temp)}
                </div>
              </div>
              <div className="bg-black/30 rounded-2xl p-4 border border-white/5">
                <div className="text-xs uppercase tracking-wider text-gray-400">{isDe ? 'Heizbett' : 'Bed'}</div>
                <div className="text-2xl md:text-3xl font-bold mt-1 text-sky-400">{degrees(active.bed_temp)}</div>
              </div>
              <div className="bg-black/30 rounded-2xl p-4 border border-white/5 col-span-2 sm:col-span-1">
                <div className="text-xs uppercase tracking-wider text-gray-400">{isDe ? 'Modell' : 'Model'}</div>
                <div className="text-lg md:text-xl font-bold mt-1 text-gray-200 truncate">
                  {active.model || 'PrintLab'}
                </div>
              </div>
            </div>

            {printers.length > 1 && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2 border-t border-white/5">
                {printers.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setSelectedId(p.id)}
                    className={`rounded-xl px-3 py-2.5 text-left border transition active:scale-95 ${
                      p.id === active.id
                        ? 'bg-emerald-500/15 border-emerald-500/50 text-white'
                        : 'bg-black/30 border-white/5 text-gray-300 hover:bg-white/5'
                    }`}
                  >
                    <div className="text-xs font-semibold truncate">{p.name}</div>
                    <div className="text-[11px] text-gray-400 mt-0.5 flex items-center justify-between">
                      <span>{stateLabel(p.state)}</span>
                      <span>{Math.round(p.progress_percent)}%</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-col gap-3">
            {eStopConfirm ? (
              <div className="bg-red-950/80 border-2 border-red-500 rounded-2xl p-4 flex flex-col gap-3">
                <p className="text-sm font-bold text-red-200 text-center">
                  {isDe
                    ? `Druck auf ${active.name} wirklich stoppen?`
                    : `Really stop the print on ${active.name}?`}
                </p>
                <p className="text-xs text-red-200/80 text-center">
                  {isDe
                    ? 'Er lässt sich nicht fortsetzen. Das ist kein Not-Halt: Der Drucker bleibt eingeschaltet.'
                    : 'It cannot be resumed. This is not an emergency stop: the printer stays powered on.'}
                </p>
                <div className="grid grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    disabled={locked || actionMutation.isPending}
                    onClick={() => actionMutation.mutate({ printerId: active.id, action: 'e_stop', confirmed: true })}
                    className="py-3 rounded-xl bg-red-600 hover:bg-red-500 font-black text-white disabled:opacity-50"
                  >
                    {isDe ? 'Ja, stoppen' : 'Yes, stop'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setEStopConfirm(false)}
                    className="py-3 rounded-xl bg-white/10 hover:bg-white/20 font-semibold text-gray-100"
                  >
                    {isDe ? 'Zurück' : 'Back'}
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                disabled={locked || actionMutation.isPending}
                onClick={() => setEStopConfirm(true)}
                className="flex-1 min-h-[76px] rounded-2xl bg-red-600 hover:bg-red-500 active:scale-95 disabled:opacity-40 transition flex items-center justify-center gap-3 font-black text-xl tracking-wide shadow-lg shadow-red-900/30"
              >
                <OctagonX className="w-7 h-7" />
                {isDe ? 'Druck stoppen' : 'Stop print'}
              </button>
            )}

            <button
              type="button"
              disabled={locked || actionMutation.isPending}
              onClick={() => actionMutation.mutate({ printerId: active.id, action: 'plate_clear' })}
              className="flex-1 min-h-[68px] rounded-2xl bg-emerald-600 hover:bg-emerald-500 active:scale-95 disabled:opacity-40 transition flex items-center justify-center gap-3 font-bold text-lg"
            >
              <CheckCircle2 className="w-6 h-6" />
              {isDe ? 'Bauplatte freigeben' : 'Plate Cleared'}
            </button>

            <div className="grid grid-cols-2 gap-3 flex-1">
              <button
                type="button"
                disabled={locked || actionMutation.isPending}
                onClick={() => actionMutation.mutate({ printerId: active.id, action: 'preheat', preset: 'PLA' })}
                className="min-h-[64px] rounded-2xl bg-amber-600/80 hover:bg-amber-600 active:scale-95 disabled:opacity-40 transition flex flex-col items-center justify-center gap-1 font-bold text-sm"
              >
                <Flame className="w-5 h-5" />
                PLA 220/55
              </button>
              <button
                type="button"
                disabled={locked || actionMutation.isPending}
                onClick={() => actionMutation.mutate({ printerId: active.id, action: 'preheat', preset: 'PETG' })}
                className="min-h-[64px] rounded-2xl bg-orange-600/80 hover:bg-orange-600 active:scale-95 disabled:opacity-40 transition flex flex-col items-center justify-center gap-1 font-bold text-sm"
              >
                <Flame className="w-5 h-5" />
                PETG 250/70
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3 flex-1">
              <button
                type="button"
                disabled={locked || actionMutation.isPending}
                onClick={() => actionMutation.mutate({ printerId: active.id, action: 'toggle_light' })}
                className="min-h-[64px] rounded-2xl bg-[#1f2430] hover:bg-[#2a3040] border border-white/10 active:scale-95 disabled:opacity-40 transition flex items-center justify-center gap-2 font-semibold text-sm"
              >
                <Lightbulb className="w-5 h-5 text-yellow-400" />
                {isDe ? 'Licht' : 'Light'}
              </button>
              <button
                type="button"
                disabled={locked || actionMutation.isPending}
                onClick={() => actionMutation.mutate({ printerId: active.id, action: 'ams_sync' })}
                className="min-h-[64px] rounded-2xl bg-[#1f2430] hover:bg-[#2a3040] border border-white/10 active:scale-95 disabled:opacity-40 transition flex items-center justify-center gap-2 font-semibold text-sm"
              >
                <RefreshCw className="w-5 h-5 text-sky-400" />
                {isDe ? 'AMS abrufen' : 'Refresh AMS'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
export default KioskModePage;
