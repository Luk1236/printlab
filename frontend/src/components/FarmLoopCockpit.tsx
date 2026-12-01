import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { ShieldAlert, ShieldCheck, Unlock } from 'lucide-react';
import { request } from '../api/core';
import { maintenanceWearApi } from '../api/hardware_endpoints';
import { Button } from './Button';
import { useToast } from '../contexts/ToastContext';
import type { AutoPlateChange } from '../api/client';

export interface FarmLoopStats {
  printer_id: number;
  total_cycles: number;
  successful_cycles: number;
  failed_cycles: number;
  consecutive_failures: number;
  locked_out: boolean;
  lockout_reason: string;
  last_cycle_seconds: number | null;
  avg_cycle_seconds: number | null;
}

export type ExtendedAutoPlateChange = AutoPlateChange & {
  mode?: 'plate_changer' | 'toolhead_sweep' | 'gpio_ejector';
  cooldown_dwell_seconds?: number;
  max_eject_retries?: number;
  max_consecutive_failures?: number;
  loop_stats?: FarmLoopStats;
};

interface FarmLoopCockpitProps {
  printerId: number;
  autoPlateChange: ExtendedAutoPlateChange | null;
  canControl: boolean;
  onModeChange: (mode: 'plate_changer' | 'toolhead_sweep' | 'gpio_ejector') => void;
  disabled?: boolean;
}

export function FarmLoopCockpit({
  printerId,
  autoPlateChange,
  canControl,
  onModeChange,
  disabled,
}: FarmLoopCockpitProps) {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const presetMutation = useMutation({
    mutationFn: () =>
      request(`/printers/${printerId}/hardware/auto-plate-change/preset/farm-24-7`, { method: 'POST' }),
    onSuccess: () => {
      showToast(isDe ? '24/7-Farm-Schutz aktiviert' : '24/7 Farm Preset enabled', 'success');
      queryClient.invalidateQueries({ queryKey: ['hardwareStatus', printerId] });
    },
    onError: (err: unknown) => showToast(err instanceof Error ? err.message : 'Fehler', 'error'),
  });

  const resetMutation = useMutation({
    mutationFn: () =>
      request(`/printers/${printerId}/hardware/auto-plate-change/reset-lockout`, { method: 'POST' }),
    onSuccess: () => {
      showToast(isDe ? 'Schutzsperre aufgehoben' : 'Lockout reset', 'success');
      queryClient.invalidateQueries({ queryKey: ['hardwareStatus', printerId] });
    },
    onError: (err: unknown) => showToast(err instanceof Error ? err.message : 'Fehler', 'error'),
  });

  const stats = autoPlateChange?.loop_stats;
  const lockedOut = Boolean(stats?.locked_out);
  const mode = autoPlateChange?.mode ?? 'plate_changer';

  // Der Werkzeugkopf-Auswurf ist ab Werk aus und hat einen eigenen Freigabeschalter.
  const ejectorQuery = useQuery({
    queryKey: ['ejectorConfig'],
    queryFn: () => maintenanceWearApi.getEjectorConfig(),
    enabled: mode === 'toolhead_sweep',
  });
  const ejectorMutation = useMutation({
    mutationFn: (enabled: boolean) => maintenanceWearApi.updateEjectorConfig({ enabled }),
    onSuccess: (_data, enabled) => {
      const de = enabled ? 'Werkzeugkopf-Auswurf freigegeben' : 'Werkzeugkopf-Auswurf gesperrt';
      const en = enabled ? 'Toolhead eject enabled' : 'Toolhead eject disabled';
      showToast(isDe ? de : en, 'success');
      queryClient.invalidateQueries({ queryKey: ['ejectorConfig'] });
    },
    onError: (err: unknown) => showToast(err instanceof Error ? err.message : 'Fehler', 'error'),
  });
  const ejectorEnabled = Boolean(ejectorQuery.data?.enabled);

  return (
    <div className="mt-2 pt-2 border-t border-bambu-dark-tertiary/60 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-bambu-gray">
            <span>{isDe ? 'Auswurf-Modus:' : 'Eject mode:'}</span>
            <select
              value={mode}
              disabled={!canControl || disabled}
              onChange={(e) => onModeChange(e.target.value as 'plate_changer' | 'toolhead_sweep' | 'gpio_ejector')}
              className="rounded bg-bambu-dark border border-bambu-dark-tertiary px-2 py-1 text-white"
            >
              <option value="plate_changer">{isDe ? 'Plattenwechsler' : 'Plate Changer'}</option>
              <option value="toolhead_sweep">{isDe ? 'Toolhead-Sweep (G-Code)' : 'Toolhead Sweep (G-Code)'}</option>
              {/* Für Servo/Pneumatik gibt es noch keine Pin-Ansteuerung; nur sichtbar, wenn schon gewählt. */}
              <option value="gpio_ejector" disabled={mode !== 'gpio_ejector'}>
                {isDe ? 'GPIO Servo / Pneumatik (noch nicht angebunden)' : 'GPIO Servo / Pneumatic (not wired up yet)'}
              </option>
            </select>
          </label>
          <Button
            size="sm"
            variant="secondary"
            disabled={!canControl || disabled || presetMutation.isPending}
            onClick={() => presetMutation.mutate()}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            {isDe ? '24/7-Farm-Preset' : '24/7 Farm Preset'}
          </Button>
        </div>

        {stats && stats.total_cycles > 0 && (
          <div className="flex items-center gap-3 text-[11px] text-bambu-gray tabular-nums">
            <span>
              {isDe ? 'Zyklen' : 'Cycles'}: <strong className="text-white">{stats.successful_cycles}/{stats.total_cycles}</strong>
            </span>
            {stats.avg_cycle_seconds != null && (
              <span>Ø {stats.avg_cycle_seconds.toFixed(1)} s</span>
            )}
          </div>
        )}
      </div>

      {mode === 'toolhead_sweep' && (
        <div className="p-2.5 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary space-y-1.5 text-xs">
          <label className="inline-flex items-center gap-2 text-white">
            <input
              type="checkbox"
              checked={ejectorEnabled}
              disabled={!canControl || disabled || ejectorQuery.isLoading || ejectorMutation.isPending}
              onChange={(e) => ejectorMutation.mutate(e.target.checked)}
            />
            <span>{isDe ? 'Werkzeugkopf-Auswurf freigeben' : 'Enable toolhead eject'}</span>
          </label>
          <p className="text-bambu-gray">
            {isDe
              ? 'Der Kopf schiebt das Teil nach vorne vom Bett. Gesperrt bei Not-Halt, laufendem Druck oder zu warmem Bett. Ohne angegebene Bauteilhöhe fährt er auf 200 mm über das Bett.'
              : 'The toolhead pushes the part off the front of the bed. Blocked during an emergency stop, a running print or a warm bed. Without a part height it travels at 200 mm above the bed.'}
          </p>
        </div>
      )}

      {mode === 'gpio_ejector' && (
        <div className="p-2.5 rounded-lg bg-amber-500/15 border border-amber-500/40 text-xs text-amber-200">
          {isDe
            ? 'Der GPIO-Auswerfer ist noch nicht an die Hardware angebunden. Die Automatik wirft in diesem Modus nichts aus.'
            : 'The GPIO ejector is not wired to hardware yet. Automation does not eject anything in this mode.'}
        </div>
      )}

      {lockedOut && (
        <div className="p-2.5 rounded-lg bg-red-500/15 border border-red-500/40 flex flex-wrap items-center justify-between gap-2 text-xs text-red-300">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-red-400 shrink-0" />
            <span>{stats?.lockout_reason || (isDe ? '24/7-Schutzsperre aktiv' : '24/7 Circuit breaker active')}</span>
          </div>
          <Button
            size="sm"
            variant="danger"
            disabled={!canControl || resetMutation.isPending}
            onClick={() => resetMutation.mutate()}
          >
            <Unlock className="w-3.5 h-3.5" />
            {isDe ? 'Sperre aufheben' : 'Reset lockout'}
          </Button>
        </div>
      )}
    </div>
  );
}
