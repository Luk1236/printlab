import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Droplet,
  Eye,
  EyeOff,
  Pencil,
  Printer as PrinterIcon,
  Save,
  Settings2,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { Card, CardContent } from '../Card';
import { Button } from '../Button';
import { useToast } from '../../contexts/ToastContext';
import { type CustomTemplate, loadCustomTemplates, saveCustomTemplates } from './templateStorage';

type TFunction = (key: string, options?: Record<string, unknown>) => string;

export function TemplatesModal({
  onClose,
  onApply,
  t,
}: {
  onClose: () => void;
  onApply: (template: CustomTemplate) => void;
  t: TFunction;
}) {
  const { showToast } = useToast();
  const [templates, setTemplates] = useState<CustomTemplate[]>(loadCustomTemplates);
  const [filterType, setFilterType] = useState<'all' | 'filament' | 'print' | 'printer'>('all');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [editSettings, setEditSettings] = useState('{}');
  const [editSettingsError, setEditSettingsError] = useState<string | null>(null);
  const [deleteConfirmId, setDeleteConfirmId] = useState<string | null>(null);

  const filteredTemplates =
    filterType === 'all' ? templates : templates.filter((tpl) => tpl.type === filterType);

  const saveTemplates = (updated: CustomTemplate[]) => {
    setTemplates(updated);
    saveCustomTemplates(updated);
  };

  const handleDelete = (id: string) => {
    const updated = templates.filter((tpl) => tpl.id !== id);
    saveTemplates(updated);
    setDeleteConfirmId(null);
    showToast(t('profiles.templates.toast.deleted'));
  };

  const handleEdit = (template: CustomTemplate) => {
    setEditingId(template.id);
    setEditName(template.name);
    setEditDesc(template.description);
    setEditSettings(JSON.stringify(template.settings, null, 2));
    setEditSettingsError(null);
  };

  const handleSaveEdit = () => {
    if (!editingId || !editName.trim()) return;
    try {
      const settings = JSON.parse(editSettings);
      const updated = templates.map((tpl) =>
        tpl.id === editingId
          ? { ...tpl, name: editName.trim(), description: editDesc.trim(), settings }
          : tpl
      );
      saveTemplates(updated);
      setEditingId(null);
      showToast(t('profiles.templates.toast.updated'));
    } catch (e) {
      setEditSettingsError((e as Error).message);
    }
  };

  const handleCancelEdit = () => {
    setEditingId(null);
    setEditName('');
    setEditDesc('');
    setEditSettings('{}');
    setEditSettingsError(null);
  };

  const toggleShowInModal = (id: string) => {
    const updated = templates.map((tpl) =>
      tpl.id === id ? { ...tpl, showInModal: !tpl.showInModal } : tpl
    );
    saveTemplates(updated);
  };

  const typeLabels = {
    filament: { label: t('profiles.presets.types.filament'), icon: Droplet, color: 'text-amber-600 dark:text-amber-400' },
    print: { label: t('profiles.presets.types.process'), icon: Settings2, color: 'text-blue-600 dark:text-blue-400' },
    printer: { label: t('profiles.presets.types.printer'), icon: PrinterIcon, color: 'text-purple-600 dark:text-purple-400' },
  };

  const templateToDelete = deleteConfirmId ? templates.find((tpl) => tpl.id === deleteConfirmId) : null;

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (deleteConfirmId) {
          setDeleteConfirmId(null);
        } else if (editingId) {
          handleCancelEdit();
        } else {
          onClose();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [deleteConfirmId, editingId, onClose]);

  return (
    <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
      {templateToDelete && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-60">
          <Card className="w-full max-w-md">
            <CardContent className="p-6">
              <div className="flex items-center gap-3 mb-4">
                <div className="p-2 bg-red-500/20 rounded-lg">
                  <AlertTriangle className="w-6 h-6 text-red-600 dark:text-red-400" />
                </div>
                <div>
                  <h3 className="text-lg font-semibold text-white">{t('profiles.templates.deleteTitle')}</h3>
                  <p className="text-sm text-bambu-gray">{t('profiles.templates.deleteWarning')}</p>
                </div>
              </div>
              <p className="text-white mb-6">
                {t('profiles.templates.deleteConfirm', { name: templateToDelete.name })}
              </p>
              <div className="flex gap-2">
                <Button variant="secondary" onClick={() => setDeleteConfirmId(null)} className="flex-1">
                  {t('common.cancel')}
                </Button>
                <Button onClick={() => handleDelete(deleteConfirmId!)} className="flex-1 bg-red-500 hover:bg-red-600">
                  <Trash2 className="w-4 h-4" />
                  {t('common.delete')}
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      <Card className="w-full max-w-2xl max-h-[80vh] flex flex-col">
        <CardContent className="p-0 flex flex-col h-full">
          <div className="flex items-center justify-between p-4 border-b border-bambu-dark-tertiary">
            <h2 className="text-lg font-semibold text-white flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-amber-600 dark:text-amber-400" />
              {t('profiles.templates.title')}
            </h2>
            <button onClick={onClose} className="text-bambu-gray hover:text-white">
              <X className="w-5 h-5" />
            </button>
          </div>

          <div className="flex items-center gap-2 p-4 border-b border-bambu-dark-tertiary">
            <span className="text-sm text-bambu-gray">{t('profiles.templates.typeFilter')}</span>
            {(['all', 'filament', 'print', 'printer'] as const).map((type) => (
              <button
                key={type}
                onClick={() => setFilterType(type)}
                className={`px-3 py-1 text-sm rounded-lg transition-colors ${
                  filterType === type
                    ? 'bg-bambu-green text-white'
                    : 'bg-bambu-dark text-bambu-gray hover:text-white'
                }`}
              >
                {type === 'all' ? t('common.all') : typeLabels[type].label}
              </button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto p-4">
            {filteredTemplates.length === 0 ? (
              <div className="text-center py-12 text-bambu-gray">
                <Sparkles className="w-12 h-12 mx-auto mb-4 opacity-30" />
                <p>{t('profiles.templates.noTemplates')}</p>
                <p className="text-sm mt-1">{t('profiles.templates.createFirst')}</p>
              </div>
            ) : (
              <div className="space-y-2">
                {filteredTemplates.map((template) => {
                  const typeInfo = typeLabels[template.type];
                  const TypeIcon = typeInfo.icon;

                  if (editingId === template.id) {
                    return (
                      <div
                        key={template.id}
                        className="p-4 bg-bambu-dark rounded-lg border border-bambu-green"
                      >
                        <div className="grid grid-cols-2 gap-3 mb-3">
                          <input
                            type="text"
                            value={editName}
                            onChange={(e) => setEditName(e.target.value)}
                            placeholder={t('profiles.templates.namePlaceholder')}
                            className="px-3 py-2 bg-bambu-dark-secondary border border-bambu-dark-tertiary rounded text-white text-sm focus:border-bambu-green focus:outline-none"
                            autoFocus
                          />
                          <input
                            type="text"
                            value={editDesc}
                            onChange={(e) => setEditDesc(e.target.value)}
                            placeholder={t('profiles.templates.descriptionPlaceholder')}
                            className="px-3 py-2 bg-bambu-dark-secondary border border-bambu-dark-tertiary rounded text-white text-sm focus:border-bambu-green focus:outline-none"
                          />
                        </div>
                        <div className="mb-3">
                          <label className="text-xs text-bambu-gray mb-1 block">{t('profiles.templates.settingsJson')}</label>
                          <textarea
                            value={editSettings}
                            onChange={(e) => {
                              setEditSettings(e.target.value);
                              setEditSettingsError(null);
                            }}
                            rows={6}
                            className={`w-full px-3 py-2 bg-bambu-dark-secondary border rounded text-white text-sm font-mono focus:outline-none ${
                              editSettingsError ? 'border-red-500' : 'border-bambu-dark-tertiary focus:border-bambu-green'
                            }`}
                          />
                          {editSettingsError && (
                            <p className="text-xs text-red-700 dark:text-red-400 mt-1">{editSettingsError}</p>
                          )}
                        </div>
                        <div className="flex gap-2">
                          <Button size="sm" onClick={handleSaveEdit} disabled={!editName.trim()}>
                            <Save className="w-4 h-4" />
                            Save
                          </Button>
                          <Button size="sm" variant="secondary" onClick={handleCancelEdit}>
                            Cancel
                          </Button>
                        </div>
                      </div>
                    );
                  }

                  return (
                    <div
                      key={template.id}
                      className="flex items-center gap-3 p-3 bg-bambu-dark rounded-lg border border-bambu-dark-tertiary hover:border-bambu-gray-dark transition-colors"
                    >
                      <TypeIcon className={`w-5 h-5 ${typeInfo.color} flex-shrink-0`} />
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-white">{template.name}</p>
                        <p className="text-xs text-bambu-gray truncate">{template.description}</p>
                      </div>
                      <span className="text-xs text-bambu-gray-dark px-2 py-1 bg-bambu-dark-secondary rounded">
                        {t('profiles.templates.fieldsCount', { count: Object.keys(template.settings).length })}
                      </span>
                      <button
                        onClick={() => toggleShowInModal(template.id)}
                        className={`p-1 transition-colors ${
                          template.showInModal
                            ? 'text-bambu-green hover:text-bambu-green/70'
                            : 'text-bambu-gray hover:text-white'
                        }`}
                        title={template.showInModal ? t('profiles.templates.shownInModals') : t('profiles.templates.hiddenInModals')}
                      >
                        {template.showInModal ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4" />}
                      </button>
                      <button
                        onClick={() => onApply(template)}
                        className="px-3 py-1 text-xs bg-bambu-green/20 text-bambu-green rounded hover:bg-bambu-green/30 transition-colors"
                      >
                        {t('profiles.templates.apply')}
                      </button>
                      <button
                        onClick={() => handleEdit(template)}
                        className="p-1 text-bambu-gray hover:text-white"
                        title={t('common.edit')}
                      >
                        <Pencil className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => setDeleteConfirmId(template.id)}
                        className="p-1 text-bambu-gray hover:text-red-600 dark:hover:text-red-400"
                        title={t('common.delete')}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
