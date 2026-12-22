import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { server } from '../mocks/server';
import { render } from '../utils';
import { ModelMakerPage } from '../../pages/ModelMakerPage';

vi.mock('../../components/ModelViewer', () => ({
  ModelViewer: ({ url }: { url: string }) => <div data-testid="viewer">{url}</div>,
}));
vi.mock('../../components/SliceModal', () => ({
  SliceModal: ({ source }: { source: { id: number } }) => <div data-testid="slice-modal">{source.id}</div>,
}));

const generators = {
  bolt: [
    { key: 'size', type: 'choice', default: 'M8', options: ['M3', 'M8'] },
    { key: 'length', type: 'number', default: 30, min: 5, max: 120, step: 1 },
  ],
  box: [{ key: 'lid', type: 'bool', default: true }],
};
let builds: Record<string, unknown>[];
let plans: Record<string, unknown>[];
let saves: unknown[];
let ai: boolean;

beforeEach(() => {
  builds = [];
  plans = [];
  saves = [];
  ai = true;
  server.use(
    http.get('/api/v1/model-maker/generators', () => HttpResponse.json({ generators, ai, ai_model: 'lfm3' })),
    http.post('/api/v1/model-maker/build', async ({ request }) => {
      const body = (await request.json()) as { params?: { length?: number } };
      builds.push(body);
      if (body.params?.length === 999) {
        const detail = { code: 'model_maker_range', message: 'x', detail: 'length: 5 – 120' };
        return HttpResponse.json({ detail }, { status: 422 });
      }
      return HttpResponse.json({ id: `b${builds.length}`, size: [15, 14, 35.3], volume_cm3: 1.9, pieces: 1, triangles: 9 });
    }),
    http.post('/api/v1/model-maker/plan', async ({ request }) => {
      plans.push((await request.json()) as Record<string, unknown>);
      return HttpResponse.json({ source: 'ai', partial: false, name: 'Halter', parts: [{ op: 'add', shape: 'sphere', d: 5 }] });
    }),
    http.post('/api/v1/model-maker/build/:id/save', async ({ params, request }) => {
      saves.push([params.id, await request.json()]);
      return HttpResponse.json({ id: 77, filename: 'x.stl' });
    }),
  );
});

describe('ModelMakerPage', () => {
  it('builds the template, saves it under a speaking name and opens the slicer', async () => {
    const user = userEvent.setup();
    render(<ModelMakerPage />);
    await waitFor(() => expect(screen.getByTestId('viewer')).toHaveTextContent('/api/v1/model-maker/build/b1'));
    const button = screen.getByRole('button', { name: 'Save and slice' });
    await waitFor(() => expect(button).toBeEnabled());
    await user.click(button);
    expect(await screen.findByTestId('slice-modal')).toHaveTextContent('77');
    expect(saves).toEqual([['b1', { name: 'Bolt M8 30 mm' }]]);
    // Dasselbe Modell nicht ein zweites Mal ablegen.
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('names the field when a value is out of range and does not offer saving', async () => {
    const user = userEvent.setup();
    render(<ModelMakerPage />);
    const length = await screen.findByLabelText('Length (mm)');
    await user.clear(length);
    await user.type(length, '999');
    expect(await screen.findByRole('alert')).toHaveTextContent('Please check this value: Length: 5 – 120');
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('designs from a description and sends the current part along for changes', async () => {
    const user = userEvent.setup();
    render(<ModelMakerPage />);
    await user.type(await screen.findByLabelText('What do you need?'), 'Handyhalter');
    await user.click(screen.getByRole('button', { name: 'Create' }));
    const change = await screen.findByLabelText('What should change?');
    expect(screen.getByText(/Designed by AI/)).toBeInTheDocument();
    await waitFor(() => expect(builds.at(-1)).toEqual({ parts: [{ op: 'add', shape: 'sphere', d: 5 }] }));
    await user.type(change, '10 mm breiter');
    await user.click(screen.getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(plans).toHaveLength(2));
    expect(plans[1]).toMatchObject({ text: '10 mm breiter', previous: { name: 'Halter' } });
  });

  it('says that free descriptions need the assistant', async () => {
    ai = false;
    render(<ModelMakerPage />);
    expect(await screen.findByText(/need the AI assistant turned on/)).toBeInTheDocument();
  });
});
