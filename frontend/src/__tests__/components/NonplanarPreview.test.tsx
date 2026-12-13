/**
 * Schrägen-Vorschau im Slice-Dialog (Tests laufen auf Englisch, siehe setup.ts). Die 3D-Ansicht braucht WebGL
 * und ist hier ersetzt; geprüft wird, was der Benutzer liest.
 */

import { describe, it, expect, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { render } from '../utils';
import { NonplanarPreview } from '../../components/slicer/NonplanarPreview';

vi.mock('../../components/slicer/NonplanarScene', () => ({
  default: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));

const HEAD = { heightMm: 4.2, radiusMm: 72 };
/** Ein Rechteck 20 x 20 mm, das um `height` ansteigt. */
const ramp = (height: number) =>
  new Float32Array([0, 0, 0, 20, 0, height, 20, 20, height, 0, 0, 0, 20, 20, height, 0, 20, 0]);

function setup(load: () => Promise<{ positions: Float32Array; head: typeof HEAD }>, browserEngine = false) {
  render(<NonplanarPreview load={load} layerHeight={0.2} browserEngine={browserEngine} />);
  return userEvent.setup();
}

describe('NonplanarPreview', () => {
  it('loads nothing before the click, then shows areas, step width and the assumptions', async () => {
    const load = vi.fn().mockResolvedValue({ positions: ramp(2), head: HEAD });
    const user = setup(load);
    expect(load).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Show' }));
    expect(await screen.findByRole('img', { name: 'Model with coloured sloped surfaces' })).toBeInTheDocument();
    expect(screen.getByText('4.0 cm² with steps, reachable for the nozzle')).toBeInTheDocument();
    expect(screen.getByText('Widest step: 2.0 mm at 0.20 mm layer height')).toBeInTheDocument();
    expect(screen.getByText(/4\.2 mm nozzle height and 72 mm print head radius/)).toBeInTheDocument();
    expect(screen.getByText(/can smooth steps within a layer/)).toBeInTheDocument();
  });

  it('says that the browser slicer ignores the smoothing setting', async () => {
    const user = setup(() => Promise.resolve({ positions: ramp(2), head: HEAD }), true);
    await user.click(screen.getByRole('button', { name: 'Show' }));
    expect(await screen.findByText(/browser slicer ignores the setting/)).toBeInTheDocument();
  });

  it('shows no 3D view for a model without slopes', async () => {
    const user = setup(() => Promise.resolve({ positions: ramp(0), head: HEAD }));
    await user.click(screen.getByRole('button', { name: 'Show' }));
    expect(await screen.findByText(/no shallow slopes/)).toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });

  it('explains a model it cannot read', async () => {
    const user = setup(() => Promise.reject(new Error('unsupported format')));
    await user.click(screen.getByRole('button', { name: 'Show' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The model cannot be evaluated: unsupported format');
  });
});
