/** Wrong build plate: the menu that slices again for the plate that is really in the printer. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import type { ReactElement } from 'react';
import { render as renderApp } from '../../utils';
import { api, type HMSError, type Printer } from '../../../api/client';
import { PlateMismatchDialog } from '../../../components/plate/PlateMismatchDialog';
import { PlateMatchNotice } from '../../../components/plate/PlateMatchNotice';
import { PlateMismatchWatcher } from '../../../components/plate/PlateMismatchWatcher';
import { LoadedPlateHint } from '../../../components/plate/LoadedPlateHint';
import { isPlateMismatch } from '../../../components/plate/plateFault';
import { SliceJobTrackerProvider } from '../../../contexts/SliceJobTrackerContext';
import { HMSErrorModal } from '../../../components/HMSErrorModal';

vi.mock('../../../components/PrintModal', () => ({
  PrintModal: (props: { libraryFileId?: number; initialSelectedPrinterIds?: number[] }) => (
    <div data-testid="print-modal">{`${props.libraryFileId}:${props.initialSelectedPrinterIds}`}</div>
  ),
}));
vi.mock('../../../components/SliceModal', () => ({
  SliceModal: (props: { source: { id: number }; initialBedType?: string }) => (
    <div data-testid="slice-modal">{`${props.source.id}:${props.initialBedType}`}</div>
  ),
}));

const inTracker = (ui: ReactElement) => <SliceJobTrackerProvider>{ui}</SliceJobTrackerProvider>;
const render = (ui: ReactElement) => {
  const view = renderApp(inTracker(ui));
  return { ...view, rerender: (next: ReactElement) => view.rerender(inTracker(next)) };
};

const REQUEST = { printer_preset: { source: 'local', id: '1' }, bed_type: 'Textured PEI Plate' } as never;
const direct = {
  name: 'Vase',
  sliced_for: 'Textured PEI Plate',
  loaded_bed_type: null,
  is_active_print: true,
  mode: 'direct' as const,
  source: { kind: 'libraryFile' as const, id: 5, filename: 'vase.stl' },
  request: REQUEST,
};
const done = (bed: string) =>
  ({ job_id: 9, status: 'completed', progress: null, result: { library_file_id: 77, name: 'vase', print_time_seconds: 3600, filament_used_g: 12, filament_used_mm: 1, used_embedded_settings: false, bed_type: bed } }) as never;

const mismatch = { code: '0x8051', attr: 0x05008051, module: 5, severity: 2, full_code: '05008051', description: 'Plate' } as HMSError;

function open(overrides = {}) {
  vi.spyOn(api, 'getPlateReslice').mockResolvedValue({ ...direct, ...overrides });
  const onClose = vi.fn();
  render(<PlateMismatchDialog printerId={3} printerName="P2S" onClose={onClose} />);
  return onClose;
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, 'setLoadedPlate').mockResolvedValue({ loaded_bed_type: null });
  vi.spyOn(api, 'getPrinters').mockResolvedValue([]);
});

describe('PlateMismatchDialog', () => {
  it('slices with the same settings for the chosen plate, then stops the old print before printing', async () => {
    const user = userEvent.setup();
    const slice = vi.spyOn(api, 'sliceLibraryFile').mockResolvedValue({ job_id: 9 } as never);
    vi.spyOn(api, 'getSliceJob').mockResolvedValue(done('Cool Plate (SuperTack)'));
    const stop = vi.spyOn(api, 'stopPrint').mockResolvedValue({} as never);
    open();

    expect(await screen.findByText('Sliced for: Textured PEI Plate')).toBeInTheDocument();
    const reslice = screen.getByRole('button', { name: 'Re-slice' });
    expect(reslice).toBeDisabled();
    expect(screen.getByRole('button', { name: /Textured PEI Plate/ })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: /SuperTack/ }));
    await user.click(reslice);

    expect(await screen.findByText(/^Ready for/)).toBeInTheDocument();
    expect(slice).toHaveBeenCalledWith(5, { ...(REQUEST as object), bed_type: 'Cool Plate (SuperTack)' });
    expect(api.setLoadedPlate).toHaveBeenCalledWith(3, 'Cool Plate (SuperTack)');
    expect(stop).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Stop old print and continue' }));
    expect(await screen.findByTestId('print-modal')).toHaveTextContent('77:3');
    expect(stop).toHaveBeenCalledWith(3);
  });

  it('does not offer the result when the slicer kept the old plate', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'sliceLibraryFile').mockResolvedValue({ job_id: 9 } as never);
    vi.spyOn(api, 'getSliceJob').mockResolvedValue(done('Textured PEI Plate'));
    open({ loaded_bed_type: 'Cool Plate' });
    await user.click(await screen.findByRole('button', { name: 'Re-slice' }));
    expect(await screen.findByText(/calculated for Textured PEI Plate again/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Stop old print/ })).not.toBeInTheDocument();
  });

  it('shows why slicing failed and lets the user try again', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'sliceLibraryFile').mockRejectedValue(new Error('sidecar unreachable'));
    open({ loaded_bed_type: 'Cool Plate' });
    await user.click(await screen.findByRole('button', { name: 'Re-slice' }));
    expect(await screen.findByText('sidecar unreachable')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();
  });

  it('opens the slice window with the plate when the settings are unknown', async () => {
    const user = userEvent.setup();
    open({ mode: 'dialog', request: null });
    await user.click(await screen.findByRole('button', { name: /Engineering Plate/ }));
    await user.click(screen.getByRole('button', { name: 'Open slice window' }));
    expect(await screen.findByTestId('slice-modal')).toHaveTextContent('5:Engineering Plate');
  });

  it('explains what to do when the model is gone', async () => {
    open({ mode: 'none', source: null, request: null });
    expect(await screen.findByText(/no longer available/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Re-slice' })).not.toBeInTheDocument();
  });

  it('prints without stopping anything when the file was never started', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'sliceLibraryFile').mockResolvedValue({ job_id: 9 } as never);
    vi.spyOn(api, 'getSliceJob').mockResolvedValue(done('Cool Plate'));
    const stop = vi.spyOn(api, 'stopPrint').mockResolvedValue({} as never);
    open({ loaded_bed_type: 'Cool Plate', is_active_print: false });
    await user.click(await screen.findByRole('button', { name: 'Re-slice' }));
    await user.click(await screen.findByRole('button', { name: 'Print' }));
    expect(await screen.findByTestId('print-modal')).toBeInTheDocument();
    expect(stop).not.toHaveBeenCalled();
  });
});

describe('PlateMatchNotice', () => {
  const printers = [{ id: 3, name: 'P2S', loaded_bed_type: 'Cool Plate' }] as Printer[];
  const notice = (bedType: string | null, ids: number[]) => (
    <form onSubmit={(event) => event.preventDefault()}>
      <PlateMatchNotice bedType={bedType} printers={printers} selectedPrinterIds={ids} target={{ libraryFileId: 8 }} onPrinted={vi.fn()} />
    </form>
  );

  it('warns only for a selected printer with another plate', () => {
    const { rerender } = render(notice('Textured PEI Plate', []));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    rerender(notice('Cool Plate', [3]));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    rerender(notice(null, [3]));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    rerender(notice('Textured PEI Plate', [3]));
    expect(screen.getByRole('alert')).toHaveTextContent('the last plate used was Cool Plate, but this file is for Textured PEI Plate');
  });

  it('remembers the plate, or opens the menu for this file', async () => {
    const user = userEvent.setup();
    const load = vi.spyOn(api, 'getPlateReslice').mockResolvedValue({ ...direct, is_active_print: false });
    render(notice('Textured PEI Plate', [3]));
    await user.click(screen.getByRole('button', { name: 'Textured PEI Plate is in there' }));
    expect(api.setLoadedPlate).toHaveBeenCalledWith(3, 'Textured PEI Plate');
    await user.click(screen.getByRole('button', { name: 'Re-slice for Cool Plate' }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    expect(load).toHaveBeenCalledWith(3, { libraryFileId: 8 });
  });
});

describe('PlateMismatchWatcher', () => {
  it('reports a wrong plate once and again after it was cleared', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getPlateReslice').mockResolvedValue(direct);
    let client!: QueryClient;
    const Grab = () => {
      client = useQueryClient();
      return null;
    };
    render(<><Grab /><PlateMismatchWatcher /></>);
    const push = (errors: HMSError[], connected = true) =>
      act(async () => {
        client.setQueryData(['printerStatus', 3], { id: 3, name: 'P2S', connected, hms_errors: errors });
      });
    const text = 'P2S: the build plate does not match the file';
    await push([mismatch]);
    await push([mismatch]);
    expect(await screen.findAllByText(text)).toHaveLength(1);
    await push([], false);
    await push([mismatch]);
    expect(screen.getAllByText(text)).toHaveLength(1);

    await user.click(screen.getByRole('button', { name: 'Re-slice for this plate' }));
    expect(await screen.findByRole('dialog')).toHaveTextContent('Wrong plate in P2S');
  });
});

describe('LoadedPlateHint', () => {
  it('offers the plate of the printer the profile is for', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getPrinters').mockResolvedValue([
      { id: 1, name: 'Workshop', model: 'P2S', loaded_bed_type: 'Cool Plate' },
      { id: 2, name: 'Other', model: 'A1', loaded_bed_type: 'Textured PEI Plate' },
    ] as Printer[]);
    const onApply = vi.fn();
    render(<LoadedPlateHint printerPresetName="Bambu Lab P2S 0.4 nozzle" value={null} onApply={onApply} />);
    expect(await screen.findByText('Last in Workshop: Cool Plate')).toBeInTheDocument();
    expect(screen.queryByText(/Last in Other/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Use' }));
    expect(onApply).toHaveBeenCalledWith('Cool Plate');
  });

  it('knows the long name of a model', async () => {
    vi.spyOn(api, 'getPrinters').mockResolvedValue([
      { id: 1, name: 'Office', model: 'X1C', loaded_bed_type: 'Cool Plate' },
    ] as Printer[]);
    render(
      <LoadedPlateHint printerPresetName="Bambu Lab X1 Carbon 0.4 nozzle" modelNames={{ X1C: 'X1 Carbon' }} value={null} onApply={vi.fn()} />,
    );
    expect(await screen.findByText(/Last in Office/)).toBeInTheDocument();
  });

  it('does not mix up A1 and A1 mini', async () => {
    const load = vi.spyOn(api, 'getPrinters').mockResolvedValue([
      { id: 2, name: 'Big', model: 'A1', loaded_bed_type: 'Cool Plate' },
      { id: 3, name: 'Small', model: 'A1 Mini', loaded_bed_type: 'Cool Plate' },
    ] as Printer[]);
    render(<LoadedPlateHint printerPresetName="Bambu Lab A1 mini 0.4 nozzle" value={null} onApply={vi.fn()} />);
    await waitFor(() => expect(load).toHaveBeenCalled());
    expect(await screen.findByText(/Last in Small/)).toBeInTheDocument();
    expect(screen.queryByText(/Last in Big/)).not.toBeInTheDocument();
  });
});

describe('HMSErrorModal', () => {
  it('offers the menu only for a plate mismatch', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getPlateReslice').mockResolvedValue(direct);
    const other = { ...mismatch, full_code: '05008061', attr: 0x05008061, code: '0x8061' } as HMSError;
    const onClose = vi.fn();
    render(<HMSErrorModal printerName="P2S" printerId={3} errors={[mismatch, other]} onClose={onClose} hasPermission={() => true} />);
    await user.click(screen.getByRole('button', { name: 'Re-slice for this plate' }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(onClose).not.toHaveBeenCalled();
  });

  it('recognises the fault with and without full_code', () => {
    expect(isPlateMismatch(mismatch)).toBe(true);
    expect(isPlateMismatch({ ...mismatch, full_code: undefined, attr: 0x03008011 } as HMSError)).toBe(true);
    expect(isPlateMismatch({ ...mismatch, full_code: '05008061' } as HMSError)).toBe(false);
  });
});
