import { describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { BedTypeDropdown } from '../../components/plate/BedTypeDropdown';
import { BuildPlatesCard } from '../../components/plate/BuildPlatesCard';
import { server } from '../mocks/server';
import { render } from '../utils';

const plate = {
  id: 'p1',
  name: 'Clone PEI',
  base: 'Textured PEI Plate',
  bed_temp: 60,
  materials: ['PLA'],
  ignore: ['plate_marker'],
};

function serve(plates: object[] = [plate], loaded = {}) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  const record = async (request: Request) => {
    const text = await request.text();
    calls.push({ method: request.method, path: new URL(request.url).pathname, body: text ? JSON.parse(text) : null });
  };
  server.use(
    http.get('/api/v1/printers/', () => HttpResponse.json([{ id: 1, name: 'P2S', model: 'P2S' }])),
    http.get('/api/v1/build-plates', () => HttpResponse.json({ plates, loaded })),
    http.post('/api/v1/build-plates', async ({ request }) => {
      await record(request);
      return HttpResponse.json(plate, { status: 201 });
    }),
    http.put('/api/v1/build-plates/loaded/1', async ({ request }) => {
      await record(request);
      return HttpResponse.json({ plates, loaded: { 1: 'p1' } });
    }),
    http.delete('/api/v1/build-plates/p1', async ({ request }) => {
      await record(request);
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return calls;
}

describe('BuildPlatesCard', () => {
  it('legt eine Platte mit Temperatur, Material und Fehlern an', async () => {
    const calls = serve([]);
    const user = userEvent.setup();
    render(<BuildPlatesCard />);
    await user.click(await screen.findByRole('button', { name: 'Add plate' }));
    await user.type(screen.getByLabelText('Name'), 'Clone PEI');
    await user.type(screen.getByLabelText(/Bed temperature/), '60');
    await user.click(screen.getByRole('checkbox', { name: 'PLA' }));
    await user.click(screen.getByRole('checkbox', { name: /Plate marker not detected/ }));
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].body).toEqual({
      name: 'Clone PEI',
      base: 'Textured PEI Plate',
      bed_temp: 60,
      materials: ['PLA'],
      ignore: ['plate_marker'],
    });
  });

  it('legt die Platte ein und löscht sie erst nach Rückfrage', async () => {
    const calls = serve();
    const user = userEvent.setup();
    render(<BuildPlatesCard />);
    const row = await screen.findByTestId('plate-p1');
    expect(row).toHaveTextContent('Textured PEI Plate · 60 °C · PLA · Plate marker not detected');
    await user.click(await within(row).findByRole('checkbox', { name: 'Loaded in P2S' }));
    await waitFor(() => expect(calls[0]).toMatchObject({ method: 'PUT', body: { plate_id: 'p1' } }));
    await user.click(within(row).getByRole('button', { name: 'Delete: Clone PEI' }));
    expect(calls).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(calls[1]?.method).toBe('DELETE'));
  });
});

describe('BedTypeDropdown', () => {
  const props = { value: null, plateId: null, ownPlates: true, materials: [] };

  it('bietet eigene Platten an und meldet ihren Grundtyp', async () => {
    serve([plate], { 1: 'p1' });
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<BedTypeDropdown {...props} onChange={onChange} />);
    await user.selectOptions(screen.getByRole('combobox'), await screen.findByRole('option', { name: 'Clone PEI (loaded)' }));
    expect(onChange).toHaveBeenLastCalledWith('Textured PEI Plate', 'p1');
    await user.selectOptions(screen.getByRole('combobox'), 'Cool Plate');
    expect(onChange).toHaveBeenLastCalledWith('Cool Plate', null);
  });

  it('warnt nur bei nicht vorgesehenem Material', async () => {
    serve();
    const chosen = { ...props, value: plate.base, plateId: 'p1', onChange: vi.fn() };
    const view = render(<BedTypeDropdown {...chosen} materials={['PLA-CF', 'PLA', null]} />);
    await screen.findByRole('option', { name: 'Clone PEI' });
    expect(screen.queryByRole('alert')).toBeNull();
    view.rerender(<BedTypeDropdown {...chosen} materials={['PLA', 'PETG', 'PETG']} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Clone PEI is not meant for PETG.');
  });
});
