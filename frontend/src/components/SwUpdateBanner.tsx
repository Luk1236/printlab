import { useEffect, useState } from 'react';
import { RefreshCw, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export function SwUpdateBanner() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const handler = () => setVisible(true);
    window.addEventListener('printlab:sw-update-available', handler);
    return () => window.removeEventListener('printlab:sw-update-available', handler);
  }, []);

  if (!visible) return null;

  return (
    <div
      role="status"
      className="bg-sky-500/15 border-b border-sky-500/30 px-4 py-2 flex items-center justify-between gap-3 text-sm"
    >
      <div className="flex items-center gap-2 text-sky-200">
        <RefreshCw className="w-4 h-4 text-sky-400 shrink-0" />
        <span>
          {isDe
            ? 'Neue PrintLab-Oberfläche im Hintergrund geladen.'
            : 'A new PrintLab web UI version is ready.'}
        </span>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="font-semibold underline text-white hover:text-sky-300"
        >
          {isDe ? 'Jetzt neu laden' : 'Reload now'}
        </button>
      </div>
      <button
        type="button"
        onClick={() => setVisible(false)}
        className="p-1 rounded hover:bg-bambu-dark-tertiary text-bambu-gray hover:text-white"
        aria-label={isDe ? 'Hinweis schließen' : 'Dismiss'}
      >
        <X className="w-4 h-4" />
      </button>
    </div>
  );
}
