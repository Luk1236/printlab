import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  applyUiProfile,
  getHiddenSidebarSystemItemIds,
  getUiProfile,
  showsBusiness,
  SIDEBAR_LAYOUT_CHANGED_EVENT,
  UI_PROFILES,
} from '../../utils/sidebarLayout';

describe('sidebarLayout UI profiles', () => {
  beforeEach(() => {
    const store = new Map<string, string>();
    vi.mocked(localStorage.getItem).mockImplementation((key: string) => store.get(key) ?? null);
    vi.mocked(localStorage.setItem).mockImplementation((key: string, value: string) => {
      store.set(key, String(value));
    });
    vi.mocked(localStorage.removeItem).mockImplementation((key: string) => {
      store.delete(key);
    });
    vi.mocked(localStorage.clear).mockImplementation(() => {
      store.clear();
    });
  });

  it('defaults to hobby and applies hobby/workshop/commercial profiles with event dispatch', () => {
    localStorage.clear();
    expect(getUiProfile()).toBe('hobby');
    expect([getUiProfile(), 'workshop' as const, 'commercial' as const].map(showsBusiness)).toEqual([false, false, true]);

    const listener = vi.fn();
    window.addEventListener(SIDEBAR_LAYOUT_CHANGED_EVENT, listener);

    applyUiProfile('hobby');
    expect(getUiProfile()).toBe('hobby');
    expect(getHiddenSidebarSystemItemIds()).toEqual(UI_PROFILES.hobby.hiddenIds);

    applyUiProfile('workshop');
    expect(getUiProfile()).toBe('workshop');
    expect(getHiddenSidebarSystemItemIds()).toEqual(['finance']);

    applyUiProfile('commercial');
    expect(getUiProfile()).toBe('commercial');
    expect(getHiddenSidebarSystemItemIds()).toEqual([]);

    expect(listener).toHaveBeenCalledTimes(3);
    window.removeEventListener(SIDEBAR_LAYOUT_CHANGED_EVENT, listener);
  });
});
