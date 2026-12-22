import { CalibrationCard } from '../components/calibration/CalibrationCard';
import { useAuth } from '../contexts/AuthContext';

/** Eigener Menüpunkt, damit die Testdrucke nicht erst in den Einstellungen gesucht werden müssen. */
export function CalibrationPage() {
  const { hasPermission } = useAuth();
  return (
    <div className="p-4 md:p-6 max-w-4xl mx-auto" data-testid="calibration-page">
      <CalibrationCard canUpdate={hasPermission('settings:update')} />
    </div>
  );
}
