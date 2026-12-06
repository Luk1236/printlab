import { render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useBarcodeScanner } from '../../hooks/useBarcodeScanner';

function ScannerHarness({
  onScan,
  enabled = true,
}: {
  onScan: (code: string) => void;
  enabled?: boolean;
}) {
  useBarcodeScanner({ enabled, maxInterKeyMs: 55, minLength: 4, onScan });
  return (
    <div>
      <input data-testid="normal-input" />
      <input data-testid="scanner-input" data-scanner-input="true" />
    </div>
  );
}

describe('useBarcodeScanner', () => {
  let now = 1000;

  beforeEach(() => {
    now = 1000;
    vi.spyOn(Date, 'now').mockImplementation(() => now);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  function typeSequence(target: EventTarget, text: string, stepMs: number, terminator = 'Enter') {
    for (const ch of text) {
      now += stepMs;
      target.dispatchEvent(new KeyboardEvent('keydown', { key: ch, bubbles: true }));
    }
    now += stepMs;
    target.dispatchEvent(new KeyboardEvent('keydown', { key: terminator, bubbles: true }));
  }

  it('captures rapid HID scanner bursts followed by Enter', () => {
    const onScan = vi.fn();
    render(<ScannerHarness onScan={onScan} />);

    typeSequence(window, 'SPOOL-42', 12);
    expect(onScan).toHaveBeenCalledTimes(1);
    expect(onScan).toHaveBeenCalledWith('SPOOL-42');
  });

  it('ignores slow human typing intervals above maxInterKeyMs', () => {
    const onScan = vi.fn();
    render(<ScannerHarness onScan={onScan} />);

    typeSequence(window, 'SPOOL-42', 120);
    expect(onScan).not.toHaveBeenCalled();
  });

  it('ignores editable inputs unless data-scanner-input="true" is set', () => {
    const onScan = vi.fn();
    const { getByTestId } = render(<ScannerHarness onScan={onScan} />);

    typeSequence(getByTestId('normal-input'), 'LOC-A1', 10);
    expect(onScan).not.toHaveBeenCalled();

    typeSequence(getByTestId('scanner-input'), 'LOC-A1', 10);
    expect(onScan).toHaveBeenCalledWith('LOC-A1');
  });

  it('does not fire when disabled', () => {
    const onScan = vi.fn();
    render(<ScannerHarness onScan={onScan} enabled={false} />);

    typeSequence(window, 'ARCHIVE-7', 8);
    expect(onScan).not.toHaveBeenCalled();
  });
});
