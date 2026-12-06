import { useCallback, useEffect, useState } from 'react';
import { Loader2, Printer, QrCode, Save, Sparkles, Tag } from 'lucide-react';
import { getAuthToken } from '../../api/client';
import { Card, CardContent, CardHeader } from '../Card';
import { Button } from '../Button';
import { useToast } from '../../contexts/ToastContext';

interface LabelPrinterConfig {
  enabled: boolean;
  name: string;
  protocol: 'brother_ql_tcp' | 'zpl_tcp' | 'tspl_tcp' | 'cups';
  host: string;
  port: number;
  cups_queue: string;
  media: '62x29' | '62' | '40x30' | '74x33' | '75x55' | '100x150';
  dpi: 203 | 300;
  auto_cut: boolean;
  default_copies: number;
}

interface LabelPrinterPreset {
  id: string;
  label: string;
  protocol: LabelPrinterConfig['protocol'];
  port: number;
  media: LabelPrinterConfig['media'];
  dpi: 203 | 300;
  auto_cut: boolean;
}

function authHeaders(): Record<string, string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const token = getAuthToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

export function LabelPrinterSettingsCard() {
  const { showToast } = useToast();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [customPrinting, setCustomPrinting] = useState(false);
  const [cupsQueues, setCupsQueues] = useState<string[]>([]);
  const [presets, setPresets] = useState<LabelPrinterPreset[]>([]);
  const [config, setConfig] = useState<LabelPrinterConfig>({
    enabled: false,
    name: 'Brother QL-820NWBc',
    protocol: 'brother_ql_tcp',
    host: '',
    port: 9100,
    cups_queue: '',
    media: '62x29',
    dpi: 300,
    auto_cut: true,
    default_copies: 1,
  });

  // Freie Beschriftung (Regale, Trockenboxen, Auftraege)
  const [customTitle, setCustomTitle] = useState('Regal A · Fach 1');
  const [customSubtitle, setCustomSubtitle] = useState('PLA / PETG Trockenbox');
  const [customQr, setCustomQr] = useState('LOC-REGAL-A1');

  const loadConfig = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/v1/inventory/label-printer', { headers: authHeaders() });
      if (res.ok) {
        const data = await res.json();
        if (data.config) setConfig(data.config);
        setCupsQueues(data.cups_queues ?? []);
        setPresets(data.presets ?? []);
      }
    } catch {
      // ignore on read error
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConfig();
  }, [loadConfig]);

  const applyPreset = (p: LabelPrinterPreset) => {
    setConfig((prev) => ({
      ...prev,
      enabled: true,
      name: p.label.split(' (')[0],
      protocol: p.protocol,
      port: p.port,
      media: p.media,
      dpi: p.dpi,
      auto_cut: p.auto_cut,
    }));
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const res = await fetch('/api/v1/inventory/label-printer', {
        method: 'PUT',
        headers: authHeaders(),
        body: JSON.stringify(config),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      if (data.config) setConfig(data.config);
      showToast('Etikettendrucker gespeichert');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Speichern fehlgeschlagen', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleTestPrint = async () => {
    setTesting(true);
    try {
      await handleSave();
      const res = await fetch('/api/v1/inventory/label-printer/test', {
        method: 'POST',
        headers: authHeaders(),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      showToast(`Testetikett gesendet (${data.bytes_sent} Bytes über ${data.protocol})`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Testdruck fehlgeschlagen', 'error');
    } finally {
      setTesting(false);
    }
  };

  const handleCustomPrint = async () => {
    if (!customTitle.trim()) return;
    setCustomPrinting(true);
    try {
      const res = await fetch('/api/v1/inventory/labels/custom-print', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          title: customTitle.trim(),
          subtitle: customSubtitle.trim(),
          qr_payload: customQr.trim(),
          width_mm: config.media === '40x30' ? 40 : 62,
          height_mm: config.media === '40x30' ? 30 : 29,
          copies: config.default_copies,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      showToast(`Beschriftungsetikett gedruckt (${data.protocol})`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Druck fehlgeschlagen', 'error');
    } finally {
      setCustomPrinting(false);
    }
  };

  return (
    <Card id="system-label-printer">
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Printer className="w-5 h-5 text-bambu-green" />
            <div>
              <h3 className="font-semibold text-white">Etikettendrucker &amp; Direktdruck</h3>
              <p className="text-xs text-bambu-gray">
                Brother QL (WLAN/LAN), Zebra ZPL II, TSPL oder Raspberry Pi USB (CUPS) direkt aus PrintLab ansteuern
              </p>
            </div>
          </div>
          <label className="flex items-center gap-2 text-xs text-white cursor-pointer">
            <input
              type="checkbox"
              checked={config.enabled}
              onChange={(e) => setConfig((prev) => ({ ...prev, enabled: e.target.checked }))}
              className="accent-bambu-green"
            />
            Aktiviert
          </label>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {loading ? (
          <div className="flex items-center gap-2 text-xs text-bambu-gray">
            <Loader2 className="w-4 h-4 animate-spin" /> Lade Drucker-Konfiguration...
          </div>
        ) : (
          <>
            {presets.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs text-bambu-gray flex items-center gap-1">
                  <Sparkles className="w-3.5 h-3.5 text-bambu-green" /> Schnell-Voreinstellungen:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {presets.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => applyPreset(p)}
                      className="px-2.5 py-1 rounded-lg bg-bambu-dark hover:bg-bambu-dark-tertiary border border-bambu-dark-tertiary text-xs text-white transition-colors"
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-bambu-gray mb-1">Anzeigename</label>
                <input
                  type="text"
                  value={config.name}
                  onChange={(e) => setConfig((prev) => ({ ...prev, name: e.target.value }))}
                  className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-bambu-gray mb-1">Protokoll</label>
                <select
                  value={config.protocol}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      protocol: e.target.value as LabelPrinterConfig['protocol'],
                      port: e.target.value === 'cups' ? 631 : 9100,
                    }))
                  }
                  className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                >
                  <option value="brother_ql_tcp">Brother QL Raster (TCP Port 9100)</option>
                  <option value="zpl_tcp">Zebra ZPL II (TCP Port 9100)</option>
                  <option value="tspl_tcp">TSPL Thermodrucker (TCP Port 9100)</option>
                  <option value="cups">Lokal via Raspberry Pi CUPS (USB / lp)</option>
                </select>
              </div>

              {config.protocol === 'cups' ? (
                <div className="md:col-span-2">
                  <label className="block text-xs text-bambu-gray mb-1">CUPS-Warteschlange</label>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={config.cups_queue}
                      onChange={(e) => setConfig((prev) => ({ ...prev, cups_queue: e.target.value }))}
                      placeholder="z. B. Brother_QL_820NWB"
                      className="flex-1 px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                    />
                    {cupsQueues.length > 0 && (
                      <select
                        value=""
                        onChange={(e) => {
                          if (e.target.value) setConfig((prev) => ({ ...prev, cups_queue: e.target.value }));
                        }}
                        className="px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                      >
                        <option value="">Gefundene wählen...</option>
                        {cupsQueues.map((q) => (
                          <option key={q} value={q}>{q}</option>
                        ))}
                      </select>
                    )}
                  </div>
                </div>
              ) : (
                <>
                  <div>
                    <label className="block text-xs text-bambu-gray mb-1">Drucker-IP / Hostname</label>
                    <input
                      type="text"
                      value={config.host}
                      onChange={(e) => setConfig((prev) => ({ ...prev, host: e.target.value }))}
                      placeholder="z. B. 192.168.178.55"
                      className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-bambu-gray mb-1">TCP-Port</label>
                    <input
                      type="number"
                      min={1}
                      max={65535}
                      value={config.port}
                      onChange={(e) => setConfig((prev) => ({ ...prev, port: Number(e.target.value) || 9100 }))}
                      className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                    />
                  </div>
                </>
              )}

              <div>
                <label className="block text-xs text-bambu-gray mb-1">Etikettenrolle / Medienformat</label>
                <select
                  value={config.media}
                  onChange={(e) =>
                    setConfig((prev) => ({ ...prev, media: e.target.value as LabelPrinterConfig['media'] }))
                  }
                  className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                >
                  <option value="62x29">62 × 29 mm (Brother DK-11209 · Standard)</option>
                  <option value="62">62 mm Endlosrolle (Brother DK-22205)</option>
                  <option value="40x30">40 × 30 mm (Beutel / Boxen)</option>
                  <option value="74x33">74 × 33 mm (AMS Holder klein)</option>
                  <option value="75x55">75 × 55 mm (AMS Holder gross)</option>
                  <option value="100x150">100 × 150 mm (Versandetikett)</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs text-bambu-gray mb-1">Auflösung (DPI)</label>
                  <select
                    value={config.dpi}
                    onChange={(e) => setConfig((prev) => ({ ...prev, dpi: Number(e.target.value) === 203 ? 203 : 300 }))}
                    className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                  >
                    <option value={300}>300 DPI</option>
                    <option value={203}>203 DPI</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-bambu-gray mb-1">Standard-Kopien</label>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={config.default_copies}
                    onChange={(e) => setConfig((prev) => ({ ...prev, default_copies: Number(e.target.value) || 1 }))}
                    className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white"
                  />
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <label className="flex items-center gap-2 text-xs text-bambu-gray cursor-pointer">
                <input
                  type="checkbox"
                  checked={config.auto_cut}
                  onChange={(e) => setConfig((prev) => ({ ...prev, auto_cut: e.target.checked }))}
                  className="accent-bambu-green"
                />
                Automatischer Schnitt nach jedem Etikett (Brother QL)
              </label>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" onClick={handleSave} disabled={saving}>
                  {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                  Speichern
                </Button>
                <Button size="sm" onClick={handleTestPrint} disabled={testing || !config.enabled}>
                  {testing ? <Loader2 className="w-4 h-4 animate-spin" /> : <QrCode className="w-4 h-4" />}
                  Testetikett drucken
                </Button>
              </div>
            </div>

            {/* Freie Beschriftung fuer Regale, Trockenboxen, Kisten */}
            <div className="pt-3 border-t border-bambu-dark-tertiary space-y-2.5">
              <p className="text-xs font-medium text-white flex items-center gap-1.5">
                <Tag className="w-3.5 h-3.5 text-bambu-green" /> Freies Beschriftungs-Etikett (Regal / Trockenbox / Schublade)
              </p>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                <input
                  type="text"
                  value={customTitle}
                  onChange={(e) => setCustomTitle(e.target.value)}
                  placeholder="Titel (z. B. Regal A · Fach 1)"
                  className="px-3 py-1.5 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-xs text-white"
                />
                <input
                  type="text"
                  value={customSubtitle}
                  onChange={(e) => setCustomSubtitle(e.target.value)}
                  placeholder="Untertitel (z. B. PETG Trockenbox)"
                  className="px-3 py-1.5 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-xs text-white"
                />
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={customQr}
                    onChange={(e) => setCustomQr(e.target.value)}
                    placeholder="QR-Text (z. B. LOC-REGAL-A1)"
                    className="flex-1 px-3 py-1.5 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-xs text-white"
                  />
                  <Button size="sm" variant="secondary" onClick={handleCustomPrint} disabled={customPrinting || !config.enabled}>
                    {customPrinting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Printer className="w-3.5 h-3.5" />}
                    Drucken
                  </Button>
                </div>
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
