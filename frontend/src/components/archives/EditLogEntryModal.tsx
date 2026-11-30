import { useTranslation } from 'react-i18next';
import { Button } from '../Button';
import { FAILURE_REASON_KEYS } from '../EditArchiveModal';

interface EditLogEntryModalProps {
  status: string;
  originalStatus: string;
  failureReason: string;
  originalFailureReason: string;
  isSaving: boolean;
  onStatusChange: (status: string) => void;
  onFailureReasonChange: (reason: string) => void;
  onClose: () => void;
  onSave: (body: { failure_reason?: string | null; status?: string }) => void;
}

export function EditLogEntryModal({
  status,
  originalStatus,
  failureReason,
  originalFailureReason,
  isSaving,
  onStatusChange,
  onFailureReasonChange,
  onClose,
  onSave,
}: EditLogEntryModalProps) {
  const { t } = useTranslation();

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="bg-bambu-dark-secondary border border-bambu-dark-tertiary rounded-lg w-full max-w-md mx-4 p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 className="text-lg font-semibold text-white mb-4">
          {t('archives.log.editEntryTitle')}
        </h3>
        <p className="text-xs text-bambu-gray mb-4">
          {t('archives.log.editEntryDescription')}
        </p>

        <div className="space-y-4">
          <div>
            <label className="block text-sm text-bambu-gray mb-1">
              {t('editArchive.status')}
            </label>
            <select
              value={status}
              onChange={(e) => onStatusChange(e.target.value)}
              className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded text-white text-sm focus:border-bambu-green focus:outline-none"
            >
              <option value="completed">{t('archives.log.statuses.completed', { defaultValue: 'completed' })}</option>
              <option value="failed">{t('archives.log.statuses.failed', { defaultValue: 'failed' })}</option>
              <option value="stopped">{t('archives.log.statuses.stopped', { defaultValue: 'stopped' })}</option>
              <option value="cancelled">{t('archives.log.statuses.cancelled', { defaultValue: 'cancelled' })}</option>
              <option value="skipped">{t('archives.log.statuses.skipped', { defaultValue: 'skipped' })}</option>
            </select>
          </div>

          <div>
            <label className="block text-sm text-bambu-gray mb-1">
              {t('editArchive.failureReason')}
            </label>
            <select
              value={failureReason}
              onChange={(e) => onFailureReasonChange(e.target.value)}
              className="w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded text-white text-sm focus:border-bambu-green focus:outline-none"
            >
              <option value="">{t('editArchive.selectReason')}</option>
              {FAILURE_REASON_KEYS.map((key) => (
                <option key={key} value={key}>
                  {t(`editArchive.failureReasons.${key}`)}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex justify-end gap-2 mt-6">
          <Button variant="secondary" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="primary"
            onClick={() => {
              const body: { failure_reason?: string | null; status?: string } = {};
              if (failureReason !== originalFailureReason) {
                body.failure_reason = failureReason || null;
              }
              if (status !== originalStatus) {
                body.status = status;
              }
              if (Object.keys(body).length === 0) {
                onClose();
                return;
              }
              onSave(body);
            }}
            disabled={isSaving}
          >
            {isSaving ? t('editArchive.saving') : t('common.save')}
          </Button>
        </div>
      </div>
    </div>
  );
}
