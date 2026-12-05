import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { setGlobalExperienceMode, useExperienceMode } from '../../hooks/useExperienceMode';

describe('useExperienceMode', () => {
  const store = new Map<string, string>();

  beforeEach(() => {
    store.clear();
    vi.spyOn(window.localStorage, 'getItem').mockImplementation((k: string) => store.get(k) ?? null);
    vi.spyOn(window.localStorage, 'setItem').mockImplementation((k: string, v: string) => {
      store.set(k, v);
    });
    vi.spyOn(window.localStorage, 'removeItem').mockImplementation((k: string) => {
      store.delete(k);
    });
  });

  it('defaults to standard and persists updates via localStorage + custom event', () => {
    const { result } = renderHook(() => useExperienceMode());
    expect(result.current[0]).toBe('standard');

    act(() => {
      result.current[1]('simple');
    });
    expect(result.current[0]).toBe('simple');
    expect(store.get('printlab-experience-mode')).toBe('simple');

    act(() => {
      setGlobalExperienceMode('expert');
    });
    expect(result.current[0]).toBe('expert');
    expect(store.get('printlab-experience-mode')).toBe('expert');
  });
});
