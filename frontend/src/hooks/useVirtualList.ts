import { useCallback, useEffect, useRef, useState } from 'react';

export interface UseVirtualListOptions {
  itemCount: number;
  itemHeight: number;
  overscan?: number;
  threshold?: number;
}

export interface UseVirtualListResult {
  containerRef: React.RefObject<HTMLDivElement | null>;
  startIndex: number;
  endIndex: number;
  paddingTop: number;
  paddingBottom: number;
  isVirtualized: boolean;
}

/**
 * Schlanker Zero-Dependency-Virtual-List-Hook fuer grosse Tabellen/Listen.
 * Aktiviert Windowing automatisch oberhalb von ``threshold`` Eintraegen, sobald
 * der Scroll-Container eine echte Hoehe > 0 besitzt (damit Tests ohne Layout alle
 * Zeilen deterministisch rendern).
 */
export function useVirtualList({
  itemCount,
  itemHeight,
  overscan = 8,
  threshold = 60,
}: UseVirtualListOptions): UseVirtualListResult {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportHeight, setViewportHeight] = useState(0);

  const measure = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    setScrollTop(el.scrollTop);
    setViewportHeight(el.clientHeight);
  }, []);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    measure();

    const onScroll = () => setScrollTop(el.scrollTop);
    el.addEventListener('scroll', onScroll, { passive: true });

    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(measure);
      ro.observe(el);
    }
    return () => {
      el.removeEventListener('scroll', onScroll);
      ro?.disconnect();
    };
  }, [measure, itemCount]);

  const shouldVirtualize = itemCount > threshold && viewportHeight > 0 && itemHeight > 0;
  if (!shouldVirtualize) {
    return {
      containerRef,
      startIndex: 0,
      endIndex: itemCount,
      paddingTop: 0,
      paddingBottom: 0,
      isVirtualized: false,
    };
  }

  const startIndex = Math.max(0, Math.floor(scrollTop / itemHeight) - overscan);
  const visibleCount = Math.ceil(viewportHeight / itemHeight);
  const endIndex = Math.min(itemCount, startIndex + visibleCount + overscan * 2);
  const paddingTop = startIndex * itemHeight;
  const paddingBottom = Math.max(0, (itemCount - endIndex) * itemHeight);

  return {
    containerRef,
    startIndex,
    endIndex,
    paddingTop,
    paddingBottom,
    isVirtualized: true,
  };
}
