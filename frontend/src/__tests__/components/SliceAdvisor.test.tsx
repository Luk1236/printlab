/**
 * KI-Slice-Berater im Slice-Dialog (Tests laufen auf Englisch, siehe setup.ts).
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { render } from '../utils';
import { SliceAdvisor } from '../../components/slicer/SliceAdvisor';
import { api } from '../../api/client';
import type { SliceAdvice } from '../../api/forkApi';

vi.mock('../../api/client', () => ({
  api: {
    getSettings: vi.fn().mockResolvedValue({}),
    updateSettings: vi.fn().mockResolvedValue({}),
    getSliceAdvice: vi.fn(),
  },
}));

const getAdvice = vi.mocked(api.getSliceAdvice);

const ADVICE: SliceAdvice = {
  ai: 'used',
  traits: [{ code: 'load_heavy', label: 'carries heavy load' }],
  settings: [
    { key: 'wall_loops', label: 'Walls', current: '2', value: '5', serialized: '5', reason: 'Walls carry the load.' },
    { key: 'enable_support', label: 'Supports', current: '0', value: true, serialized: '1', reason: 'Overhangs sag.' },
  ],
  notes: [{ level: 'warning', code: 'load_creep', text: 'PLA slowly deforms under constant load.' }],
};

function setup(props: Partial<Parameters<typeof SliceAdvisor>[0]> = {}) {
  const onApply = vi.fn();
  render(
    <SliceAdvisor
      current={{ wall_loops: '2', outer_wall_speed: ['200'] }}
      material="PLA"
      nozzle={0.4}
      onApply={onApply}
      {...props}
    />,
  );
  return { onApply, user: userEvent.setup() };
}

const input = () => screen.getByRole('textbox', { name: 'What does the part need to do?' });

describe('SliceAdvisor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getAdvice.mockResolvedValue(ADVICE);
  });

  it('sends the description with only the values the advisor reads', async () => {
    const { user } = setup();
    await user.type(input(), '  carries 5 kg  ');
    await user.click(screen.getByRole('button', { name: 'Suggest' }));
    await screen.findByText('carries heavy load');
    expect(getAdvice).toHaveBeenCalledWith({
      purpose: 'carries 5 kg',
      current: { wall_loops: '2' },
      material: 'PLA',
      nozzle: 0.4,
      lang: 'en',
    });
  });

  it('changes nothing until the ticked suggestions are applied', async () => {
    const { user, onApply } = setup();
    await user.type(input(), 'carries 5 kg{Enter}');
    expect(await screen.findByText('PLA slowly deforms under constant load.')).toBeInTheDocument();
    expect(onApply).not.toHaveBeenCalled();

    await user.click(screen.getByRole('checkbox', { name: /Supports/ }));
    await user.click(screen.getByRole('button', { name: 'Apply 1' }));
    expect(onApply).toHaveBeenCalledWith([ADVICE.settings[0]]);
    expect(screen.getByRole('status')).toHaveTextContent('1 applied');
  });

  it('shows switches as on and off instead of 1 and 0', async () => {
    const { user } = setup();
    await user.type(input(), 'overhangs{Enter}');
    expect(await screen.findByRole('checkbox', { name: /Supports: off → on/ })).toBeChecked();
  });

  it('says when nothing was understood and when the preset already fits', async () => {
    const { user } = setup();
    getAdvice.mockResolvedValueOnce({ ai: 'off', traits: [], settings: [], notes: [] });
    await user.type(input(), 'spare part{Enter}');
    expect(await screen.findByText(/Nothing to derive/)).toBeInTheDocument();
    expect(screen.getByText(/AI assistant is turned off/)).toBeInTheDocument();

    getAdvice.mockResolvedValueOnce({ ...ADVICE, settings: [], notes: [] });
    await user.click(screen.getByRole('button', { name: 'Suggest' }));
    expect(await screen.findByText(/already fits/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Apply/ })).not.toBeInTheDocument();
  });

  it('shows a failed request and stays usable', async () => {
    const { user } = setup();
    getAdvice.mockRejectedValueOnce(new Error('Server down'));
    await user.type(input(), 'strong{Enter}');
    expect(await screen.findByRole('alert')).toHaveTextContent('Server down');
    expect(screen.getByRole('button', { name: 'Suggest' })).toBeEnabled();
  });

  it('is locked while the file settings drive the slice', () => {
    setup({ disabled: true });
    expect(input()).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Suggest' })).toBeDisabled();
  });
});
