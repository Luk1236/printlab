import { useSyncExternalStore } from 'react';
import { getUiProfile, SIDEBAR_LAYOUT_CHANGED_EVENT, type UiProfileId } from '../utils/sidebarLayout';

function subscribe(onChange: () => void) {
  window.addEventListener(SIDEBAR_LAYOUT_CHANGED_EVENT, onChange);
  return () => window.removeEventListener(SIDEBAR_LAYOUT_CHANGED_EVENT, onChange);
}

/** Gewähltes Oberflächen-Profil; ändert sich sofort mit der Auswahl in den Einstellungen. */
export function useUiProfile(): UiProfileId {
  return useSyncExternalStore(subscribe, getUiProfile);
}
