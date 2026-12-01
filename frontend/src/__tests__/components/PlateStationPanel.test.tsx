import { describe, it, expect, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { server } from '../mocks/server';
import { render } from '../utils';
import { PlateStationPanel } from '../../components/PlateStationPanel';

const status = (station: Record<string, unknown> = {}) => ({
  magazine: { total_slots: 6, ready_count: 3, dirty_count: 1, full_count: 1, empty_count: 1 },
  station: {
    is_swapping: false,
    is_washing: false,
    active_plate_slot: 1,
    ipa_level_pct: 3,
    error_message: null,
    current_phase: null,
    ...station,
  },
  driver: { simulated: true, is_homed: false },
  phases: [{ id: 'grip_plate', label: 'Platte greifen' }],
});

function useStation(body: unknown, calls: string[]) {
  server.use(
    http.get('/api/v1/fleet/plate-station/status', () => HttpResponse.json(body)),
    http.post('/api/v1/fleet/plate-station/:action', ({ params, request }) => {
      calls.push(`${String(params.action)}?${new URL(request.url).searchParams.get('printer_id')}`);
      return HttpResponse.json({ status: 'ok', message: 'OK' });
    }),
    http.post('/api/v1/fleet/plate-station/ipa/refill', ({ request }) => {
      calls.push(`ipa?${new URL(request.url).searchParams.get('printer_id')}`);
      return HttpResponse.json({ status: 'ok', message: 'IPA ok' });
    }),
  );
}

describe('PlateStationPanel', () => {
  it('shows magazine and IPA level and sends home, IPA refill and abort for the printer', async () => {
    const calls: string[] = [];
    useStation(status(), calls);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<PlateStationPanel printerId={2} canControl />);

    expect(await screen.findByText(/3 %/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Home|Referenzfahrt/ }));
    await userEvent.click(screen.getByRole('button', { name: /IPA/ }));
    await userEvent.click(screen.getByRole('button', { name: /Abort|Abbrechen/ }));
    await waitFor(() => expect(calls).toEqual(['home?2', 'ipa?2', 'abort?2']));
  });

  it('keeps abort available while a swap is running', async () => {
    useStation(status({ is_swapping: true, current_phase: 'grip_plate' }), []);
    render(<PlateStationPanel printerId={1} canControl />);

    expect(await screen.findByText(/Platte greifen/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Swap plate|Platte wechseln/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /Abort|Abbrechen/ })).not.toBeDisabled();
  });
});
