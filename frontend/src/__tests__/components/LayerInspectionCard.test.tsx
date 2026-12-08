/**
 * Normalprofil in der Karte der KI-Schichtanalyse (Tests laufen auf Englisch, siehe setup.ts).
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { screen, waitFor, fireEvent } from '@testing-library/react';
import { render } from '../utils';
import { LayerInspectionCard } from '../../components/LayerInspectionCard';
import { api } from '../../api/client';
import type { LayerInspectionHistoryItem, LayerInspectionStatus } from '../../api/client';

vi.mock('../../api/client', () => ({
  api: {
    getPrinters: vi.fn().mockResolvedValue([{ id: 1, name: 'lukas' }]),
    getSettings: vi.fn().mockResolvedValue({}),
    updateSettings: vi.fn().mockResolvedValue({}),
    getLayerInspection: vi.fn(),
    updateLayerInspection: vi.fn(),
    resetLayerInspection: vi.fn(),
    testLayerInspection: vi.fn(),
    markLayerInspectionFalsePositive: vi.fn(),
    resetLayerInspectionProfile: vi.fn(),
  },
}));

function entry(overrides: Partial<LayerInspectionHistoryItem>): LayerInspectionHistoryItem {
  return {
    id: 'abc123',
    timestamp: '2026-12-08T19:14:48Z',
    layer_num: 18,
    chaos_score: 0.92,
    orientation_entropy: 0.99,
    edge_density: 0.043,
    is_failure: true,
    consecutive_count: 2,
    action_taken: 'paused',
    saved_filename: null,
    progress: 30,
    profile_limit: 0.7,
    false_positive: false,
    ...overrides,
  };
}

function status(profile: Partial<LayerInspectionStatus['profile']>, history: LayerInspectionHistoryItem[] = []): LayerInspectionStatus {
  return {
    printer_id: 1,
    config: {
      enabled: true,
      layer_interval: 2,
      sensitivity_threshold: 0.65,
      consecutive_alerts: 2,
      auto_pause: true,
      save_debug_snapshots: true,
      min_layer: 3,
    },
    consecutive_alerts: 0,
    last_layer: 18,
    history,
    profile: { samples: 0, prints: 0, learning: true, pending: 0, saturated: false, ...profile },
  };
}

describe('LayerInspectionCard Normalprofil', () => {
  beforeEach(() => {
    vi.mocked(api.getLayerInspection).mockReset();
    vi.mocked(api.markLayerInspectionFalsePositive).mockReset();
    vi.mocked(api.markLayerInspectionFalsePositive).mockResolvedValue({
      status: 'ok',
      profile: { samples: 1, prints: 0, learning: true, pending: 0, saturated: false },
    });
  });

  it('zeigt die Lernphase', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(status({ prints: 1, samples: 12 }));
    render(<LayerInspectionCard canControl printerId={1} />);
    expect(await screen.findByText(/Learning phase \(1 of 2 prints\)/)).toBeInTheDocument();
  });

  it('zeigt ein aktives Profil', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(status({ learning: false, prints: 3, samples: 132 }));
    render(<LayerInspectionCard canControl printerId={1} />);
    expect(await screen.findByText(/132 values from 3 prints/)).toBeInTheDocument();
    expect(screen.getByText('active')).toBeInTheDocument();
  });

  it('warnt, wenn das Profil keine Erkennung mehr zulässt', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(
      status({ learning: false, saturated: true, prints: 2, samples: 40 }),
    );
    render(<LayerInspectionCard canControl printerId={1} />);
    expect(await screen.findByText(/no longer detects anything/)).toBeInTheDocument();
    expect(screen.queryByText('active')).not.toBeInTheDocument();
  });

  it('meldet einen Fehlalarm an die API', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(status({}, [entry({})]));
    render(<LayerInspectionCard canControl printerId={1} />);
    fireEvent.click(await screen.findByRole('button', { name: 'False alarm' }));
    await waitFor(() => expect(api.markLayerInspectionFalsePositive).toHaveBeenCalledWith(1, 'abc123'));
  });

  it('zeigt markierte Einträge als normal', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(status({}, [entry({ false_positive: true })]));
    render(<LayerInspectionCard canControl printerId={1} />);
    expect(await screen.findByText('marked as normal')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'False alarm' })).not.toBeInTheDocument();
  });

  it('kein Fehlalarm-Button bei unauffälligen Prüfungen', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(
      status({}, [entry({ action_taken: 'ok', is_failure: false })]),
    );
    render(<LayerInspectionCard canControl printerId={1} />);
    await screen.findByText('#18');
    expect(screen.queryByRole('button', { name: 'False alarm' })).not.toBeInTheDocument();
  });

  it('kein Fehlalarm-Button ohne Steuerrecht', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(status({}, [entry({})]));
    render(<LayerInspectionCard canControl={false} printerId={1} />);
    await screen.findByText('#18');
    expect(screen.queryByRole('button', { name: 'False alarm' })).not.toBeInTheDocument();
  });

  it('zeigt die Lernphase-Aktion übersetzt', async () => {
    vi.mocked(api.getLayerInspection).mockResolvedValue(status({}, [entry({ action_taken: 'learning' })]));
    render(<LayerInspectionCard canControl printerId={1} />);
    await screen.findByText('#18');
    expect(screen.getAllByText('Learning').length).toBeGreaterThan(0);
  });
});
