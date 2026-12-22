/**
 * KI-Slice-Berater im Slice-Dialog (Tests laufen auf Englisch, siehe setup.ts).
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { screen, within } from '@testing-library/react';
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
  model_traits: { load: 'heavy' },
  questions: [],
  answered: [],
};

const EMPTY = { model_traits: null, questions: [], answered: [] };

const LOAD_QUESTION = {
  id: 'load',
  text: 'Does the part have to carry weight or take force?',
  options: [
    { id: 'none', label: 'No' },
    { id: 'heavy', label: 'A lot, about 2 kg or more' },
  ],
};
const PLACE_QUESTION = {
  id: 'environment',
  text: 'Where will the part be used?',
  options: [{ id: 'hot', label: 'In a hot place, e.g. in a car' }],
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
      answers: {},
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
    getAdvice.mockResolvedValueOnce({ ai: 'off', traits: [], settings: [], notes: [], ...EMPTY });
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

  it('asks follow-up questions and refines the advice with each answer', async () => {
    const { user } = setup();
    getAdvice.mockResolvedValueOnce({
      ...ADVICE,
      ai: 'used',
      model_traits: { overhangs: true },
      traits: [],
      settings: [],
      notes: [],
      questions: [LOAD_QUESTION, PLACE_QUESTION],
    });
    await user.type(input(), 'spare part{Enter}');
    const group = await screen.findByRole('group', { name: LOAD_QUESTION.text });
    expect(screen.getByText(/A few questions/)).toBeInTheDocument();
    expect(screen.queryByText(/Nothing to derive/)).not.toBeInTheDocument();

    getAdvice.mockResolvedValueOnce({
      ...ADVICE,
      ai: 'reused',
      questions: [PLACE_QUESTION],
      answered: [{ id: 'load', question: LOAD_QUESTION.text, answer: 'A lot, about 2 kg or more' }],
    });
    await user.click(within(group).getByRole('button', { name: 'A lot, about 2 kg or more' }));
    expect(getAdvice).toHaveBeenLastCalledWith(
      expect.objectContaining({ purpose: 'spare part', answers: { load: 'heavy' }, model_traits: { overhangs: true } }),
    );
    expect(await screen.findByRole('checkbox', { name: /Walls: 2 → 5/ })).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: LOAD_QUESTION.text })).not.toBeInTheDocument();
    // Die erste Antwort sagt, ob das Modell mitgeholfen hat; Rückfragen ändern das nicht.
    expect(screen.getByText('Classified with help from the AI assistant')).toBeInTheDocument();

    getAdvice.mockResolvedValueOnce({ ...ADVICE, questions: [], answered: ADVICE.answered });
    await user.click(
      within(screen.getByRole('group', { name: PLACE_QUESTION.text })).getByRole('button', { name: 'Skip' }),
    );
    expect(getAdvice).toHaveBeenLastCalledWith(
      expect.objectContaining({ answers: { load: 'heavy', environment: 'skip' } }),
    );
  });

  it('takes an answer back and asks again', async () => {
    const { user } = setup();
    getAdvice.mockResolvedValueOnce({
      ...ADVICE,
      answered: [{ id: 'load', question: LOAD_QUESTION.text, answer: 'No' }],
    });
    await user.type(input(), 'spare part{Enter}');
    await user.click(await screen.findByRole('button', { name: /Take back answer: .*No/ }));
    expect(getAdvice).toHaveBeenLastCalledWith(expect.objectContaining({ answers: {} }));
  });

  it('starts over with a new description', async () => {
    const { user } = setup();
    getAdvice.mockResolvedValueOnce({ ...ADVICE, questions: [LOAD_QUESTION] });
    await user.type(input(), 'spare part{Enter}');
    await user.click(await screen.findByRole('button', { name: 'No' }));
    await user.clear(input());
    await user.type(input(), 'vase{Enter}');
    const last = getAdvice.mock.calls.at(-1)?.[0];
    expect(last).toMatchObject({ purpose: 'vase', answers: {} });
    expect(last).not.toHaveProperty('model_traits');
  });

  it('is locked while the file settings drive the slice', () => {
    setup({ disabled: true });
    expect(input()).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Suggest' })).toBeDisabled();
  });
});
