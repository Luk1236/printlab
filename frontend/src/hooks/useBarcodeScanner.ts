import { useEffect, useRef } from 'react';

export const BARCODE_SCANNER_STORAGE_KEY = 'printlab_hid_scanner_enabled';

export function isHidScannerEnabled(): boolean {
  try {
    const raw = localStorage.getItem(BARCODE_SCANNER_STORAGE_KEY);
    return raw === null ? true : raw === 'true';
  } catch {
    return true;
  }
}

export function setHidScannerEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(BARCODE_SCANNER_STORAGE_KEY, enabled ? 'true' : 'false');
    window.dispatchEvent(new CustomEvent('printlab-scanner-pref-change', { detail: { enabled } }));
  } catch {
    // ignore storage restriction
  }
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.dataset.scannerInput === 'true') return false;
  const tag = target.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  return target.isContentEditable;
}

export interface UseBarcodeScannerOptions {
  enabled?: boolean;
  maxInterKeyMs?: number;
  minLength?: number;
  onScan: (code: string) => void;
}

/**
 * Lauscht global auf schnelle Keyboard-Wedge-Eingaben von USB- oder Bluetooth-HID-Scannern
 * (z. B. Netum C750, Inateck BCST-42, Zebra DS2208) und filtert langsames Tippen heraus.
 */
export function useBarcodeScanner({
  enabled = true,
  maxInterKeyMs = 55,
  minLength = 4,
  onScan,
}: UseBarcodeScannerOptions): void {
  const onScanRef = useRef(onScan);
  onScanRef.current = onScan;

  useEffect(() => {
    if (!enabled) return;

    let buffer = '';
    let lastTimestamp = 0;

    const reset = () => {
      buffer = '';
      lastTimestamp = 0;
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (isEditableElement(event.target)) return;

      const now = Date.now();
      if (lastTimestamp !== 0 && now - lastTimestamp > maxInterKeyMs) {
        buffer = '';
      }
      lastTimestamp = now;

      if (event.key === 'Enter' || event.key === 'Tab') {
        if (buffer.length >= minLength) {
          event.preventDefault();
          event.stopPropagation();
          const code = buffer.trim();
          reset();
          if (code) onScanRef.current(code);
        } else {
          reset();
        }
        return;
      }

      if (event.key.length === 1) {
        buffer += event.key;
      }
    };

    window.addEventListener('keydown', handleKeyDown, true);
    return () => window.removeEventListener('keydown', handleKeyDown, true);
  }, [enabled, maxInterKeyMs, minLength]);
}
