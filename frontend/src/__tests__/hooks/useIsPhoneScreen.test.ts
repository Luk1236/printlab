import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PHONE_QUERY, useIsPhoneScreen } from '../../hooks/useIsPhoneScreen';
import { buildCardScaleStyle } from '../../pages/printerCardHelpers';

const size = (cardSize: number, isPhone?: boolean) =>
  (buildCardScaleStyle(cardSize, isPhone) as Record<string, string>)['--pc-t10'];

describe('phone sizes', () => {
  afterEach(() => vi.restoreAllMocks());

  it('uses the same query as the phone block in index.css', () => {
    const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf-8');
    expect(css).toContain(`@media ${PHONE_QUERY} {`);
  });

  it('follows the screen when the phone is turned', () => {
    let listener: ((event: MediaQueryListEvent) => void) | undefined;
    vi.spyOn(window, 'matchMedia').mockImplementation(
      () =>
        ({
          matches: true,
          addEventListener: (_: string, fn: (event: MediaQueryListEvent) => void) => {
            listener = fn;
          },
          removeEventListener: () => {},
        }) as unknown as MediaQueryList,
    );
    const { result } = renderHook(() => useIsPhoneScreen());
    expect(result.current).toBe(true);
    act(() => listener?.({ matches: false } as MediaQueryListEvent));
    expect(result.current).toBe(false);
  });

  it('enlarges the small print of the card on a phone and never shrinks a larger card', () => {
    expect(size(2)).toBe('10px');
    expect(size(2, true)).toBe('12px');
    expect(size(4, true)).toBe('14px');
  });
});
