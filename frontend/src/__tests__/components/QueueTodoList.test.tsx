import { describe, it, expect, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { render } from '../utils';
import { server } from '../mocks/server';
import { QueueTodoList } from '../../components/QueueTodoList';
import { QueueLoadedFirstToggle } from '../../components/QueueLoadedFirstToggle';

const entry = (kind: string, extra: object = {}) => ({
  kind,
  printer_id: 1,
  printer_name: 'P2S',
  detail: null,
  filaments: [],
  jobs: [{ id: 7, name: 'Benchy' }],
  ...extra,
});

function serve(entries: object[]) {
  server.use(http.get('/api/v1/queue/todo', () => HttpResponse.json(entries)));
}

describe('QueueTodoList', () => {
  it('stays hidden when there is nothing to do', async () => {
    let asked = false;
    server.use(
      http.get('/api/v1/queue/todo', () => {
        asked = true;
        return HttpResponse.json([]);
      }),
    );
    render(<QueueTodoList onStart={vi.fn()} startBusy={false} />);
    await waitFor(() => expect(asked).toBe(true));
    expect(screen.queryByTestId('queue-todo')).not.toBeInTheDocument();
  });

  it('names the filament to load, the printer and the waiting jobs', async () => {
    serve([entry('load_filament', { filaments: [{ type: 'PETG', color: '#000000' }] })]);
    render(<QueueTodoList onStart={vi.fn()} startBusy={false} />);

    const row = (await screen.findByText('Load filament:')).closest('li')!;
    expect(within(row).getByText('PETG')).toBeInTheDocument();
    expect(within(row).getByText('P2S · Benchy')).toBeInTheDocument();
    expect(within(row).queryByRole('button')).not.toBeInTheDocument();
  });

  it('confirms a cleared plate and starts a held job', async () => {
    const cleared: string[] = [];
    serve([entry('plate_clear'), entry('start', { jobs: [{ id: 9, name: 'Box' }] })]);
    server.use(
      http.post('/api/v1/printers/:id/clear-plate', ({ params }) => {
        cleared.push(String(params.id));
        return HttpResponse.json({ success: true, message: '' });
      }),
    );
    const onStart = vi.fn();
    const user = userEvent.setup();
    render(<QueueTodoList onStart={onStart} startBusy={false} />);

    await user.click(await screen.findByRole('button', { name: 'Plate is clear' }));
    await waitFor(() => expect(cleared).toEqual(['1']));
    await user.click(screen.getByRole('button', { name: 'Start' }));
    expect(onStart).toHaveBeenCalledWith(9);
  });
});

it('switches "loaded first" on', async () => {
  let sent: unknown = null;
  server.use(
    http.put('/api/v1/settings/', async ({ request }) => {
      sent = await request.json();
      return HttpResponse.json({});
    }),
  );
  const user = userEvent.setup();
  render(<QueueLoadedFirstToggle enabled={false} />);
  await user.click(screen.getByRole('button', { name: /Loaded first/ }));
  await waitFor(() => expect(sent).toEqual({ queue_loaded_filament_first: true }));
});
