import { describe, it, expect, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { server } from '../mocks/server';
import { render } from '../utils';
import { FarmLoopCockpit, type ExtendedAutoPlateChange } from '../../components/FarmLoopCockpit';

const auto = (mode: ExtendedAutoPlateChange['mode']) =>
  ({
    enabled: true,
    cooldown_bed_temp: 45,
    max_wait_seconds: 1800,
    poll_seconds: 10,
    skip_if_offline: true,
    last_run: null,
    mode,
  }) as unknown as ExtendedAutoPlateChange;

describe('FarmLoopCockpit ejector controls', () => {
  it('offers the toolhead eject switch and saves it', async () => {
    const puts: unknown[] = [];
    let enabled = false;
    server.use(
      http.get('/api/v1/automation/ejector/config', () => HttpResponse.json({ enabled, mode: 'toolhead_sweep' })),
      http.put('/api/v1/automation/ejector/config', async ({ request }) => {
        const body = (await request.json()) as { enabled: boolean };
        puts.push(body);
        enabled = body.enabled;
        return HttpResponse.json({ enabled });
      }),
    );
    render(<FarmLoopCockpit printerId={1} autoPlateChange={auto('toolhead_sweep')} canControl onModeChange={vi.fn()} />);

    const box = await screen.findByRole('checkbox');
    await waitFor(() => expect(box).not.toBeDisabled());
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(puts).toEqual([{ enabled: true }]));
  });

  it('does not offer the GPIO ejector as a new choice and warns when it is set', () => {
    const { rerender } = render(
      <FarmLoopCockpit printerId={1} autoPlateChange={auto('plate_changer')} canControl onModeChange={vi.fn()} />,
    );
    const gpio = screen.getByRole('option', { name: /GPIO/ }) as HTMLOptionElement;
    expect(gpio.disabled).toBe(true);
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();

    rerender(<FarmLoopCockpit printerId={1} autoPlateChange={auto('gpio_ejector')} canControl onModeChange={vi.fn()} />);
    expect(screen.getByText(/not wired to hardware|nicht an die Hardware angebunden/)).toBeInTheDocument();
  });
});
