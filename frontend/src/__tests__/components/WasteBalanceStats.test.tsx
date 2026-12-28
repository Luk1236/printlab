import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { WasteBalanceStats } from '../../components/WasteBalanceStats';
import { api } from '../../api/client';

vi.mock('../../api/client', () => ({ api: { getWasteBalance: vi.fn() } }));

const balance = {
  total_grams: 1250,
  total_cost: 31.25,
  share_percent: 12.5,
  prints: 1,
  measuring: false,
  months: [{ month: '2026-12', grams: 1250, cost: 31.25, prints: 1 }],
  top: [
    {
      archive_id: 1,
      name: 'Vase',
      date: '2026-12-03T00:00:00Z',
      changes: 40,
      grams: 1250,
      cost: 31.25,
      share_percent: 12.5,
      order_saving_grams: 0,
      worst_change: '#000000>#FFFFFF',
      worst_change_grams: 9.4,
    },
  ],
};

function renderWidget() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <WasteBalanceStats currency="€" dateFrom="2026-12-01" dateTo="2026-12-31" />
    </QueryClientProvider>
  );
}

describe('WasteBalanceStats', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getWasteBalance).mockResolvedValue(balance);
  });

  it('shows the total, its cost and the print behind it', async () => {
    renderWidget();
    expect(await screen.findByText('1.25 kg')).toBeInTheDocument();
    expect(screen.getAllByText('€ 31.25')).toHaveLength(2);
    expect(screen.getByText('Vase')).toBeInTheDocument();
    expect(screen.getByTitle('#000000')).toBeInTheDocument();
    expect(api.getWasteBalance).toHaveBeenCalledWith({ dateFrom: '2026-12-01', dateTo: '2026-12-31', createdById: undefined });
  });

  it('only suggests another colour order when it would save something', async () => {
    renderWidget();
    await screen.findByText('Vase');
    expect(screen.queryByText(/better colour order/)).not.toBeInTheDocument();
  });

  it('names the saving of a better colour order', async () => {
    vi.mocked(api.getWasteBalance).mockResolvedValue({ ...balance, top: [{ ...balance.top[0], order_saving_grams: 12 }] });
    renderWidget();
    expect(await screen.findByText(/better colour order.*12 g/)).toBeInTheDocument();
  });

  it('says that older prints are still being measured instead of "none"', async () => {
    vi.mocked(api.getWasteBalance).mockResolvedValue({ ...balance, prints: 0, months: [], top: [], measuring: true });
    renderWidget();
    expect(await screen.findByText(/still being measured/)).toBeInTheDocument();
    expect(screen.queryByText(/No multi-colour print/)).not.toBeInTheDocument();
  });
});
