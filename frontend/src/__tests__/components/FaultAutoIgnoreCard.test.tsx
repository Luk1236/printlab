import { beforeEach, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { server } from '../mocks/server';
import { render } from '../utils';
import { FaultAutoIgnoreCard } from '../../components/FaultAutoIgnoreCard';
import { faultsToPrompt } from '../../utils/faultRules';

const groups = ['plate_type', 'plate_marker', 'plate_missing', 'camera', 'first_layer', 'spaghetti'];
const answer = (on: string[]) => ({
  groups: groups.map((key) => ({ key, enabled: on.includes(key), risky: key === 'plate_missing' })),
  history: [{ at: '2026-12-27T10:00:00+00:00', code: '05008051', description: 'Wrong plate.' }],
});

describe('FaultAutoIgnoreCard', () => {
  let saved: unknown;

  beforeEach(() => {
    saved = undefined;
    server.use(
      http.get('/api/v1/printers/', () => HttpResponse.json([{ id: 1, name: 'P2S' }])),
      http.get('/api/v1/printers/1/fault-auto-ignore', () => HttpResponse.json(answer(['camera']))),
      http.put('/api/v1/printers/1/fault-auto-ignore', async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json(answer((saved as { groups: string[] }).groups));
      }),
    );
  });

  it('shows every group with a text and the last ignored errors', async () => {
    render(<FaultAutoIgnoreCard />);
    expect(await screen.findByText('Wrong build plate')).toBeInTheDocument();
    expect(screen.queryByText(/faultAutoIgnore\./)).not.toBeInTheDocument();
    expect(screen.getAllByRole('switch')).toHaveLength(groups.length);
    expect(screen.getByText(/0500-8051 · Wrong plate\./)).toBeInTheDocument();
  });

  it('adds and removes a group', async () => {
    const user = userEvent.setup();
    render(<FaultAutoIgnoreCard />);
    await user.click(within(await screen.findByTestId('ignore-plate_type')).getByRole('switch'));
    await waitFor(() => expect(saved).toEqual({ groups: ['camera', 'plate_type'] }));
    await waitFor(() => expect(within(screen.getByTestId('ignore-camera')).getByRole('switch')).toBeEnabled());
    await user.click(within(screen.getByTestId('ignore-camera')).getByRole('switch'));
    await waitFor(() => expect(saved).toEqual({ groups: ['plate_type'] }));
  });

  it('keeps the error window closed while PrintLab handles the fault', () => {
    const fault = { code: '0x8051', attr: 0, module: 5, severity: 2, full_code: '05008051', description: 'Wrong plate.' };
    expect(faultsToPrompt([fault], 'PAUSE')).toHaveLength(1);
    expect(faultsToPrompt([{ ...fault, auto_ignored: true }], 'PAUSE')).toHaveLength(0);
  });
});
