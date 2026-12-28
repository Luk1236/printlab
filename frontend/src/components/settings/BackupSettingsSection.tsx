import { lazy, Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, Shield } from 'lucide-react';
import { BackupIntegrityCard } from './BackupIntegrityCard';
import { ExternalBackupCard } from './ExternalBackupCard';

const LazyGitHubBackupSettings = lazy(() =>
  import('../GitHubBackupSettings').then((m) => ({ default: m.GitHubBackupSettings }))
);

export function BackupSettingsSection() {
  const { t } = useTranslation();
  return (
    <div id="card-backup">
      <div className="mb-4 p-3 bg-amber-50 dark:bg-amber-500/10 border border-amber-300 dark:border-amber-500/30 rounded-lg flex items-start gap-2">
        <Shield className="text-amber-600 dark:text-amber-400 flex-shrink-0 mt-0.5" size={16} />
        <p className="text-sm text-amber-700 dark:text-amber-400">{t('backup.includesEncryptionKey')}</p>
      </div>
      <ExternalBackupCard />
      <BackupIntegrityCard />
      <Suspense fallback={<Loader2 className="w-6 h-6 animate-spin text-bambu-green" />}>
        <LazyGitHubBackupSettings />
      </Suspense>
    </div>
  );
}
