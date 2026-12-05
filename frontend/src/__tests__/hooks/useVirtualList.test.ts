import { renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { useVirtualList } from '../../hooks/useVirtualList';

describe('useVirtualList', () => {
  it('renders full range when itemCount is below threshold or container has no layout height', () => {
    const { result } = renderHook(() =>
      useVirtualList({ itemCount: 25, itemHeight: 72, threshold: 60 }),
    );
    expect(result.current.isVirtualized).toBe(false);
    expect(result.current.startIndex).toBe(0);
    expect(result.current.endIndex).toBe(25);
    expect(result.current.paddingTop).toBe(0);
    expect(result.current.paddingBottom).toBe(0);
  });
});
