import { describe, it, expect, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { render } from '../utils';
import { DispatchOrderCard } from '../../components/settings/DispatchOrderCard';

describe('DispatchOrderCard (#2915)', () => {
  it('ohne Einstellung steht die Auswahl auf den wenigsten Druckstunden', () => {
    render(<DispatchOrderCard value={undefined} onChange={() => {}} />);

    expect((screen.getByLabelText(/pick the printer/i) as HTMLSelectElement).value).toBe('fewest_hours');
  });

  it('bietet alle vier Reihenfolgen an und meldet die gewählte', async () => {
    const onChange = vi.fn();
    render(<DispatchOrderCard value="fewest_hours" onChange={onChange} />);
    const select = screen.getByLabelText(/pick the printer/i) as HTMLSelectElement;

    expect([...select.options].map((o) => o.value)).toEqual([
      'fewest_hours',
      'most_hours',
      'least_recently_used',
      'priority',
    ]);
    await userEvent.selectOptions(select, 'priority');
    expect(onChange).toHaveBeenCalledWith('priority');
  });
});
