import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { server } from '../mocks/server';
import { render } from '../utils';
import { RemainderModal } from '../../components/RemainderModal';
import { hasRemainder } from '../../api/printRemainder';

vi.mock('../../components/ModelViewer', () => ({ ModelViewer: ({ url }: { url: string }) => <div data-testid="viewer">{url}</div> }));
vi.mock('../../components/SliceModal', () => ({
  SliceModal: ({ source }: { source: { id: number; filename: string } }) => <div data-testid="slice">{`${source.id} ${source.filename}`}</div>,
}));

const INFO = { last_layer: 325, total_layers: 500, height: 64.8, total_height: 100, source: 'Turm.stl' };
const model = (id: string) => ({ id, size: [50, 20, 35.2], volume_cm3: 18, pieces: 1, triangles: 12 });
const BUILT = { model: model('rest'), template: null, pins: 0, matches: true, source: 'Turm.stl' };

function serve(info: object, built: object = BUILT) {
  const builds: unknown[] = [];
  const saved: string[] = [];
  server.use(
    http.get('*/api/v1/archives/7/remainder', () => HttpResponse.json(info)),
    http.post('*/api/v1/archives/7/remainder', async ({ request }) => {
      builds.push(await request.json());
      return HttpResponse.json(built);
    }),
    http.post('*/api/v1/model-maker/build/:id/save', async ({ request, params }) => {
      const { name } = (await request.json()) as { name: string };
      saved.push(`${params.id}: ${name}`);
      return HttpResponse.json({ id: 90 + saved.length, filename: `${name}.stl` });
    }),
  );
  return { builds, saved };
}

describe('RemainderModal', () => {
  const onClose = vi.fn();
  beforeEach(() => onClose.mockReset());
  const open = () => render(<RemainderModal archiveId={7} name="Turm" onClose={onClose} />);

  it('suggests the printed height and slices the saved rest', async () => {
    const { builds, saved } = serve(INFO);
    open();
    expect(await screen.findByTestId('remainder-stopped')).toHaveTextContent('Stopped in layer 325 of 500');
    expect(await screen.findByTestId('viewer')).toHaveTextContent('/model-maker/build/rest');
    expect(builds).toEqual([{ height: 64.8, pins: false }]);
    await userEvent.click(screen.getByRole('button', { name: /slice/i }));
    expect(await screen.findByTestId('slice')).toHaveTextContent('91 Turm rest from 64.8 mm.stl');
    expect(saved).toEqual(['rest: Turm rest from 64.8 mm']);
  });

  it('uses the measured height with a decimal comma', async () => {
    const { builds } = serve({ ...INFO, last_layer: null, height: null });
    open();
    const input = await screen.findByLabelText('Height of the printed part (mm)');
    expect(screen.getByTestId('remainder-stopped')).toHaveTextContent('does not know the last layer');
    expect(screen.getByRole('button', { name: /slice/i })).toBeDisabled();
    await userEvent.type(input, '41,5');
    await waitFor(() => expect(builds).toContainEqual({ height: 41.5, pins: false }));
  });

  it('saves the drilling template too', async () => {
    const { builds, saved } = serve(INFO, { ...BUILT, template: model('schablone'), pins: 2 });
    open();
    await userEvent.click(await screen.findByRole('checkbox', { name: /alignment pins/ }));
    await waitFor(() => expect(builds).toContainEqual({ height: 64.8, pins: true }));
    const save = screen.getByRole('button', { name: 'Save' });
    await waitFor(() => expect(save).toBeEnabled());
    await userEvent.click(save);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(saved).toEqual(['rest: Turm rest from 64.8 mm', 'schablone: Turm rest from 64.8 mm drilling template']);
  });

  it('warns when the model does not match the print', async () => {
    serve(INFO, { ...BUILT, matches: false });
    open();
    expect(await screen.findByText(/does not match the print/)).toBeInTheDocument();
  });

  it('asks for the original when none was found', async () => {
    const { builds } = serve({ ...INFO, source: null });
    open();
    expect(await screen.findByText(/original model was not found/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /slice/i })).toBeDisabled();
    server.use(http.post('*/api/v1/library/files', () => HttpResponse.json({ id: 33, filename: 'Mein.stl' })));
    await userEvent.upload(screen.getByLabelText(/different original/), new File(['x'], 'Mein.stl'));
    await waitFor(() => expect(builds).toContainEqual({ height: 64.8, pins: false, source_file_id: 33 }));
  });

  it('is offered only for unfinished prints', () => {
    expect(['failed', 'aborted', 'cancelled', 'stopped'].every(hasRemainder)).toBe(true);
    expect(['completed', 'printing', 'archived'].some(hasRemainder)).toBe(false);
  });
});
