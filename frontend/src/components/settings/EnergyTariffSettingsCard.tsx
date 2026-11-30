import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Sun, Zap } from 'lucide-react';
import { request } from '../../api/core';
import { Button } from '../Button';
import { Card, CardContent, CardHeader } from '../Card';
import { useToast } from '../../contexts/ToastContext';

interface EnergyTariffConfig {
  enabled: boolean;
  provider: 'manual' | 'awattar_de' | 'tibber' | 'ha_solar';
  max_price_ct_kwh: number;
  manual_price_ct_kwh: number;
  min_solar_surplus_w: number;
  ha_solar_entity: string;
  api_token: string;
  api_token_set?: boolean;
  fallback_allow_print: boolean;
}

interface DispatchWindowResponse {
  enabled: boolean;
  provider: string;
  allow_start: boolean;
  reason: string;
  current_price_ct_kwh: number | null;
  max_price_ct_kwh: number;
  solar_surplus_w: number | null;
  min_solar_surplus_w: number;
  next_cheap_at: string | null;
}

export function EnergyTariffSettingsCard() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [enabled, setEnabled] = useState(false);
  const [provider, setProvider] = useState<'manual' | 'awattar_de' | 'tibber' | 'ha_solar'>('awattar_de');
  const [maxPriceCt, setMaxPriceCt] = useState(28);
  const [manualPriceCt, setManualPriceCt] = useState(30);
  const [minSolarW, setMinSolarW] = useState(300);
  const [haEntity, setHaEntity] = useState('');
  const [apiToken, setApiToken] = useState('');
  const [fallbackAllow, setFallbackAllow] = useState(true);
  const [estKwh, setEstKwh] = useState(1.2);

  const cfgQuery = useQuery<EnergyTariffConfig>({
    queryKey: ['energy-tariff-config'],
    queryFn: () => request('/energy-tariff/config'),
    staleTime: 10000,
  });

  const winQuery = useQuery<DispatchWindowResponse>({
    queryKey: ['energy-tariff-window'],
    queryFn: () => request('/energy-tariff/window'),
    refetchInterval: 30000,
    staleTime: 10000,
  });

  const costQuery = useQuery<{ energy_kwh: number; price_ct_kwh: number; cost_eur: number }>({
    queryKey: ['energy-tariff-cost', estKwh],
    queryFn: () => request(`/energy-tariff/cost-estimate?kwh=${encodeURIComponent(String(estKwh))}`),
    staleTime: 5000,
  });

  useEffect(() => {
    const c = cfgQuery.data;
    if (!c) return;
    setEnabled(c.enabled);
    setProvider(c.provider);
    setMaxPriceCt(c.max_price_ct_kwh);
    setManualPriceCt(c.manual_price_ct_kwh);
    setMinSolarW(c.min_solar_surplus_w);
    setHaEntity(c.ha_solar_entity || '');
    setApiToken(c.api_token || '');
    setFallbackAllow(c.fallback_allow_print);
  }, [cfgQuery.data]);

  const saveMutation = useMutation({
    mutationFn: () =>
      request<EnergyTariffConfig>('/energy-tariff/config', {
        method: 'PUT',
        body: JSON.stringify({
          enabled,
          provider,
          max_price_ct_kwh: maxPriceCt,
          manual_price_ct_kwh: manualPriceCt,
          min_solar_surplus_w: minSolarW,
          ha_solar_entity: haEntity,
          api_token: apiToken,
          fallback_allow_print: fallbackAllow,
        }),
      }),
    onSuccess: () => {
      showToast(isDe ? 'Stromtarif-Steuerung gespeichert' : 'Energy tariff settings saved', 'success');
      queryClient.invalidateQueries({ queryKey: ['energy-tariff-config'] });
      queryClient.invalidateQueries({ queryKey: ['energy-tariff-window'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Speichern fehlgeschlagen', 'error');
    },
  });

  const win = winQuery.data;

  return (
    <Card className="mt-4">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-base font-semibold text-white flex items-center gap-2">
            {provider === 'ha_solar' ? (
              <Sun className="w-5 h-5 text-amber-400" />
            ) : (
              <Zap className="w-5 h-5 text-bambu-green" />
            )}
            {isDe ? 'Dynamische Stromtarife & PV-Überschuss' : 'Dynamic Energy Tariff & PV Surplus'}
          </h3>
          {win && (
            <span
              className={`text-xs px-2.5 py-0.5 rounded-full font-medium ${
                win.allow_start
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'bg-amber-500/20 text-amber-300'
              }`}
            >
              {win.allow_start
                ? isDe
                  ? 'Start freigegeben'
                  : 'Dispatch allowed'
                : isDe
                  ? 'Wartet auf Fenster'
                  : 'Waiting for window'}
            </span>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <label className="flex items-center gap-2 text-white cursor-pointer">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => setEnabled(e.target.checked)}
            className="rounded border-bambu-dark-tertiary"
          />
          <span>
            {isDe
              ? 'Warteschlange auf günstigen Strom / PV-Überschuss abstimmen (Eilig-Priorität startet trotzdem sofort)'
              : 'Gate normal queue dispatches on tariff/PV window (urgent priority 2 bypasses)'}
          </span>
        </label>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs text-bambu-gray mb-1">{isDe ? 'Quelle' : 'Provider'}</label>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value as EnergyTariffConfig['provider'])}
              className="w-full px-3 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-xs"
            >
              <option value="awattar_de">aWATTar Deutschland (EPEX Spot)</option>
              <option value="tibber">Tibber GraphQL API</option>
              <option value="ha_solar">Home Assistant PV-Überschuss</option>
              <option value="manual">{isDe ? 'Manueller Preis' : 'Manual price'}</option>
            </select>
          </div>

          {provider === 'ha_solar' ? (
            <>
              <div>
                <label className="block text-xs text-bambu-gray mb-1">
                  {isDe ? 'Mindest-PV-Überschuss (W)' : 'Min PV surplus (W)'}
                </label>
                <input
                  type="number"
                  min={0}
                  step={50}
                  value={minSolarW}
                  onChange={(e) => setMinSolarW(Number(e.target.value))}
                  className="w-full px-3 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-xs"
                />
              </div>
              <div>
                <label className="block text-xs text-bambu-gray mb-1">Home Assistant Entität</label>
                <input
                  type="text"
                  value={haEntity}
                  onChange={(e) => setHaEntity(e.target.value)}
                  placeholder="sensor.pv_surplus_power"
                  className="w-full px-3 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-xs"
                />
              </div>
            </>
          ) : (
            <>
              <div>
                <label className="block text-xs text-bambu-gray mb-1">
                  {isDe ? 'Max. Preis (ct/kWh)' : 'Max price (ct/kWh)'}
                </label>
                <input
                  type="number"
                  min={0}
                  step={0.5}
                  value={maxPriceCt}
                  onChange={(e) => setMaxPriceCt(Number(e.target.value))}
                  className="w-full px-3 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-xs"
                />
              </div>
              {provider === 'manual' ? (
                <div>
                  <label className="block text-xs text-bambu-gray mb-1">
                    {isDe ? 'Aktueller Preis (ct/kWh)' : 'Manual price (ct/kWh)'}
                  </label>
                  <input
                    type="number"
                    min={0}
                    step={0.5}
                    value={manualPriceCt}
                    onChange={(e) => setManualPriceCt(Number(e.target.value))}
                    className="w-full px-3 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-xs"
                  />
                </div>
              ) : (
                <div>
                  <label className="block text-xs text-bambu-gray mb-1">
                    {provider === 'tibber' ? 'Tibber API-Token' : isDe ? 'Optionaler API-Token' : 'Optional API token'}
                  </label>
                  <input
                    type="password"
                    value={apiToken}
                    onChange={(e) => setApiToken(e.target.value)}
                    placeholder="***"
                    className="w-full px-3 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-xs"
                  />
                </div>
              )}
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <label className="flex items-center gap-2 text-xs text-bambu-gray cursor-pointer">
            <input
              type="checkbox"
              checked={fallbackAllow}
              onChange={(e) => setFallbackAllow(e.target.checked)}
              className="rounded border-bambu-dark-tertiary"
            />
            <span>
              {isDe ? 'Bei API-Ausfall Druck trotzdem starten (Fail-Open)' : 'Allow print on provider failure'}
            </span>
          </label>
          <Button size="sm" disabled={saveMutation.isPending} onClick={() => saveMutation.mutate()}>
            {isDe ? 'Tarif-Einstellungen speichern' : 'Save tariff settings'}
          </Button>
        </div>

        {win && (
          <div className="text-xs text-bambu-gray bg-bambu-dark/70 rounded px-3 py-2 border border-bambu-dark-tertiary flex flex-wrap items-center justify-between gap-2">
            <span>{win.reason}</span>
            <span className="text-white/80">
              kWh:
              <input
                type="number"
                min={0}
                step={0.1}
                value={estKwh}
                onChange={(e) => setEstKwh(Math.max(0, Number(e.target.value) || 0))}
                className="w-16 mx-1 px-1.5 py-0.5 rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary text-white text-xs"
              />
              ≈ {costQuery.data ? `${costQuery.data.cost_eur.toFixed(2)} €` : '—'}
            </span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
