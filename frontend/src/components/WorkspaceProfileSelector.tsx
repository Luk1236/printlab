import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Building2, Home, Layers, Wrench } from 'lucide-react';
import { Card, CardContent, CardHeader } from './Card';
import { applyUiProfile, getUiProfile, type UiProfileId } from '../utils/sidebarLayout';
import { useToast } from '../contexts/ToastContext';

const PROFILE_OPTIONS: Array<{
  id: UiProfileId;
  icon: typeof Home;
  deTitle: string;
  enTitle: string;
  deDesc: string;
  enDesc: string;
}> = [
  {
    id: 'hobby',
    icon: Home,
    deTitle: 'Basis / Hobby',
    enTitle: 'Basic / Hobby',
    deDesc: 'Fokus auf Drucker, Warteschlange, Archiv, Dateien, Inventar und Wartung.',
    enDesc: 'Focused on printers, queue, archives, files, inventory, and maintenance.',
  },
  {
    id: 'workshop',
    icon: Wrench,
    deTitle: 'Werkstatt & Automation',
    enTitle: 'Workshop & Automation',
    deDesc: 'Alle Werkstatt-, KI-, Fehlerhilfe- und Automationsfunktionen ohne Finanzen.',
    enDesc: 'All workshop, AI, error-help, and automation features without billing.',
  },
  {
    id: 'commercial',
    icon: Building2,
    deTitle: 'Gewerbe / Vollumfang',
    enTitle: 'Commercial / Full',
    deDesc: 'Vollständige Oberfläche inklusive Angebote, Rechnungen und XRechnung/DATEV.',
    enDesc: 'Full workspace including quotes, invoices, and accounting exports.',
  },
];

export function WorkspaceProfileSelector() {
  const { i18n } = useTranslation();
  const { showToast } = useToast();
  const isDe = i18n.language.startsWith('de');
  const [selected, setSelected] = useState<UiProfileId>(() => getUiProfile());

  const handleSelect = (id: UiProfileId) => {
    applyUiProfile(id);
    setSelected(id);
    showToast(
      isDe ? 'Oberflächen-Profil angewendet' : 'Workspace profile applied',
      'success',
    );
  };

  return (
    <Card id="card-ui-profile">
      <CardHeader>
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <Layers className="w-5 h-5 text-bambu-green" />
          {isDe ? 'Oberflächen-Profil (Seitenleiste)' : 'Workspace Profile (Sidebar)'}
        </h2>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-bambu-gray">
          {isDe
            ? 'Blendet nicht benötigte Bereiche in der Seitenleiste aus, ohne Funktionen abzuschalten.'
            : 'Hides unused navigation entries in the sidebar without disabling backend features.'}
        </p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {PROFILE_OPTIONS.map((opt) => {
            const Icon = opt.icon;
            const active = selected === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => handleSelect(opt.id)}
                className={`text-left p-3 rounded-lg border transition-colors ${
                  active
                    ? 'border-bambu-green bg-bambu-green/10 text-white'
                    : 'border-bambu-dark-tertiary bg-bambu-dark text-bambu-gray hover:text-white hover:border-bambu-gray/50'
                }`}
              >
                <div className="flex items-center gap-2 font-medium text-sm mb-1">
                  <Icon className="w-4 h-4 text-bambu-green shrink-0" />
                  <span>{isDe ? opt.deTitle : opt.enTitle}</span>
                </div>
                <p className="text-xs opacity-80">{isDe ? opt.deDesc : opt.enDesc}</p>
              </button>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}
