import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, type HMSError } from '../../api/client';
import { FaultWatcher } from '../../components/FaultWatcher';
import { render } from '../utils';

const marker: HMSError = {
  attr: 0x0c008009, code: '0x8009', severity: 2, full_code: '0C008009', description: 'Marker not found.', actions: [], job_id: '7',
};

function setup() {
  let client!: QueryClient;
  const Grab = () => {
    client = useQueryClient();
    return null;
  };
  render(<><Grab /><FaultWatcher /></>);
  return (errors: HMSError[], over: Record<string, unknown> = {}, id = 3) =>
    act(async () => {
      client.setQueryData(['printerStatus', id], { id, name: `P${id}`, connected: true, state: 'PAUSE', hms_errors: errors, ...over });
    });
}

describe('FaultWatcher', () => {
  beforeEach(() => sessionStorage.clear());

  it('opens once per fault and again after the fault came back', async () => {
    const user = userEvent.setup();
    const push = setup();
    await push([marker]);
    expect(await screen.findByText('Marker not found.')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByText('Marker not found.')).not.toBeInTheDocument());
    await push([marker]);
    await push([], { connected: false });
    await push([marker]);
    expect(screen.queryByText('Marker not found.')).not.toBeInTheDocument();
    await push([]);
    await push([marker]);
    expect(await screen.findByText('Marker not found.')).toBeInTheDocument();
  });

  it('closes when the fault is solved at the printer and shows printers one after the other', async () => {
    const push = setup();
    await push([marker]);
    await push([marker], {}, 4);
    expect(await screen.findByText('Errors - P3')).toBeInTheDocument();
    await push([]);
    expect(await screen.findByText('Errors - P4')).toBeInTheDocument();
    await push([], {}, 4);
    await waitFor(() => expect(screen.queryByText('Errors - P4')).not.toBeInTheDocument());
  });

  it('ignores or stops only after a confirmation', async () => {
    const user = userEvent.setup();
    const send = vi.spyOn(api, 'executeHMSAction').mockResolvedValue({ success: true, message: '' });
    const push = setup();
    await push([marker]);
    await user.click(await screen.findByRole('button', { name: 'Ignore and keep printing' }));
    expect(send).not.toHaveBeenCalled();
    await user.click(screen.getAllByRole('button', { name: 'Ignore and keep printing' }).at(-1)!);
    await waitFor(() => expect(send).toHaveBeenCalledWith(3, { action: 'RESUME_PRINTING', print_error: '0C008009', job_id: '7' }));

    await push([]);
    await push([marker]);
    await user.click(await screen.findByRole('button', { name: 'Stop Printing' }));
    await user.click(screen.getAllByRole('button', { name: 'Stop Printing' }).at(-1)!);
    await waitFor(() => expect(send).toHaveBeenLastCalledWith(3, { action: 'STOP_PRINTING', print_error: '0C008009', job_id: '7' }));
  });
});
