import { describe, expect, it } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { AcceptanceCard } from '../../components/settings/AcceptanceCard';
import { ACCEPTANCE_STEPS } from '../../components/settings/acceptanceSteps';
import { ExternalBackupCard } from '../../components/settings/ExternalBackupCard';
import { TrialBadge } from '../../components/TrialBadge';
import { server } from '../mocks/server';
import { render } from '../utils';

const open = () => Object.keys(ACCEPTANCE_STEPS).map((key) => ({ key, result: null as string | null }));

describe('Abnahme am Drucker', () => {
  it('nimmt das Kennzeichen weg, sobald die Funktion bestätigt ist', async () => {
    const features = open();
    server.use(
      http.get('/api/v1/acceptance', () => HttpResponse.json({ features })),
      http.put('/api/v1/acceptance/spool_backup', async ({ request }) => {
        const { result } = (await request.json()) as { result: string };
        const at = '2026-12-28T10:00:00+00:00';
        return HttpResponse.json({
          features: features.map((entry) => (entry.key === 'spool_backup' ? { ...entry, result, at, version: '9.9.9' } : entry)),
        });
      }),
    );
    const user = userEvent.setup();
    render(
      <>
        <TrialBadge feature="spool_backup" />
        <AcceptanceCard canControl />
      </>,
    );
    const row = await screen.findByTestId('acceptance-spool_backup');
    expect(screen.getByText('Trial')).toBeInTheDocument();
    expect(screen.getByText(`0 of ${features.length} confirmed`)).toBeInTheDocument();
    await user.click(within(row).getByRole('button', { name: 'Works' }));
    await waitFor(() => expect(screen.queryByText('Trial')).toBeNull());
    expect(row).toHaveTextContent('v9.9.9');
    expect(within(row).getByRole('button', { name: 'Reset' })).toBeInTheDocument();
  });

  it('zeigt ohne Steuerrecht keine Knöpfe', async () => {
    server.use(http.get('/api/v1/acceptance', () => HttpResponse.json({ features: open() })));
    render(<AcceptanceCard canControl={false} />);
    await screen.findByTestId('acceptance-emergency_stop');
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('Sicherung auf USB-Stick oder NAS', () => {
  const base = { target: null, source: null, reachable: false, drives: [], last: null };

  it('sichert auf den gewählten Datenträger', async () => {
    const drives = ['/media/a', '/media/b'].map((path) => ({ path, free_bytes: 32e9, total_bytes: 64e9 }));
    let body: unknown;
    server.use(
      http.get('/api/v1/external-backup', () => HttpResponse.json({ ...base, drives })),
      http.put('/api/v1/external-backup', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...base, drives, target: '/media/b/printlab-sicherung', source: 'app', reachable: true });
      }),
      http.post('/api/v1/external-backup/run', () =>
        HttpResponse.json({
          ...base,
          target: '/media/b/printlab-sicherung',
          source: 'app',
          reachable: true,
          last: { ok: false, detail: 'Stick voll', at: '2026-12-28T10:00:00' },
        }),
      ),
    );
    const user = userEvent.setup();
    render(<ExternalBackupCard />);
    await user.selectOptions(await screen.findByLabelText('Drive'), '/media/b');
    await user.click(screen.getByRole('button', { name: 'Back up here' }));
    expect(await screen.findByText('/media/b/printlab-sicherung')).toBeInTheDocument();
    expect(body).toEqual({ drive: '/media/b' });
    await user.click(screen.getByRole('button', { name: 'Back up now' }));
    expect((await screen.findAllByText(/Stick voll/)).length).toBeGreaterThan(0);
  });

  it('lässt ein fest eingetragenes Ziel stehen und warnt, wenn es fehlt', async () => {
    server.use(http.get('/api/v1/external-backup', () => HttpResponse.json({ ...base, target: '/mnt/nas', source: 'env' })));
    render(<ExternalBackupCard />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Not reachable');
    expect(screen.queryByRole('button', { name: 'Switch off' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Back up now' })).toBeDisabled();
  });
});
