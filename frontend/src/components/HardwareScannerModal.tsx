import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Camera, CheckCircle2, ExternalLink, Loader2, Package, Printer, QrCode, ScanLine, X } from 'lucide-react';
import { api, getAuthToken, type Printer as PrinterModel } from '../api/client';
import { Button } from './Button';
import { useToast } from '../contexts/ToastContext';
import {
  isHidScannerEnabled,
  setHidScannerEnabled,
  useBarcodeScanner,
} from '../hooks/useBarcodeScanner';

interface ResolvedSpoolEntity {
  spool_id: number;
  material?: string;
  subtype?: string | null;
  brand?: string | null;
  color_name?: string | null;
  rgba?: string | null;
  remaining_grams?: number;
  storage_location?: string | null;
}

interface ScanResolution {
  found: boolean;
  action_type: string;
  code: string;
  matched_entity: Record<string, unknown>;
  suggested_route?: string | null;
  actions?: string[];
  message: string;
}

function authHeaders(json = true): Record<string, string> {
  const headers: Record<string, string> = {};
  if (json) headers['Content-Type'] = 'application/json';
  const token = getAuthToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

export function HardwareScannerModal() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [open, setOpen] = useState(false);
  const [hidEnabled, setHidEnabled] = useState(() => isHidScannerEnabled());
  const [manualCode, setManualCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [resolution, setResolution] = useState<ScanResolution | null>(null);
  const [printers, setPrinters] = useState<PrinterModel[]>([]);
  const [selectedPrinterId, setSelectedPrinterId] = useState<number>(0);
  const [amsId, setAmsId] = useState<number>(0);
  const [trayId, setTrayId] = useState<number>(0);
  const [assigning, setAssigning] = useState(false);
  const [printingLabel, setPrintingLabel] = useState(false);

  // Kamera-QR-Fallback via Browser BarcodeDetector
  const [cameraActive, setCameraActive] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const barcodeDetectorSupported =
    typeof window !== 'undefined' && 'BarcodeDetector' in window;

  const stopCamera = useCallback(() => {
    setCameraActive(false);
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) track.stop();
      streamRef.current = null;
    }
  }, []);

  const resolveCode = useCallback(async (rawCode: string) => {
    const clean = rawCode.trim();
    if (!clean) return;
    setOpen(true);
    setManualCode(clean);
    setLoading(true);
    try {
      const res = await fetch('/api/v1/hardware/scanner/resolve', {
        method: 'POST',
        headers: authHeaders(true),
        body: JSON.stringify({ raw_barcode: clean }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error((err as { detail?: string }).detail || `HTTP ${res.status}`);
      }
      const data = (await res.json()) as ScanResolution;
      setResolution(data);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Scan konnte nicht aufgeloest werden', 'error');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useBarcodeScanner({
    enabled: hidEnabled,
    onScan: (code) => {
      void resolveCode(code);
    },
  });

  // Listener fuer UI-Button & Tastaturkuerzel Ctrl+Shift+S
  useEffect(() => {
    const onOpenEvent = () => setOpen(true);
    const onPrefEvent = (ev: Event) => {
      const detail = (ev as CustomEvent<{ enabled?: boolean }>).detail;
      if (typeof detail?.enabled === 'boolean') setHidEnabled(detail.enabled);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 's') {
        e.preventDefault();
        setOpen((prev) => !prev);
      }
    };
    window.addEventListener('open-hardware-scanner', onOpenEvent);
    window.addEventListener('printlab-scanner-pref-change', onPrefEvent);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('open-hardware-scanner', onOpenEvent);
      window.removeEventListener('printlab-scanner-pref-change', onPrefEvent);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, []);

  useEffect(() => {
    if (!open) {
      stopCamera();
      return;
    }
    api.getPrinters().then((list) => {
      setPrinters(list);
      if (list.length > 0 && selectedPrinterId === 0) {
        setSelectedPrinterId(list[0].id);
      }
    }).catch(() => {});
  }, [open, selectedPrinterId, stopCamera]);

  const startCameraScan = async () => {
    if (!barcodeDetectorSupported) {
      showToast('Dieser Browser unterstuetzt keine direkte BarcodeDetector-Kameraerkennung.', 'error');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
      streamRef.current = stream;
      setCameraActive(true);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      // @ts-expect-error Browser experimental BarcodeDetector
      const detector = new window.BarcodeDetector({ formats: ['qr_code', 'code_128', 'ean_13', 'data_matrix'] });
      const tick = async () => {
        if (!streamRef.current || !videoRef.current) return;
        try {
          const codes = await detector.detect(videoRef.current);
          if (codes.length > 0 && codes[0].rawValue) {
            stopCamera();
            void resolveCode(String(codes[0].rawValue));
            return;
          }
        } catch {
          // frame decode skip
        }
        if (streamRef.current) requestAnimationFrame(() => void tick());
      };
      requestAnimationFrame(() => void tick());
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Kamerazugriff verweigert', 'error');
      stopCamera();
    }
  };

  if (!open) return null;

  const spoolEntity =
    resolution?.action_type === 'spool_identify' && resolution.found
      ? (resolution.matched_entity as unknown as ResolvedSpoolEntity)
      : null;

  const handleAssignLive = async () => {
    if (!spoolEntity || !selectedPrinterId) return;
    setAssigning(true);
    try {
      const res = await fetch('/api/v1/hardware/scanner/assign-live', {
        method: 'POST',
        headers: authHeaders(true),
        body: JSON.stringify({
          spool_id: spoolEntity.spool_id,
          printer_id: selectedPrinterId,
          ams_id: amsId,
          tray_id: trayId,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      showToast(data.message || 'Spule dem AMS-Slot zugewiesen');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Zuweisung fehlgeschlagen', 'error');
    } finally {
      setAssigning(false);
    }
  };

  const handleDirectPrintSpoolLabel = async () => {
    if (!spoolEntity) return;
    setPrintingLabel(true);
    try {
      const res = await fetch('/api/v1/inventory/labels/print', {
        method: 'POST',
        headers: authHeaders(true),
        body: JSON.stringify({
          spool_ids: [spoolEntity.spool_id],
          template: 'box_62x29',
          monochrome: true,
          copies: 1,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      showToast('Etikett direkt gedruckt');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Direktdruck fehlgeschlagen', 'error');
    } finally {
      setPrintingLabel(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-xl bg-bambu-dark-secondary border border-bambu-dark-tertiary shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-bambu-dark-tertiary">
          <div className="flex items-center gap-2">
            <ScanLine className="w-5 h-5 text-bambu-green" />
            <div>
              <h2 className="text-base font-semibold text-white">2D-Scanner / Scan-to-Action</h2>
              <p className="text-xs text-bambu-gray">
                USB-/Bluetooth-HID-Scanner sind im gesamten Browser aktiv (oder Strg+Umschalt+S)
              </p>
            </div>
          </div>
          <button
            onClick={() => setOpen(false)}
            className="p-1.5 rounded-lg text-bambu-gray hover:text-white hover:bg-bambu-dark-tertiary"
            aria-label="Schliessen"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div className="flex items-center justify-between text-xs bg-bambu-dark px-3 py-2 rounded-lg border border-bambu-dark-tertiary">
            <span className="text-bambu-gray">Globaler USB-/Bluetooth-Scanner-Empfang (HID)</span>
            <label className="flex items-center gap-2 cursor-pointer text-white font-medium">
              <input
                type="checkbox"
                checked={hidEnabled}
                onChange={(e) => {
                  setHidEnabled(e.target.checked);
                  setHidScannerEnabled(e.target.checked);
                }}
                className="accent-bambu-green"
              />
              {hidEnabled ? 'Aktiv' : 'Aus'}
            </label>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void resolveCode(manualCode);
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              data-scanner-input="true"
              value={manualCode}
              onChange={(e) => setManualCode(e.target.value)}
              placeholder="Code scannen oder eingeben (z. B. SPOOL-42, LOC-REGAL-A1, URL)..."
              className="flex-1 px-3 py-2 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary text-sm text-white focus:border-bambu-green focus:outline-none"
              autoFocus
            />
            <Button type="submit" disabled={loading || !manualCode.trim()}>
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <QrCode className="w-4 h-4" />}
              Prüfen
            </Button>
            {barcodeDetectorSupported && (
              <Button
                type="button"
                variant="secondary"
                onClick={() => (cameraActive ? stopCamera() : void startCameraScan())}
                title="Kamera-QR-Scanner starten"
              >
                <Camera className="w-4 h-4" />
              </Button>
            )}
          </form>

          {cameraActive && (
            <div className="rounded-lg overflow-hidden bg-black border border-bambu-dark-tertiary">
              <video ref={videoRef} className="w-full max-h-56 object-cover" muted playsInline />
            </div>
          )}

          {resolution && (
            <div className="p-4 rounded-xl bg-bambu-dark border border-bambu-dark-tertiary space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  {spoolEntity?.rgba && (
                    <span
                      className="w-4 h-4 rounded-full border border-white/30 flex-shrink-0"
                      style={{ backgroundColor: `#${spoolEntity.rgba.slice(0, 6)}` }}
                    />
                  )}
                  <div>
                    <p className="text-sm font-medium text-white">{resolution.message}</p>
                    <p className="text-xs text-bambu-gray font-mono">
                      {resolution.action_type} · {resolution.code}
                    </p>
                  </div>
                </div>
                {resolution.found && <CheckCircle2 className="w-5 h-5 text-bambu-green flex-shrink-0" />}
              </div>

              {spoolEntity && (
                <div className="grid grid-cols-2 gap-2 text-xs text-bambu-gray pt-2 border-t border-bambu-dark-tertiary">
                  <div>Material: <span className="text-white">{spoolEntity.material} {spoolEntity.subtype || ''}</span></div>
                  <div>Rest: <span className="text-white">{spoolEntity.remaining_grams} g</span></div>
                  <div>Hersteller: <span className="text-white">{spoolEntity.brand || '—'}</span></div>
                  <div>Lagerort: <span className="text-white">{spoolEntity.storage_location || '—'}</span></div>
                </div>
              )}

              {spoolEntity && printers.length > 0 && (
                <div className="pt-2 border-t border-bambu-dark-tertiary space-y-2">
                  <p className="text-xs font-medium text-white">Direkt auf AMS-Slot zuweisen:</p>
                  <div className="flex flex-wrap gap-2 items-center">
                    <select
                      value={selectedPrinterId}
                      onChange={(e) => setSelectedPrinterId(Number(e.target.value))}
                      className="flex-1 min-w-[140px] px-2 py-1.5 rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary text-xs text-white"
                    >
                      {printers.map((p) => (
                        <option key={p.id} value={p.id}>{p.name}</option>
                      ))}
                    </select>
                    <select
                      value={amsId}
                      onChange={(e) => setAmsId(Number(e.target.value))}
                      className="px-2 py-1.5 rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary text-xs text-white"
                    >
                      {[0, 1, 2, 3].map((i) => <option key={i} value={i}>AMS {i + 1}</option>)}
                      <option value={255}>Extern</option>
                    </select>
                    <select
                      value={trayId}
                      onChange={(e) => setTrayId(Number(e.target.value))}
                      className="px-2 py-1.5 rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary text-xs text-white"
                    >
                      {[0, 1, 2, 3].map((i) => <option key={i} value={i}>Slot {i + 1}</option>)}
                    </select>
                    <Button size="sm" onClick={handleAssignLive} disabled={assigning}>
                      {assigning ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Package className="w-3.5 h-3.5" />}
                      Zuweisen
                    </Button>
                  </div>
                </div>
              )}

              <div className="flex flex-wrap gap-2 pt-2">
                {resolution.suggested_route && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      const target = resolution.suggested_route!;
                      setOpen(false);
                      navigate(target);
                    }}
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    In PrintLab öffnen
                  </Button>
                )}
                {spoolEntity && (
                  <Button size="sm" variant="secondary" onClick={handleDirectPrintSpoolLabel} disabled={printingLabel}>
                    {printingLabel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Printer className="w-3.5 h-3.5" />}
                    Etikett direkt drucken
                  </Button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
