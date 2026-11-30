import { useState } from 'react';
import {
  AlertTriangle,
  Box,
  CalendarClock,
  Camera,
  Clock,
  Cog,
  Download,
  ExternalLink,
  FileBox,
  FileSpreadsheet,
  FileText,
  Globe,
  Image,
  Info,
  Layers,
  MoreVertical,
  Pencil,
  Play,
  Printer,
  Ruler,
  StickyNote,
  Tag as TagIcon,
  Trash2,
  User,
} from 'lucide-react';
import { api } from '../../api/client';
import type { LibraryFileListItem, Permission } from '../../api/client';
import { ContextMenu, type ContextMenuItem } from '../ContextMenu';
import { hasServerThumbnail } from '../../hooks/useAutoLibraryThumbnails';
import { formatDate, formatDuration } from '../../utils/date';
import { formatFileSize } from '../../utils/file';
import { isSliceableLibraryFile, isSlicedLibraryFile } from '../../utils/libraryFiles';
import { estimatePrintCost, formatCostEstimate } from '../../utils/printCostEstimate';
import {
  isImageType,
  isModelPreview,
  isPreviewableLibraryFile,
  isSpreadsheetType,
  isStepType,
  stopRowActivation,
} from '../../utils/libraryGrouping';
import type { SlicerType } from '../../utils/slicer';

type TFunction = (key: string, options?: Record<string, unknown>) => string;

const DEFAULT_BED_LIMIT_MM = 256;

export function FileTypePlaceholderIcon({ fileType, className }: { fileType: string; className: string }) {
  const Icon =
    fileType === 'pdf'
      ? FileText
      : isSpreadsheetType(fileType)
        ? FileSpreadsheet
        : isImageType(fileType)
          ? Image
          : FileBox;
  return <Icon className={className} />;
}

export function DocumentPreviewIcon({ fileType }: { fileType: string }) {
  if (fileType === 'pdf') return <FileText className="w-4 h-4" />;
  if (isSpreadsheetType(fileType)) return <FileSpreadsheet className="w-4 h-4" />;
  return <Image className="w-4 h-4" />;
}

export interface FileCardProps {
  file: LibraryFileListItem;
  isSelected: boolean;
  onSelect: (id: number) => void;
  onDelete: (id: number) => void;
  onDownload: (id: number) => void;
  onPrint?: (file: LibraryFileListItem) => void;
  onSlice?: (file: LibraryFileListItem) => void;
  onOpenInSlicer?: (file: LibraryFileListItem) => void;
  onRunPipeline?: (file: LibraryFileListItem) => void;
  useSlicerApi?: boolean;
  desktopSlicer: SlicerType;
  canSlice?: boolean;
  onPreview?: (file: LibraryFileListItem) => void;
  onRename?: (file: LibraryFileListItem) => void;
  onDetails?: (file: LibraryFileListItem) => void;
  onGenerateThumbnail?: (file: LibraryFileListItem) => void;
  onTagClick?: (tagId: number) => void;
  thumbnailVersion?: number;
  hasPermission: (permission: Permission) => boolean;
  canModify: (
    resource: 'queue' | 'archives' | 'library',
    action: 'update' | 'delete' | 'reprint',
    createdById: number | null | undefined,
  ) => boolean;
  authEnabled: boolean;
  showModified: boolean;
  t: TFunction;
  stackedVariants?: LibraryFileListItem[];
  isStackExpanded?: boolean;
  onToggleStack?: () => void;
  isNestedInStack?: boolean;
  defaultFilamentCost?: number;
  energyCostPerKwh?: number;
  currencySymbol?: string;
}

export function FileCard({
  file,
  isSelected,
  onSelect,
  onDelete,
  onDownload,
  onPrint,
  onSlice,
  onOpenInSlicer,
  onRunPipeline,
  useSlicerApi,
  desktopSlicer,
  canSlice,
  onPreview,
  onRename,
  onDetails,
  onGenerateThumbnail,
  onTagClick,
  thumbnailVersion,
  hasPermission,
  canModify,
  authEnabled,
  showModified,
  t,
  stackedVariants,
  isStackExpanded,
  onToggleStack,
  isNestedInStack,
  defaultFilamentCost,
  energyCostPerKwh,
  currencySymbol = '€',
}: FileCardProps) {
  const [menuAnchor, setMenuAnchor] = useState<{ x: number; y: number } | null>(null);

  const canPreview3d = hasPermission('library:read');
  const canRename = canModify('library', 'update', file.created_by_id);
  const canDelete = canModify('library', 'delete', file.created_by_id);

  const menuItems: ContextMenuItem[] = [];
  if (onPrint && isSlicedLibraryFile(file)) {
    menuItems.push({
      label: t('common.print'),
      icon: <Printer className="w-4 h-4 text-bambu-green" />,
      onClick: () => onPrint(file),
      disabled: !hasPermission('queue:create'),
      title: !hasPermission('queue:create') ? t('fileManager.noPermissionAddToQueue') : undefined,
    });
  }
  if (isSliceableLibraryFile(file, !!useSlicerApi, desktopSlicer) && (useSlicerApi ? onSlice : onOpenInSlicer)) {
    menuItems.push({
      label: t('slice.action'),
      icon: useSlicerApi ? <Cog className="w-4 h-4" /> : <ExternalLink className="w-4 h-4" />,
      onClick: () => {
        if (useSlicerApi) onSlice?.(file);
        else onOpenInSlicer?.(file);
      },
      disabled: !canSlice,
      title: !canSlice ? (useSlicerApi ? t('fileManager.noPermissionSlice') : t('fileManager.noPermissionDownload')) : undefined,
    });
  }
  if (onRunPipeline && useSlicerApi && isSliceableLibraryFile(file, true, desktopSlicer)) {
    menuItems.push({
      label: t('library.runWithPipeline.actionLabel'),
      icon: <Play className="w-4 h-4" />,
      onClick: () => onRunPipeline(file),
      disabled: !hasPermission('pipelines:run'),
      title: !hasPermission('pipelines:run') ? t('library.runWithPipeline.noPermission') : undefined,
    });
  }
  if (onPreview && isPreviewableLibraryFile(file)) {
    const modelPreview = isModelPreview(file);
    menuItems.push({
      label: modelPreview ? t('fileManager.preview3d') : t('fileManager.preview.open'),
      icon: modelPreview ? <Box className="w-4 h-4" /> : <DocumentPreviewIcon fileType={file.file_type} />,
      onClick: () => onPreview(file),
      disabled: !canPreview3d,
      title: !canPreview3d ? t('fileManager.noPermissionPreview') : undefined,
    });
  }
  menuItems.push({
    label: t('common.download'),
    icon: <Download className="w-4 h-4" />,
    onClick: () => onDownload(file.id),
    disabled: !hasPermission('library:read'),
    title: !hasPermission('library:read') ? t('fileManager.noPermissionDownload') : undefined,
  });
  if (onRename) {
    menuItems.push({
      label: t('common.rename'),
      icon: <Pencil className="w-4 h-4" />,
      onClick: () => onRename(file),
      disabled: !canRename,
      title: !canRename ? t('fileManager.noPermissionRenameFile') : undefined,
    });
  }
  if (onDetails) {
    menuItems.push({
      label: t('fileManager.details.title'),
      icon: <Info className="w-4 h-4" />,
      onClick: () => onDetails(file),
      disabled: !canPreview3d,
      title: !canPreview3d ? t('fileManager.noPermissionPreview') : undefined,
    });
  }
  if (file.external_url) {
    menuItems.push({
      label: t('fileManager.details.openLink'),
      icon: <Globe className="w-4 h-4" />,
      onClick: () => window.open(file.external_url!, '_blank', 'noopener,noreferrer'),
    });
  }
  if (onGenerateThumbnail && hasServerThumbnail(file.file_type)) {
    menuItems.push({
      label: t('fileManager.generateThumbnail'),
      icon: <Image className="w-4 h-4" />,
      onClick: () => onGenerateThumbnail(file),
      disabled: !canRename,
      title: !canRename ? t('fileManager.noPermissionGenerateThumbnail') : undefined,
    });
  }
  menuItems.push({
    label: t('common.delete'),
    icon: <Trash2 className="w-4 h-4" />,
    onClick: () => onDelete(file.id),
    danger: true,
    disabled: !canDelete,
    title: !canDelete ? t('fileManager.noPermissionDeleteFile') : undefined,
  });

  const dims = file.dimensions_mm;
  const exceedsBed = dims ? Math.max(dims.x, dims.y, dims.z) > DEFAULT_BED_LIMIT_MM : false;
  const variantTotal = stackedVariants?.length ?? 0;
  const costEstimate = estimatePrintCost({
    filamentGrams: file.filament_used_grams,
    printTimeSeconds: file.print_time_seconds,
    costPerKg: defaultFilamentCost,
    energyCostPerKwh,
  });

  return (
    <div
      className={`group relative bg-bambu-dark-secondary rounded-lg border transition-all cursor-pointer ${
        isSelected
          ? 'border-bambu-green ring-1 ring-bambu-green'
          : isNestedInStack
            ? 'border-bambu-green/35 ring-1 ring-bambu-green/15 hover:border-bambu-green/60'
            : 'border-bambu-dark-tertiary hover:border-bambu-green/50'
      }`}
      onClick={() => onSelect(file.id)}
      onDoubleClick={() => onPreview?.(file)}
    >
      {/* Thumbnail */}
      <div className="aspect-square bg-bambu-dark flex items-center justify-center overflow-hidden rounded-t-lg">
        {file.thumbnail_path ? (
          <img
            src={`${api.getLibraryFileThumbnailUrl(file.id)}${thumbnailVersion ? (api.getLibraryFileThumbnailUrl(file.id).includes('?') ? '&' : '?') + `v=${thumbnailVersion}` : ''}`}
            alt={file.filename}
            className="w-full h-full object-cover"
          />
        ) : (
          <FileTypePlaceholderIcon fileType={file.file_type} className="w-12 h-12 text-bambu-gray/30" />
        )}
        {/* File type badge */}
        <div
          className={`absolute top-2 right-2 text-xs px-1.5 py-0.5 rounded font-medium ${
            file.file_type === '3mf'
              ? 'bg-bambu-green/90 text-white'
              : file.file_type === 'gcode' || file.file_type === 'gcode.3mf'
                ? 'bg-blue-500/90 text-white'
                : file.file_type === 'stl'
                  ? 'bg-purple-500/90 text-white'
                  : isStepType(file.file_type)
                    ? 'bg-amber-500/90 text-white'
                    : file.file_type === 'pdf'
                      ? 'bg-red-500/90 text-white'
                      : isSpreadsheetType(file.file_type)
                        ? 'bg-teal-500/90 text-white'
                        : 'bg-bambu-gray/90 text-white'
          }`}
        >
          {file.file_type.toUpperCase()}
        </div>
        {variantTotal > 0 && onToggleStack && (
          <button
            type="button"
            {...stopRowActivation}
            onClick={onToggleStack}
            className="absolute bottom-2 left-2 inline-flex items-center gap-1 rounded bg-bambu-dark-secondary/90 border border-bambu-green/50 px-1.5 py-0.5 text-[11px] font-medium text-bambu-green hover:bg-bambu-dark transition-colors"
            title={isStackExpanded ? 'Stapel einklappen' : `${variantTotal} verknüpfte Datei(en) anzeigen`}
          >
            <Layers className="w-3 h-3" />
            <span>{isStackExpanded ? 'Einklappen' : `+${variantTotal}`}</span>
          </button>
        )}
      </div>

      {/* Info */}
      <div className="p-3">
        <h3 className="text-sm font-medium text-white truncate" title={file.print_name || file.filename}>
          {file.print_name || file.filename}
        </h3>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 mt-1 text-xs text-bambu-gray">
          <span>{formatFileSize(file.file_size)}</span>
          {file.print_time_seconds && (
            <span className="flex items-center gap-1">
              <Clock className="w-3 h-3" />
              {formatDuration(file.print_time_seconds)}
            </span>
          )}
          {costEstimate && (
            <span
              className="text-bambu-green font-medium"
              title={`Material: ${formatCostEstimate(costEstimate.materialCost, currencySymbol)} · Strom: ${formatCostEstimate(costEstimate.energyCost, currencySymbol)}`}
            >
              {formatCostEstimate(costEstimate.totalCost, currencySymbol)}
            </span>
          )}
        </div>
        {dims && (
          <div
            className={`mt-1 flex items-center gap-1 text-xs ${exceedsBed ? 'text-amber-400' : 'text-bambu-gray'}`}
            title={
              exceedsBed
                ? `Objekt überschreitet Standard-Druckbett (${DEFAULT_BED_LIMIT_MM} mm)`
                : 'Objektmaße (B × T × H)'
            }
          >
            {exceedsBed ? <AlertTriangle className="w-3 h-3 flex-shrink-0" /> : <Ruler className="w-3 h-3 flex-shrink-0" />}
            <span>
              {dims.x} × {dims.y} × {dims.z} mm
            </span>
          </div>
        )}
        {file.sliced_for_model && (
          <div className="mt-1 text-xs text-bambu-gray flex items-center gap-1">
            <Printer className="w-3 h-3" />
            {file.sliced_for_model}
          </div>
        )}
        {(file.variant_count ?? 0) > 1 && (
          <div className="mt-1 text-xs text-bambu-green flex items-center gap-1">
            <Layers className="w-3 h-3" />
            {t('fileManager.variants.badge', { count: file.variant_count })}
          </div>
        )}
        {file.print_count > 0 && (
          <div className="mt-1 text-xs text-bambu-green">{t('fileManager.printedCount', { count: file.print_count })}</div>
        )}
        {(file.external_url || file.has_notes || (file.photo_count ?? 0) > 0) && (
          <div className="mt-1 flex items-center gap-2 text-xs text-bambu-gray" {...stopRowActivation}>
            {file.external_url && (
              <a
                href={file.external_url}
                target="_blank"
                rel="noopener noreferrer"
                className="p-0.5 rounded hover:text-bambu-green"
                title={t('fileManager.details.openLink')}
                aria-label={t('fileManager.details.openLink')}
              >
                <Globe className="w-3.5 h-3.5" />
              </a>
            )}
            {file.has_notes && (
              <button
                type="button"
                onClick={() => onDetails?.(file)}
                className="p-0.5 rounded hover:text-bambu-green"
                title={t('fileManager.details.hasNotes')}
                aria-label={t('fileManager.details.hasNotes')}
              >
                <StickyNote className="w-3.5 h-3.5" />
              </button>
            )}
            {(file.photo_count ?? 0) > 0 && (
              <button
                type="button"
                onClick={() => onDetails?.(file)}
                className="flex items-center gap-0.5 p-0.5 rounded hover:text-bambu-green"
                title={t('fileManager.details.photoCount', { count: file.photo_count })}
                aria-label={t('fileManager.details.photoCount', { count: file.photo_count })}
              >
                <Camera className="w-3.5 h-3.5" />
                <span>{file.photo_count}</span>
              </button>
            )}
          </div>
        )}
        {authEnabled && file.created_by_username && (
          <div className="mt-1 text-xs text-bambu-gray flex items-center gap-1">
            <User className="w-3 h-3" />
            {file.created_by_username}
          </div>
        )}
        {showModified && (
          <div className="mt-1 text-xs text-bambu-gray flex items-center gap-1" title={t('fileManager.lastModified')}>
            <CalendarClock className="w-3 h-3" />
            {formatDate(file.fs_modified_at ?? file.created_at)}
          </div>
        )}
        {(file.tags?.length ?? 0) > 0 && (
          <div className="mt-2 flex flex-wrap gap-1" {...stopRowActivation}>
            {file.tags!.map((tg) => (
              <button
                key={tg.id}
                type="button"
                onClick={() => onTagClick?.(tg.id)}
                className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full text-[10px] bg-bambu-green/10 text-bambu-green hover:bg-bambu-green/20 transition-colors max-w-full"
                title={tg.name}
              >
                <TagIcon className="w-2.5 h-2.5 flex-shrink-0" />
                <span className="truncate">{tg.name}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Actions */}
      <div
        className="absolute bottom-2 right-2 transition-opacity can-hover:opacity-0 group-hover:opacity-100 group-focus-within:opacity-100"
        {...stopRowActivation}
      >
        <button
          onClick={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            setMenuAnchor({ x: rect.left, y: rect.bottom + 4 });
          }}
          className="p-1.5 rounded bg-bambu-dark-secondary/90 hover:bg-bambu-dark-tertiary"
        >
          <MoreVertical className="w-4 h-4 text-bambu-gray" />
        </button>
        {menuAnchor && (
          <ContextMenu x={menuAnchor.x} y={menuAnchor.y} items={menuItems} onClose={() => setMenuAnchor(null)} />
        )}
      </div>

      {/* Selection checkbox */}
      <div
        className={`absolute top-2 left-2 w-5 h-5 rounded border-2 flex items-center justify-center transition-all ${
          isSelected
            ? 'bg-bambu-green border-bambu-green'
            : 'border-white/30 bg-black/30 can-hover:opacity-0 group-hover:opacity-100 group-focus-within:opacity-100'
        }`}
      >
        {isSelected && <div className="w-2 h-2 bg-white rounded-sm" />}
      </div>
    </div>
  );
}
