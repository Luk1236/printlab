/**
 * Kiosk-Seite: Beschriftung und Meldung der Schnellaktionen müssen zur Wirkung passen.
 */

import { beforeEach, describe, expect, it } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { render } from '../utils';
import { server } from '../mocks/server';
import { KioskModePage } from '../../pages/KioskModePage';

let sent: Array<Record<string, unknown>> = [];

describe('KioskModePage quick actions', () => {
  beforeEach(() => {
    sent = [];
    server.use(
      http.get('/api/v1/kiosk/status', () =>
        HttpResponse.json({
          printers: [
            {
              id: 7,
              name: 'Werkstatt P2S',
              model: 'P2S',
              state: 'RUNNING',
              progress_percent: 40,
              nozzle_temp: 220,
              bed_temp: 55,
              current_layer: 3,
              total_layers: 10,
              current_job: 'benchy',
            },
          ],
          total_printers: 1,
          active_printing_count: 1,
          attention_needed_count: 0,
          sd_wear_guard: {},
        }),
      ),
      http.post('/api/v1/kiosk/printers/7/quick-action', async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        sent.push(body);
        return HttpResponse.json({ success: true, printer_id: 7, action: body.action, message: `done ${body.action}` });
      }),
    );
  });

  it('calls the stop button what it does and asks before stopping', async () => {
    render(<KioskModePage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Stop print' }));

    expect(screen.queryByText(/E-STOP/)).not.toBeInTheDocument();
    expect(screen.getByText(/not an emergency stop/)).toBeInTheDocument();
    expect(sent).toEqual([]);

    await userEvent.click(screen.getByRole('button', { name: 'Yes, stop' }));
    await waitFor(() => expect(sent).toEqual([{ action: 'e_stop', confirmed: true }]));
    expect(await screen.findByText('done e_stop')).toBeInTheDocument();
  });

  it.each([
    ['Plate Cleared', { action: 'plate_clear', confirmed: false }],
    ['PLA 220/55', { action: 'preheat', preset: 'PLA', confirmed: false }],
    ['PETG 250/70', { action: 'preheat', preset: 'PETG', confirmed: false }],
    ['Light', { action: 'toggle_light', confirmed: false }],
    ['Refresh AMS', { action: 'ams_sync', confirmed: false }],
  ])('sends the action behind "%s"', async (name, body) => {
    render(<KioskModePage />);
    await userEvent.click(await screen.findByRole('button', { name }));
    await waitFor(() => expect(sent).toEqual([body]));
  });

  it('shows the state in words and no temperature without a connection', async () => {
    server.use(
      http.get('/api/v1/kiosk/status', () =>
        HttpResponse.json({
          printers: [
            {
              id: 7,
              name: 'Werkstatt P2S',
              model: 'P2S',
              state: 'OFFLINE',
              progress_percent: 0,
              nozzle_temp: null,
              bed_temp: null,
              current_layer: 0,
              total_layers: 0,
              current_job: '',
            },
          ],
          total_printers: 1,
          active_printing_count: 0,
          attention_needed_count: 1,
          sd_wear_guard: {},
        }),
      ),
    );
    render(<KioskModePage />);
    expect(await screen.findByText('Offline')).toBeInTheDocument();
    expect(screen.getAllByText('–')).toHaveLength(2);
  });

  it('shows the error when the printer is not connected', async () => {
    server.use(
      http.post('/api/v1/kiosk/printers/7/quick-action', () =>
        HttpResponse.json({ detail: 'Werkstatt P2S ist nicht verbunden.' }, { status: 400 }),
      ),
    );
    render(<KioskModePage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Light' }));
    expect(await screen.findByText('Werkstatt P2S ist nicht verbunden.')).toBeInTheDocument();
  });
});
