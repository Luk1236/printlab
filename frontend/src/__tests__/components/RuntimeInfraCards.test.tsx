import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { RuntimeInfraCards } from '../../components/settings/RuntimeInfraCards';

vi.mock('../../api/core', () => ({
  request: vi.fn((path: string) => {
    if (path === '/system/migrations') {
      return Promise.resolve({
        current_version: '20261205_001_baseline_v2_0_70',
        applied_count: 1,
        pending_count: 0,
      });
    }
    if (path === '/slicer/workers') {
      return Promise.resolve({
        workers: [
          {
            url: 'http://192.168.1.50:3001',
            healthy: true,
            in_cooldown: false,
            consecutive_failures: 0,
            avg_latency_ms: 82.4,
            total_requests: 12,
            total_failures: 0,
          },
        ],
        count: 1,
      });
    }
    return Promise.resolve({});
  }),
}));

describe('RuntimeInfraCards', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders database migration status and distributed slicer workers', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <RuntimeInfraCards />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId('runtime-infra-cards')).toBeInTheDocument();
    });
    expect(screen.getByText('20261205_001_baseline_v2_0_70')).toBeInTheDocument();
    expect(screen.getByText('http://192.168.1.50:3001')).toBeInTheDocument();
    expect(screen.getByText(/82 ms/)).toBeInTheDocument();
  });
});
