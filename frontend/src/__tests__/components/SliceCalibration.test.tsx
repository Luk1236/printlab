/** Kalibrierung: Fenster öffnet sich nach dem Testdruck, Werte werden geprüft und gespeichert, Karte zeigt sie. */
import { beforeEach, describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { render } from '../utils';
import { server } from '../mocks/server';
import { SliceJobTrackerProvider } from '../../contexts/SliceJobTrackerContext';
import { CalibrationCard } from '../../components/calibration/CalibrationCard';
import { CalibrationPrompt } from '../../components/calibration/CalibrationPrompt';
import {
  CALIBRATION_FIELDS,
  parseCalibrationValue,
  type CalibrationState,
} from '../../components/calibration/sliceCalibration';

const PRINT = {
  archive_id: 7,
  test: 'temperature',
  name: 'Temperature Tower',
  material: 'PETG',
  nozzle: 0.6,
  printer_model: 'P2S',
  bed_type: 'Textured PEI Plate',
};
const STATE: CalibrationState = {
  enabled: true,
  hints: [{ kind: 'next', test: 'first_layer', material: 'PLA', filament: '', nozzle: '0.4', printer_model: '' }],
  entries: [
    {
      id: 'abc',
      test: 'temperature',
      material: 'PLA',
      filament: '',
      nozzle: '0.4',
      printer_model: '',
      bed_type: '',
      values: { nozzle_temperature: 205 },
      active: true,
      saved_at: '2026-12-22T10:00:00+00:00',
      history: [{ values: { nozzle_temperature: 210 }, saved_at: '2026-12-01T10:00:00+00:00' }],
    },
  ],
};

let saved: Record<string, unknown>[];
let dismissed: string[];

beforeEach(() => {
  saved = [];
  dismissed = [];
  sessionStorage.clear();
  server.use(
    http.get('/api/v1/slice-calibration', () => HttpResponse.json(STATE)),
    http.get('/api/v1/slice-calibration/pending', () => HttpResponse.json(saved.length ? [] : [PRINT])),
    http.post('/api/v1/slice-calibration', async ({ request }) => {
      saved.push((await request.json()) as Record<string, unknown>);
      return HttpResponse.json(STATE);
    }),
    http.post('/api/v1/slice-calibration/pending/:id/dismiss', ({ params }) => {
      dismissed.push(String(params.id));
      return new HttpResponse(null, { status: 204 });
    }),
    http.get('/api/v1/printers/', () => HttpResponse.json([])),
  );
});

describe('parseCalibrationValue', () => {
  it('nimmt Komma und Punkt und lehnt Unsinn ab', () => {
    const flow = CALIBRATION_FIELDS.initial_layer_flow_ratio;
    expect(parseCalibrationValue('0,92', flow)).toBe(0.92);
    expect(parseCalibrationValue(' 1.05 ', flow)).toBe(1.05);
    expect(parseCalibrationValue('9', flow)).toBeNull();
    expect(parseCalibrationValue('abc', flow)).toBeNull();
    expect(parseCalibrationValue('', flow)).toBeNull();
  });
});

describe('CalibrationPrompt', () => {
  it('öffnet sich nach dem Testdruck und speichert mit den Angaben des Drucks', async () => {
    render(<CalibrationPrompt />);
    const dialog = await screen.findByRole('dialog');
    const save = within(dialog).getByRole('button', { name: 'Save' });
    const input = within(dialog).getByLabelText(/Nozzle temperature/);
    expect(save).toBeDisabled();
    fireEvent.change(input, { target: { value: '500' } });
    expect(save).toBeDisabled();
    fireEvent.change(input, { target: { value: '235' } });
    fireEvent.click(save);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(saved).toEqual([
      {
        test: 'temperature',
        values: { nozzle_temperature: 235 },
        material: 'PETG',
        filament: '',
        nozzle: 0.6,
        printer_model: 'P2S',
        bed_type: '',
        archive_id: 7,
        replace_id: '',
      },
    ]);
  });

  it('„Später“ schließt nur, „Nicht mehr fragen“ meldet es dem Server', async () => {
    const first = render(<CalibrationPrompt />);
    fireEvent.click(await screen.findByRole('button', { name: 'Later' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(dismissed).toEqual([]);
    first.unmount();
    sessionStorage.clear();
    render(<CalibrationPrompt />);
    fireEvent.click(await screen.findByRole('button', { name: "Don't ask again" }));
    await waitFor(() => expect(dismissed).toEqual(['7']));
  });
});

describe('CalibrationCard', () => {
  it('zeigt die vier Tests, Werte, Verlauf und Vorschlag', async () => {
    render(<CalibrationCard canUpdate />);
    expect(await screen.findByText('Nozzle temperature: 205 °C')).toBeInTheDocument();
    expect(screen.getByText(/Before: Nozzle temperature: 210 °C/)).toBeInTheDocument();
    expect(screen.getByText('Next: print "First layer flow".')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Enter result' })).toHaveLength(4);
  });

  it('legt den Testdruck ab und öffnet damit das Slice-Fenster', async () => {
    const requested: unknown[] = [];
    server.use(
      http.post('/api/v1/slice-calibration/models/:test', async ({ params, request }) => {
        requested.push([params.test, await request.json()]);
        return HttpResponse.json({ id: 42, filename: 'Kalibrierung Temperaturturm PETG.3mf' });
      }),
    );
    render(
      <SliceJobTrackerProvider>
        <CalibrationCard canUpdate />
      </SliceJobTrackerProvider>,
    );
    const buttons = await screen.findAllByRole('button', { name: 'Start test print' });
    expect(buttons).toHaveLength(4);
    fireEvent.change(screen.getByLabelText('Material'), { target: { value: 'PETG' } });
    fireEvent.click(buttons[0]);
    expect(await screen.findByText(/Kalibrierung Temperaturturm PETG/)).toBeInTheDocument();
    expect(requested).toEqual([['temperature', { material: 'PETG' }]]);
  });

  it('übernimmt beim Bearbeiten die alten Werte', async () => {
    render(<CalibrationCard canUpdate />);
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    expect(screen.getByLabelText(/Nozzle temperature/)).toHaveValue('205');
  });

  it('ist ohne Recht nur zum Lesen', async () => {
    render(<CalibrationCard canUpdate={false} />);
    await screen.findByText('Nozzle temperature: 205 °C');
    expect(screen.queryByRole('button', { name: 'Enter result' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
  });
});
