/**
 * Priorität eines Druckers für Any-model-Aufträge im Bearbeiten-Dialog (#2915).
 * Leer löscht den Wert, 0 ist ein echter erster Platz.
 */

import { describe, it, expect, beforeEach } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { render } from '../utils';
import { PrintersPage } from '../../pages/PrintersPage';
import { http, HttpResponse } from 'msw';
import { server } from '../mocks/server';

const basePrinter = {
  id: 1,
  name: 'X1 Carbon',
  ip_address: '192.168.1.100',
  serial_number: '00M09A350100001',
  access_code: '12345678',
  model: 'X1C',
  enabled: true,
  location: null,
  auto_archive: true,
  is_active: true,
  created_at: '2024-01-01T00:00:00Z',
  updated_at: '2024-01-01T00:00:00Z',
};

const mockStatus = {
  connected: true,
  state: 'IDLE',
  progress: 0,
  layer_num: 0,
  total_layers: 0,
  temperatures: { nozzle: 25, bed: 25, chamber: 25 },
  remaining_time: 0,
  filename: null,
  wifi_signal: -50,
  vt_tray: [],
};

let sent: Record<string, unknown> | null = null;

function useServer(dispatchPriority: number | null) {
  server.use(
    http.get('/api/v1/printers/', () => HttpResponse.json([{ ...basePrinter, dispatch_priority: dispatchPriority }])),
    http.get('/api/v1/printers/:id/status', () => HttpResponse.json(mockStatus)),
    http.get('/api/v1/queue/', () => HttpResponse.json([])),
    http.post('/api/v1/printers/diagnostic', () =>
      HttpResponse.json({ printer_id: null, ip_address: '192.168.1.100', overall: 'ok', checks: [] }),
    ),
    http.patch('/api/v1/printers/:id', async ({ request }) => {
      sent = (await request.json()) as Record<string, unknown>;
      return HttpResponse.json({ ...basePrinter, ...sent });
    }),
  );
}

async function openEditModal() {
  render(<PrintersPage />);
  await waitFor(() => expect(screen.getByText('X1 Carbon')).toBeInTheDocument());
  const menuBtn = [...document.querySelectorAll('button')].find((b) => b.querySelector('.lucide-ellipsis-vertical'))!;
  await userEvent.click(menuBtn);
  await userEvent.click(await screen.findByRole('button', { name: /^edit$/i }));
  await screen.findByText('Edit Printer');
  return screen.getByLabelText(/priority for any-model jobs/i) as HTMLInputElement;
}

async function save() {
  await userEvent.click(screen.getByRole('button', { name: /save changes/i }));
  await waitFor(() => expect(sent).not.toBeNull());
}

describe('EditPrinterModal: Priorität für Any-model-Aufträge', () => {
  beforeEach(() => {
    sent = null;
  });

  it('zeigt den gespeicherten Wert und schickt eine Änderung', async () => {
    useServer(2);
    const input = await openEditModal();
    expect(input.value).toBe('2');

    await userEvent.clear(input);
    await userEvent.type(input, '0');
    await save();

    expect(sent?.dispatch_priority).toBe(0);
  });

  it('leer schickt null und löscht damit die Priorität', async () => {
    useServer(5);
    const input = await openEditModal();

    await userEvent.clear(input);
    await save();

    expect(sent?.dispatch_priority).toBeNull();
  });

  it('ohne Wert bleibt das Feld leer', async () => {
    useServer(null);
    const input = await openEditModal();

    expect(input.value).toBe('');
  });
});
