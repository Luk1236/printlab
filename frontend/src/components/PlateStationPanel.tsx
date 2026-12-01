import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Crosshair, Droplets, OctagonX, Repeat } from 'lucide-react';
import { request } from '../api/core';
import { Button } from './Button';
import { useToast } from '../contexts/ToastContext';

interface PlateStationStatus {
  magazine: { total_slots: number; ready_count: number; dirty_count: number; full_count: number; empty_count: number };
  station: {
    is_swapping: boolean;
    is_washing: boolean;
    active_plate_slot: number | null;
    ipa_level_pct: number;
    error_message: string | null;
    current_phase: string | null;
  };
  driver: { simulated: boolean; is_homed: boolean };
  phases?: Array<{ id: string; label: string }>;
}

interface PlateStationPanelProps {
  printerId: number;
  canControl: boolean;
}

type StationAction = 'home' | 'swap' | 'abort' | 'ipa/refill';

/** Kompakte Bedienung der Schrank-Plattenstation: Zustand, Referenzfahrt, Wechsel, Abbruch, IPA nachgefüllt. */
export function PlateStationPanel({ printerId, canControl }: PlateStationPanelProps) {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const statusQuery = useQuery<PlateStationStatus>({
    queryKey: ['plateStationStatus'],
    queryFn: () => request('/fleet/plate-station/status'),
    refetchInterval: (query) => {
      const st = query.state.data?.station;
      return st?.is_swapping || st?.is_washing ? 2000 : 10000;
    },
  });

  const post = (action: StationAction) =>
    request<{ message?: string }>(`/fleet/plate-station/${action}?printer_id=${printerId}`, { method: 'POST' });
  const callbacks = {
    onSuccess: (res: { message?: string }) => {
      if (res?.message) showToast(res.message, 'success');
      queryClient.invalidateQueries({ queryKey: ['plateStationStatus'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Fehler', 'error');
      queryClient.invalidateQueries({ queryKey: ['plateStationStatus'] });
    },
  };
  const actionMutation = useMutation({ mutationFn: post, ...callbacks });
  // Eigene Mutation: der Abbruch muss auch gehen, während die Wechsel-Anfrage noch läuft.
  const abortMutation = useMutation({ mutationFn: () => post('abort'), ...callbacks });

  const status = statusQuery.data;
  if (!status) return null;

  const { magazine, station, driver } = status;
  const busy = station.is_swapping || station.is_washing;
  const phaseLabel = status.phases?.find((p) => p.id === station.current_phase)?.label ?? station.current_phase;
  const ipaLow = station.ipa_level_pct < 5;
  const run = (action: StationAction) => actionMutation.mutate(action);

  return (
    <div className="mt-2 p-2.5 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary space-y-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-white">{isDe ? 'Plattenstation' : 'Plate station'}</span>
        <span className="text-bambu-gray">
          {driver.simulated ? 'Simulation' : 'Hardware'}
          {' · '}
          {driver.is_homed ? (isDe ? 'referenziert' : 'homed') : isDe ? 'nicht referenziert' : 'not homed'}
        </span>
      </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1 text-bambu-gray tabular-nums">
        <span>
          {isDe ? 'Frisch' : 'Ready'}: <strong className="text-white">{magazine.ready_count}</strong>
        </span>
        <span>
          {isDe ? 'Mit Teilen' : 'With parts'}: <strong className="text-white">{magazine.full_count}</strong>
        </span>
        <span>
          {isDe ? 'Schmutzig' : 'Dirty'}: <strong className="text-white">{magazine.dirty_count}</strong>
        </span>
        <span>
          {isDe ? 'Leer' : 'Empty'}: <strong className="text-white">{magazine.empty_count}</strong>
        </span>
        <span className={ipaLow ? 'text-amber-300' : undefined}>
          IPA: <strong className={ipaLow ? 'text-amber-300' : 'text-white'}>{station.ipa_level_pct.toFixed(0)} %</strong>
        </span>
      </div>

      {busy && (
        <p className="text-sky-300">
          {station.is_swapping ? (isDe ? 'Wechsel läuft' : 'Swap running') : isDe ? 'Waschgang läuft' : 'Wash running'}
          {phaseLabel ? ` — ${phaseLabel}` : ''}
        </p>
      )}
      {station.error_message && <p className="text-red-300">{station.error_message}</p>}

      <div className="flex flex-wrap gap-1.5">
        <Button size="sm" variant="secondary" disabled={!canControl || busy || actionMutation.isPending} onClick={() => run('home')}>
          <Crosshair className="w-3.5 h-3.5" />
          {isDe ? 'Referenzfahrt' : 'Home'}
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={!canControl || busy || actionMutation.isPending}
          onClick={() => {
            if (!window.confirm(isDe ? 'Platte jetzt wechseln?' : 'Swap the plate now?')) return;
            run('swap');
          }}
        >
          <Repeat className="w-3.5 h-3.5" />
          {isDe ? 'Platte wechseln' : 'Swap plate'}
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={!canControl || station.is_washing || actionMutation.isPending}
          onClick={() => {
            if (!window.confirm(isDe ? 'Isopropanol nachgefüllt? Füllstand wird auf 100 % gesetzt.' : 'IPA refilled? Level will be set to 100 %.')) return;
            run('ipa/refill');
          }}
        >
          <Droplets className="w-3.5 h-3.5" />
          {isDe ? 'IPA nachgefüllt' : 'IPA refilled'}
        </Button>
        {/* Abbrechen geht immer, auch ohne laufenden Vorgang (schaltet die Motoren stromlos). */}
        <Button size="sm" variant="danger" disabled={!canControl || abortMutation.isPending} onClick={() => abortMutation.mutate()}>
          <OctagonX className="w-3.5 h-3.5" />
          {isDe ? 'Abbrechen' : 'Abort'}
        </Button>
      </div>
    </div>
  );
}
