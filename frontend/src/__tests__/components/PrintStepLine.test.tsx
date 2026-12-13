/** The step line on the printer card and the history behind it. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { render } from '../utils';
import { api, type PrinterStatus } from '../../api/client';
import { PrintStepLine } from '../../components/PrintStepLine';

const now = () => Date.now() / 1000;
const status = (fields: Partial<PrinterStatus>) => ({ connected: true, state: 'RUNNING', ...fields }) as PrinterStatus;
const line = (fields: Partial<PrinterStatus>) =>
  render(<PrintStepLine printerId={3} printerName="P2S" status={status(fields)} />);

describe('PrintStepLine', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows the step and how long it has been running', () => {
    line({ step: '1', step_since: now() - 185 });
    expect(screen.getByRole('button')).toHaveTextContent('Auto bed leveling3m');
    expect(screen.getByRole('button')).toHaveAttribute('title', 'Auto bed leveling – Show the steps of this print');
  });

  it('points out a step that takes unusually long', () => {
    line({ step: '1', step_since: now() - 3600 });
    expect(screen.getByRole('button')).toHaveAttribute('title', expect.stringContaining('longer than usual'));
  });

  it('shows no duration while printing', () => {
    line({ step: '0', step_since: now() - 3600 });
    expect(screen.getByRole('button')).toHaveTextContent(/^Printing$/);
  });

  it('opens the history with totals for repeated steps', async () => {
    vi.spyOn(api, 'getPrintSteps').mockResolvedValue({
      name: 'Vase',
      started_at: now() - 600,
      ended_at: null,
      current: { step: '0', started_at: now() - 60 },
      steps: [
        { step: '2', started_at: now() - 600, seconds: 120 },
        { step: '4', started_at: now() - 300, seconds: 40 },
      ],
      totals: [
        { step: '2', count: 1, seconds: 120 },
        { step: '4', count: 5, seconds: 200 },
      ],
    });
    const user = userEvent.setup();
    line({ step: '0' });
    await user.click(screen.getByRole('button'));
    const dialog = await screen.findByRole('dialog', { name: 'Steps: P2S' });
    expect(await within(dialog).findByText('Vase')).toBeInTheDocument();
    expect(within(dialog).getAllByText('Heatbed preheating')).toHaveLength(2);
    expect(within(dialog).getByText('40s')).toBeInTheDocument();
    expect(within(dialog).getByText('5×')).toBeInTheDocument();
  });
});
