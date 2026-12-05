import { useCallback, useEffect, useState } from 'react';

export type ExperienceMode = 'simple' | 'standard' | 'expert';

const STORAGE_KEY = 'printlab-experience-mode';
const EVENT_NAME = 'printlab-experience-mode-change';

const VALID_MODES: readonly ExperienceMode[] = ['simple', 'standard', 'expert'];

export function readExperienceMode(): ExperienceMode {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw && (VALID_MODES as readonly string[]).includes(raw)) {
      return raw as ExperienceMode;
    }
  } catch {
    // localStorage unavailable in sandboxed/private contexts
  }
  return 'standard';
}

export function setGlobalExperienceMode(mode: ExperienceMode): void {
  try {
    localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // ignore storage quota errors
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent<ExperienceMode>(EVENT_NAME, { detail: mode }));
  }
}

/**
 * UI-Komplexitaetsmodus (`simple` | `standard` | `expert`):
 * Reduziert auf Wunsch erweiterte Konfigurations-Tabs, ohne Deep-Links zu blockieren.
 */
export function useExperienceMode(): [ExperienceMode, (next: ExperienceMode) => void] {
  const [mode, setMode] = useState<ExperienceMode>(() => readExperienceMode());

  useEffect(() => {
    const onCustom = (event: Event) => {
      const detail = (event as CustomEvent<ExperienceMode>).detail;
      if (detail && (VALID_MODES as readonly string[]).includes(detail)) {
        setMode(detail);
      }
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === STORAGE_KEY) {
        setMode(readExperienceMode());
      }
    };
    window.addEventListener(EVENT_NAME, onCustom);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(EVENT_NAME, onCustom);
      window.removeEventListener('storage', onStorage);
    };
  }, []);

  const updateMode = useCallback((next: ExperienceMode) => {
    setMode(next);
    setGlobalExperienceMode(next);
  }, []);

  return [mode, updateMode];
}
