import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { render } from '../utils';
import QueueTimelineGantt from '../../components/QueueTimelineGantt';
import { api } from '../../api/client';

const iso = (h: number) => new Date(Date.now() + h * 3_600_000).toISOString();
const base = {
  duration_minutes: 60, stopped_reason: null, item_id: null, archive_id: null, library_file_id: null,
  has_thumbnail: false, filament_type: null, filament_grams: null, progress: null, private: false,
};
const response = {
  now: iso(0), window_start: iso(-48), window_end: iso(12),
  printers: [{
    printer_id: 1, name: 'Werkstatt', location: 'Keller', queue_depth: 2, blockers: ['Filament fehlt'],
    unplanned: [{ label: 'Handstart', item_id: 9, reason: 'manual', private: false }],
    bars: [
      { ...base, kind: 'done', label: 'Halter', start: iso(-6), end: iso(-4), archive_id: 5, filament_type: 'PETG', filament_grams: 42 },
      { ...base, kind: 'active', label: 'Gehäuse', start: iso(-2), end: iso(3), item_id: 7, progress: 40 },
      { ...base, kind: 'queued', label: '', start: iso(3), end: iso(6), private: true },
    ],
  }],
};

describe('QueueTimelineGantt', () => {
  beforeEach(() => {
    const store = new Map<string, string>();
    vi.mocked(localStorage.getItem).mockImplementation((key) => store.get(key) ?? null);
    vi.mocked(localStorage.setItem).mockImplementation((key, value) => void store.set(key, value));
    vi.spyOn(api, 'getQueueTimeline').mockResolvedValue(response as never);
  });

  it('zeigt Namen in den Balken, Hinweise und übersetzte Texte', async () => {
    render(<QueueTimelineGantt timeFormat="24h" />);
    expect(await screen.findByRole('button', { name: /^Halter, Done/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Gehäuse, Running/ })).toHaveTextContent('40 %');
    expect(screen.getByRole('button', { name: /^Occupied, Planned/ })).toBeInTheDocument();
    expect(screen.getByText('Filament fehlt')).toBeInTheDocument();
    expect(screen.getByText('Handstart')).toBeInTheDocument();
    expect(screen.getByTestId('timeline-now')).toBeInTheDocument();
    // fehlende Übersetzungen erschienen als roher Schlüssel
    expect(screen.getByTestId('queue-timeline').textContent).not.toContain('queueTimeline');
  });

  it('öffnet Einzelheiten mit Verweis ins Archiv', async () => {
    render(<QueueTimelineGantt />);
    fireEvent.click(await screen.findByRole('button', { name: /^Halter, Done/ }));
    const detail = screen.getByTestId('timeline-detail');
    expect(detail).toHaveTextContent('PETG · 42 g');
    expect(within(detail).getByRole('link')).toHaveAttribute('href', '/archives?highlight=5');
  });

  it('blättert zurück, lädt dabei mehr Verlauf und springt wieder zu jetzt', async () => {
    render(<QueueTimelineGantt />);
    await screen.findByRole('button', { name: /^Halter, Done/ });
    const back = screen.getByRole('button', { name: 'Earlier' });
    for (let i = 0; i < 5; i += 1) fireEvent.click(back);
    expect(screen.queryByTestId('timeline-now')).toBeNull();
    await waitFor(() => expect(api.getQueueTimeline).toHaveBeenCalledWith(168));
    fireEvent.click(screen.getByRole('button', { name: 'Now' }));
    expect(screen.getByTestId('timeline-now')).toBeInTheDocument();
  });

  it('merkt sich Zeitraum und Listenansicht', async () => {
    const first = render(<QueueTimelineGantt />);
    fireEvent.click(await screen.findByRole('button', { name: /^7 / }));
    fireEvent.click(screen.getByRole('button', { name: 'Show as list' }));
    first.unmount();
    render(<QueueTimelineGantt />);
    expect(await screen.findByRole('table')).toHaveTextContent('Gehäuse');
    expect(screen.getByRole('button', { name: /^7 / })).toHaveAttribute('aria-pressed', 'true');
  });
});
