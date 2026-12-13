import { lazy, Suspense, type ComponentProps } from 'react';
import { createPortal } from 'react-dom';

const Dialog = lazy(() => import('./PlateMismatchDialog').then((module) => ({ default: module.PlateMismatchDialog })));

type Props = ComponentProps<typeof Dialog>;

const stop = (event: { stopPropagation: () => void }) => event.stopPropagation();

/**
 * Das Platten-Menü, erst beim Öffnen geladen (es zieht Slice- und Druckfenster nach) und am Seitenende eingehängt.
 * React reicht Klicks und Formular-Ereignisse auch durch ein Portal nach oben: ohne die Sperre würde das Absenden im
 * Druckfenster des Menüs das Formular darunter mit abschicken.
 */
export function LazyPlateMismatchDialog(props: Props) {
  return createPortal(
    <div onClick={stop} onSubmit={stop}>
      <Suspense fallback={null}>
        <Dialog {...props} />
      </Suspense>
    </div>,
    document.body,
  );
}
