import { NavLink } from 'react-router-dom';
import { Archive, LifeBuoy, ListOrdered, Menu, Printer } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface MobileBottomNavProps {
  onOpenMenu: () => void;
}

export function MobileBottomNav({ onOpenMenu }: MobileBottomNavProps) {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');

  const tabs = [
    { to: '/', label: isDe ? 'Drucker' : 'Printers', icon: Printer, end: true },
    { to: '/queue', label: isDe ? 'Queue' : 'Queue', icon: ListOrdered, end: false },
    { to: '/archives', label: isDe ? 'Archiv' : 'Archives', icon: Archive, end: false },
    { to: '/error-help', label: isDe ? 'KI-Hilfe' : 'AI Help', icon: LifeBuoy, end: false },
  ];

  return (
    <nav
      aria-label={isDe ? 'Mobile Schnellnavigation' : 'Mobile quick navigation'}
      className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-bambu-dark-secondary/95 backdrop-blur border-t border-bambu-dark-tertiary pb-[env(safe-area-inset-bottom)]"
    >
      <div className="grid grid-cols-5 h-14">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          return (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium transition-colors ${
                  isActive ? 'text-bambu-green' : 'text-bambu-gray hover:text-white'
                }`
              }
            >
              <Icon className="w-5 h-5" />
              <span className="truncate max-w-full px-1">{tab.label}</span>
            </NavLink>
          );
        })}
        <button
          type="button"
          onClick={onOpenMenu}
          className="flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-bambu-gray hover:text-white transition-colors"
        >
          <Menu className="w-5 h-5" />
          <span>{isDe ? 'Menü' : 'Menu'}</span>
        </button>
      </div>
    </nav>
  );
}
