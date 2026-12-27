import { beforeEach, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { server } from '../mocks/server';
import { render } from '../utils';
import { SpoolBackupSection } from '../../components/SpoolBackupSection';
import type { SpoolBackupOverview, SpoolBackupSlot } from '../../api/forkApi';

const slot = (tray_id: number, name: string, over: Partial<SpoolBackupSlot> = {}): SpoolBackupSlot => ({
  ams_id: 0, tray_id, name, material: 'PLA', preset: `GF${tray_id}`, color: 'FFFFFFFF', has_chip: false, ...over,
});

let overview: SpoolBackupOverview;
let calls: string[];

const select = (label: string) => screen.findByLabelText(`Backup spool for ${label}`);

describe('SpoolBackupSection', () => {
  beforeEach(() => {
    calls = [];
    overview = {
      free_choice: false,
      links: [],
      slots: [slot(0, 'White'), slot(1, 'Black', { color: '000000FF' }), slot(2, 'Chip', { has_chip: true }), slot(3, 'PETG', { material: 'PETG' })],
    };
    server.use(
      http.get('/api/v1/printers/1/spool-backup', () => HttpResponse.json(overview)),
      http.put('/api/v1/printers/1/spool-backup', async ({ request }) => {
        calls.push(`PUT ${JSON.stringify(await request.json())}`);
        return HttpResponse.json(overview);
      }),
      http.delete('/api/v1/printers/1/spool-backup/:ams/:tray', ({ params }) => {
        calls.push(`DELETE ${params.ams}/${params.tray}`);
        return HttpResponse.json(overview);
      }),
    );
  });

  it('offers only spools of the same material and locks chip spools', async () => {
    render(<SpoolBackupSection printerId={1} canEdit />);
    const options = within(await select('AMS-A 1')).getAllByRole('option') as HTMLOptionElement[];
    expect(options.map((option) => [option.textContent, option.disabled])).toEqual([
      ['No backup spool', false],
      ['AMS-A 2 · Black', false],
      ['AMS-A 3 · Chip (Bambu chip, cannot be changed)', true],
    ]);
    expect(screen.queryByLabelText('Backup spool for AMS-A 4')).not.toBeInTheDocument();
  });

  it('allows chip spools when the printer accepts any choice', async () => {
    overview.free_choice = true;
    render(<SpoolBackupSection printerId={1} canEdit />);
    const option = within(await select('AMS-A 1')).getByRole('option', { name: 'AMS-A 3 · Chip' }) as HTMLOptionElement;
    expect(option.disabled).toBe(false);
  });

  it('sets a backup spool', async () => {
    const user = userEvent.setup();
    render(<SpoolBackupSection printerId={1} canEdit />);
    await user.selectOptions(await select('AMS-A 1'), '0-1');
    await waitFor(() =>
      expect(calls).toEqual(['PUT {"primary":{"ams_id":0,"tray_id":0},"backup":{"ams_id":0,"tray_id":1}}']),
    );
  });

  it('shows the real spool of a matched slot, warns when inactive and undoes the link', async () => {
    const user = userEvent.setup();
    overview.slots[1] = slot(1, 'White', { preset: 'GF0' });
    overview.links = [
      { primary: { ams_id: 0, tray_id: 0 }, backup: { ams_id: 0, tray_id: 1 }, kind: 'matched', active: false, original: { name: 'Black', color: '000000FF' } },
    ];
    render(<SpoolBackupSection printerId={1} canEdit />);
    const field = await select('AMS-A 1');
    expect(field).toHaveDisplayValue('AMS-A 2 · Black');
    expect(screen.getByRole('status')).toHaveTextContent('Currently not active');
    await user.selectOptions(field, '');
    await waitFor(() => expect(calls).toEqual(['DELETE 0/1']));
  });

  it('names slots that already take over and explains a refusal', async () => {
    const user = userEvent.setup();
    overview.slots.push(slot(0, 'White', { ams_id: 1, preset: 'GF0' }));
    server.use(
      http.put('/api/v1/printers/1/spool-backup', () =>
        HttpResponse.json({ detail: { code: 'in_use', message: 'x' } }, { status: 409 }),
      ),
    );
    render(<SpoolBackupSection printerId={1} canEdit />);
    expect((await screen.findAllByText('AMS-B 1 already takes over automatically.')).length).toBeGreaterThan(0);
    await user.selectOptions(await select('AMS-A 1'), '0-1');
    expect(await screen.findByText(/This slot is printing right now/)).toBeInTheDocument();
  });

  it('is read-only without permission', async () => {
    render(<SpoolBackupSection printerId={1} canEdit={false} />);
    expect(await select('AMS-A 1')).toBeDisabled();
  });
});
