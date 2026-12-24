import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  Archive,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Copy,
  Edit2,
  Eraser,
  Package,
  Printer,
  RotateCcw,
  Search,
  Trash2,
} from 'lucide-react';
import { api } from '../../api/client';
import type { InventorySpool, LocationHASensorReading, SpoolCatalogEntry } from '../../api/client';
import { Button } from '../Button';
import { formatInventoryDate, formatLastDriedDetails } from './inventoryFormat';
import { buildFilamentBackground } from '../filamentSwatchHelpers';
import { resolveSpoolColorName } from '../../utils/colors';
import type { DateFormat } from '../../utils/date';
import { describeHASensorReading, iconForHASensor } from '../../utils/haSensorDisplay';
import {
  locationSensorReadingAlertStatus,
  locationSensorValueColorClass,
  type LocationSensorAlertColor,
} from '../../utils/locationSensorDefaults';

export type InventoryTFn = (key: string, opts?: Record<string, unknown>) => string;

// Slim shape for the LOCATION column — only the fields actually rendered.
// Sourced from either local SpoolAssignment or SpoolmanSlotAssignment.
export type InventoryLocationDisplay = {
  printer_id: number;
  printer_name: string | null;
  ams_id: number;
  tray_id: number;
  ams_label: string | null;
};

export type InventoryCellCtx = {
  spool: InventorySpool;
  remaining: number;
  pct: number;
  assignmentMap: Record<number, InventoryLocationDisplay>;
  catalogMap: Record<number, SpoolCatalogEntry>;
  locationReadingsMap: Record<number, LocationHASensorReading[]>;
  currencySymbol: string;
  dateFormat: DateFormat;
  t: InventoryTFn;
  onSyncWeight?: (spool: InventorySpool) => void;
  colorizeLocationSensors: boolean;
  locationSensorAboveColor: LocationSensorAlertColor;
  locationSensorBelowColor: LocationSensorAlertColor;
  locationSensorOptimalColor: LocationSensorAlertColor;
};

function formatSpoolWeight(g: number, useKg = false): string {
  if (useKg && g >= 1000) return `${(g / 1000).toFixed(1)}kg`;
  return `${Math.round(g)}g`;
}

/* Pagination bar (reused for cards view) */
export function PaginationBar({
  pageIndex,
  pageSize,
  totalRows,
  totalPages,
  onPageChange,
  onPageSizeChange,
  t,
}: {
  pageIndex: number;
  pageSize: number;
  totalRows: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
  t: (key: string) => string;
}) {
  const isShowAll = pageSize === -1;
  if (totalPages <= 1 && !isShowAll) return null;
  const effectiveSize = isShowAll ? totalRows || 1 : pageSize;
  return (
    <div className="flex items-center justify-between pt-2 text-sm">
      <span className="text-bambu-gray">
        {isShowAll ? (
          `${totalRows} ${totalRows !== 1 ? t('inventory.spools') : t('inventory.spool')}`
        ) : (
          <>
            {t('inventory.showing')} {pageIndex * effectiveSize + 1} {t('inventory.to')}{' '}
            {Math.min((pageIndex + 1) * effectiveSize, totalRows)} {t('inventory.of')} {totalRows}{' '}
            {t('inventory.spools')}
          </>
        )}
      </span>
      <div className="flex items-center gap-2">
        <span className="text-bambu-gray">{t('inventory.show')}</span>
        <select
          value={pageSize}
          onChange={(e) => onPageSizeChange(Number(e.target.value))}
          className="px-2 py-1 bg-bambu-dark-secondary border border-bambu-dark-tertiary rounded text-white text-sm focus:outline-none focus:border-bambu-green"
        >
          {[15, 30, 50, 100].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
          <option value={-1}>{t('inventory.all')}</option>
        </select>
        {!isShowAll && (
          <>
            <button
              onClick={() => onPageChange(0)}
              disabled={pageIndex === 0}
              className="p-1.5 rounded text-bambu-gray hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
            >
              <ChevronsLeft className="w-4 h-4" />
            </button>
            <button
              onClick={() => onPageChange(Math.max(0, pageIndex - 1))}
              disabled={pageIndex === 0}
              className="p-1.5 rounded text-bambu-gray hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <span className="text-bambu-gray px-2 whitespace-nowrap">
              {t('inventory.page')} {pageIndex + 1} {t('inventory.of')} {totalPages}
            </span>
            <button
              onClick={() => onPageChange(Math.min(totalPages - 1, pageIndex + 1))}
              disabled={pageIndex >= totalPages - 1}
              className="p-1.5 rounded text-bambu-gray hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
            <button
              onClick={() => onPageChange(totalPages - 1)}
              disabled={pageIndex >= totalPages - 1}
              className="p-1.5 rounded text-bambu-gray hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
            >
              <ChevronsRight className="w-4 h-4" />
            </button>
          </>
        )}
      </div>
    </div>
  );
}

/* Spool card for cards view */
export function SpoolCard({
  spool,
  remaining,
  pct,
  onClick,
  onPrintLabel,
  onCopy,
  t,
  colorizeLocationSensors,
  locationSensorAboveColor,
  locationSensorBelowColor,
  locationSensorOptimalColor,
  dateFormat,
}: {
  spool: InventorySpool;
  remaining: number;
  pct: number;
  onClick: () => void;
  onPrintLabel?: () => void;
  onCopy?: () => void;
  t: (key: string, opts?: Record<string, unknown>) => string;
  colorizeLocationSensors: boolean;
  locationSensorAboveColor: LocationSensorAlertColor;
  locationSensorBelowColor: LocationSensorAlertColor;
  locationSensorOptimalColor: LocationSensorAlertColor;
  dateFormat: DateFormat;
}) {
  const bannerStyle = buildFilamentBackground({
    rgba: spool.rgba,
    extraColors: spool.extra_colors,
    effectType: spool.effect_type,
    subtype: spool.subtype,
    effectSize: 'card',
  });
  return (
    <div
      className={`bg-bambu-dark-secondary rounded-lg overflow-hidden border border-bambu-dark-tertiary hover:border-bambu-green transition-colors cursor-pointer ${spool.archived_at ? 'opacity-50' : ''}`}
      onClick={onClick}
    >
      <div className="h-14 flex items-center justify-center" style={bannerStyle}>
        <span className="bg-white/90 text-gray-800 px-3 py-0.5 rounded-full text-sm font-medium">
          {resolveSpoolColorName(spool.color_name, spool.rgba, spool.color_name_is_synthesized) || '-'}
        </span>
        {onCopy && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onCopy();
            }}
            className="p-1.5 bg-black/20 hover:bg-black/40 text-white rounded-full transition-colors"
            title={t('inventory.copySpool')}
          >
            <Copy className="w-3.5 h-3.5" />
          </button>
        )}
      </div>
      <div className="p-4 space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="font-semibold text-white">
              {spool.material}
              {spool.subtype ? ` ${spool.subtype}` : ''}
            </h3>
            <p className="text-sm text-bambu-gray">{spool.brand || '-'}</p>
          </div>
          <div className="flex items-center gap-1">
            {onPrintLabel && (
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onPrintLabel();
                }}
                className="p-1 text-bambu-gray hover:text-white rounded transition-colors"
                title={t('inventory.labels.printOne')}
                aria-label={t('inventory.labels.printOne')}
              >
                <Printer className="w-4 h-4" />
              </button>
            )}
            <span className="text-xs font-mono text-bambu-gray bg-bambu-dark-tertiary px-2 py-1 rounded">
              #{spool.id}
            </span>
          </div>
        </div>
        <div>
          <div className="flex justify-between text-xs text-bambu-gray mb-1">
            <span>{t('inventory.remaining')}</span>
            <span>{Math.round(pct)}%</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex-1 h-2 bg-bambu-dark-tertiary rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full ${pct > 50 ? 'bg-bambu-green' : pct > 20 ? 'bg-yellow-500' : 'bg-red-500'}`}
                style={{ width: `${Math.min(pct, 100)}%` }}
              />
            </div>
            <span className="text-xs text-bambu-gray min-w-[40px] text-right">
              {Math.round(remaining)}g
            </span>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2 text-xs">
          {spool.last_dried_at && (
            <div className="col-span-2">
              <span className="text-bambu-gray/60">{t('inventory.lastDried')}: </span>
              <span className="text-bambu-gray">
                {[formatInventoryDate(spool.last_dried_at, dateFormat), formatLastDriedDetails(spool)].filter(Boolean).join(' · ')}
              </span>
            </div>
          )}
          <div>
            <span className="text-bambu-gray/60">{t('inventory.labelWeight')}: </span>
            <span className="text-bambu-gray">{formatSpoolWeight(spool.label_weight)}</span>
          </div>
          <div>
            <span className="text-bambu-gray/60">{t('inventory.weightUsed')}: </span>
            <span className="text-bambu-gray">
              {spool.weight_used > 0 ? formatSpoolWeight(spool.weight_used) : '-'}
            </span>
          </div>
        </div>
        {spool.location_id && (
          <SpoolLocationFooter
            locationId={spool.location_id}
            locationName={spool.storage_location ?? null}
            isLast={!spool.note}
            colorize={colorizeLocationSensors}
            aboveColor={locationSensorAboveColor}
            belowColor={locationSensorBelowColor}
            optimalColor={locationSensorOptimalColor}
          />
        )}
        {spool.note && (
          <div
            className="text-xs text-bambu-gray/60 pt-3 border-t border-bambu-dark-tertiary truncate"
            title={spool.note}
          >
            {spool.note}
          </div>
        )}
      </div>
    </div>
  );
}

const LOCATION_SENSOR_CATEGORY_ORDER: Record<string, number> = {
  temperature: 0,
  humidity: 1,
  battery: 2,
};

function locationSensorIconGapClass(deviceClass: string | null): string {
  if (deviceClass === 'humidity') return 'mr-[2px]';
  if (deviceClass === 'battery') return 'mr-[3px]';
  return '';
}

function describeLocationSensor(
  reading: LocationHASensorReading,
  t: (key: string, opts?: Record<string, unknown>) => string,
): string {
  return describeHASensorReading(reading, t, { decimals: 2 });
}

function locationSensorCellColor(
  reading: LocationHASensorReading,
  colorize: boolean,
  aboveColor: LocationSensorAlertColor,
  belowColor: LocationSensorAlertColor,
  optimalColor: LocationSensorAlertColor,
): string {
  if (!colorize) return 'text-bambu-gray';
  const status = locationSensorReadingAlertStatus(reading);
  return locationSensorValueColorClass(status, aboveColor, belowColor, optimalColor) || 'text-bambu-gray';
}

export function LocationSensorReadingText({
  reading,
  colorize,
  aboveColor,
  belowColor,
  optimalColor,
  t,
  className = '',
  showTitle = false,
}: {
  reading: LocationHASensorReading;
  colorize: boolean;
  aboveColor: LocationSensorAlertColor;
  belowColor: LocationSensorAlertColor;
  optimalColor: LocationSensorAlertColor;
  t: (key: string, opts?: Record<string, unknown>) => string;
  className?: string;
  showTitle?: boolean;
}) {
  const colorClass = locationSensorCellColor(reading, colorize, aboveColor, belowColor, optimalColor);
  return (
    <span
      title={showTitle ? reading.name : undefined}
      className={className ? `${className} ${colorClass}` : colorClass}
    >
      {describeLocationSensor(reading, t)}
    </span>
  );
}

function SpoolLocationFooter({
  locationId,
  locationName,
  isLast,
  colorize,
  aboveColor,
  belowColor,
  optimalColor,
}: {
  locationId: number;
  locationName: string | null;
  isLast: boolean;
  colorize: boolean;
  aboveColor: LocationSensorAlertColor;
  belowColor: LocationSensorAlertColor;
  optimalColor: LocationSensorAlertColor;
}) {
  const { t } = useTranslation();

  const { data: settings } = useQuery({ queryKey: ['settings'], queryFn: api.getSettings });
  const pollIntervalMs = (settings?.location_sensor_poll_interval || 120) * 1000;

  const { data: sensorsList } = useQuery({
    queryKey: ['locationHaSensors'],
    queryFn: () => api.getLocationHASensors(),
  });
  const hasSensor = (sensorsList ?? []).some((s) => s.location_id === locationId);

  const { data: allReadings } = useQuery({
    queryKey: ['locationHaSensorReadings', locationId],
    queryFn: () => api.getLocationHASensorReadings(locationId, false),
    refetchInterval: pollIntervalMs,
    enabled: hasSensor,
  });
  const readings = allReadings?.filter((r) => r.show_on_card);

  if (!readings?.length) return null;

  const batteryReading = readings.find((r) => r.device_class === 'battery');
  const otherReadings = readings
    .filter((r) => r.device_class !== 'battery')
    .sort(
      (a, b) =>
        (LOCATION_SENSOR_CATEGORY_ORDER[a.device_class ?? ''] ?? 99) -
        (LOCATION_SENSOR_CATEGORY_ORDER[b.device_class ?? ''] ?? 99),
    );

  return (
    <div
      className={`flex items-center gap-2 pt-3 border-t border-bambu-dark-tertiary text-xs text-bambu-gray ${isLast ? '-mb-1' : ''}`}
    >
      {locationName && <span className="truncate">{locationName}</span>}
      <span className="text-bambu-gray/40">|</span>
      <div className="flex items-center gap-3">
        {otherReadings.map((reading, index) => {
          const Icon = iconForHASensor(reading);
          const firstIconOffsetClass = index === 0 ? 'ml-[-3.6px]' : '';
          return (
            <span key={reading.id} title={reading.name} className="flex items-center gap-[3px]">
              <Icon className={`w-3 h-3 ${locationSensorIconGapClass(reading.device_class)} ${firstIconOffsetClass}`} />
              <span className={locationSensorCellColor(reading, colorize, aboveColor, belowColor, optimalColor)}>
                {describeLocationSensor(reading, t)}
              </span>
            </span>
          );
        })}
      </div>
      {batteryReading &&
        (() => {
          const Icon = iconForHASensor(batteryReading);
          return (
            <span key={batteryReading.id} title={batteryReading.name} className="flex items-center gap-[3px] ml-auto">
              <Icon className={`w-3 h-3 ${locationSensorIconGapClass(batteryReading.device_class)}`} />
              <span className={locationSensorCellColor(batteryReading, colorize, aboveColor, belowColor, optimalColor)}>
                {describeLocationSensor(batteryReading, t)}
              </span>
            </span>
          );
        })()}
    </div>
  );
}

/* Single spool row for table view */
export function SpoolTableRow({
  spool,
  remaining,
  pct,
  isSelected,
  onToggleSelected,
  onEdit,
  onCopy,
  onRestore,
  onArchive,
  onDelete,
  onPrintLabel,
  onResetConsumedCounter,
  visibleColumns,
  assignmentMap,
  catalogMap,
  locationReadingsMap,
  currencySymbol,
  dateFormat,
  t,
  onSyncWeight,
  colorizeLocationSensors,
  locationSensorAboveColor,
  locationSensorBelowColor,
  locationSensorOptimalColor,
  renderCell,
}: {
  spool: InventorySpool;
  remaining: number;
  pct: number;
  isSelected?: boolean;
  onToggleSelected?: () => void;
  onEdit: () => void;
  onCopy?: () => void;
  onRestore: () => void;
  onArchive: () => void;
  onDelete: () => void;
  onPrintLabel?: () => void;
  onResetConsumedCounter?: () => void;
  visibleColumns: string[];
  assignmentMap: Record<number, InventoryLocationDisplay>;
  catalogMap: Record<number, SpoolCatalogEntry>;
  locationReadingsMap: Record<number, LocationHASensorReading[]>;
  currencySymbol: string;
  dateFormat: DateFormat;
  t: InventoryTFn;
  onSyncWeight?: (spool: InventorySpool) => void;
  colorizeLocationSensors: boolean;
  locationSensorAboveColor: LocationSensorAlertColor;
  locationSensorBelowColor: LocationSensorAlertColor;
  locationSensorOptimalColor: LocationSensorAlertColor;
  renderCell: (colId: string, ctx: InventoryCellCtx) => ReactNode;
}) {
  const ctx: InventoryCellCtx = {
    spool,
    remaining,
    pct,
    assignmentMap,
    catalogMap,
    locationReadingsMap,
    currencySymbol,
    dateFormat,
    t,
    onSyncWeight,
    colorizeLocationSensors,
    locationSensorAboveColor,
    locationSensorBelowColor,
    locationSensorOptimalColor,
  };
  return (
    <tr
      className={`border-b border-bambu-dark-tertiary/50 hover:bg-bambu-dark-tertiary/30 transition-colors cursor-pointer ${
        spool.archived_at ? 'opacity-50' : ''
      } ${isSelected ? 'bg-bambu-green/10' : ''}`}
      onClick={onEdit}
    >
      <td className="w-10 px-3 py-3" onClick={(e) => e.stopPropagation()}>
        {onToggleSelected && (
          <input
            type="checkbox"
            className="h-4 w-4 cursor-pointer"
            aria-label={t('inventory.bulk.selectRow')}
            checked={!!isSelected}
            onChange={onToggleSelected}
          />
        )}
      </td>
      {visibleColumns.map((colId) => (
        <td key={colId} className="py-3 px-4">
          {renderCell(colId, ctx)}
        </td>
      ))}
      <td className="py-3 px-4">
        <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
          <button onClick={onEdit} className="p-1.5 text-bambu-gray hover:text-white rounded transition-colors" title={t('common.edit')}>
            <Edit2 className="w-4 h-4" />
          </button>
          {onCopy && (
            <button onClick={onCopy} className="p-1.5 text-bambu-gray hover:text-bambu-green rounded transition-colors" title={t('inventory.copySpool')}>
              <Copy className="w-4 h-4" />
            </button>
          )}
          {onPrintLabel && (
            <button onClick={onPrintLabel} className="p-1.5 text-bambu-gray hover:text-white rounded transition-colors" title={t('inventory.labels.printOne')}>
              <Printer className="w-4 h-4" />
            </button>
          )}
          {onResetConsumedCounter && spool.weight_used > 0 && (
            <button onClick={onResetConsumedCounter} className="p-1.5 text-bambu-gray hover:text-orange-600 dark:hover:text-orange-400 rounded transition-colors" title={t('inventory.resetConsumedCounterTooltip')}>
              <Eraser className="w-4 h-4" />
            </button>
          )}
          {spool.archived_at ? (
            <button onClick={onRestore} className="p-1.5 text-bambu-gray hover:text-bambu-green rounded transition-colors" title={t('inventory.restore')}>
              <RotateCcw className="w-4 h-4" />
            </button>
          ) : (
            <button onClick={onArchive} className="p-1.5 text-bambu-gray hover:text-yellow-600 dark:hover:text-yellow-400 rounded transition-colors" title={t('inventory.archive')}>
              <Archive className="w-4 h-4" />
            </button>
          )}
          <button onClick={onDelete} className="p-1.5 text-bambu-gray hover:text-red-600 dark:hover:text-red-400 rounded transition-colors" title={t('common.delete')}>
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      </td>
    </tr>
  );
}

/* Grouped spool rows for table view */
export function SpoolTableGroup({
  spools,
  headerSpool,
  remaining,
  pct,
  isExpanded,
  onToggle,
  onEdit,
  onCopy,
  onArchive,
  onDelete,
  onPrintLabel,
  onResetConsumedCounter,
  visibleColumns,
  assignmentMap,
  catalogMap,
  locationReadingsMap,
  currencySymbol,
  dateFormat,
  t,
  onSyncWeight,
  colorizeLocationSensors,
  locationSensorAboveColor,
  locationSensorBelowColor,
  locationSensorOptimalColor,
  selectedIds,
  onToggleSelected,
  onToggleGroupSelected,
  renderCell,
}: {
  spools: InventorySpool[];
  headerSpool: InventorySpool;
  remaining: number;
  pct: number;
  isExpanded: boolean;
  onToggle: () => void;
  onEdit: (spool: InventorySpool) => void;
  onCopy?: (spool: InventorySpool) => void;
  onArchive: (id: number) => void;
  onDelete: (id: number) => void;
  onPrintLabel?: (spoolId: number) => void;
  onResetConsumedCounter?: (id: number) => void;
  visibleColumns: string[];
  assignmentMap: Record<number, InventoryLocationDisplay>;
  catalogMap: Record<number, SpoolCatalogEntry>;
  locationReadingsMap: Record<number, LocationHASensorReading[]>;
  currencySymbol: string;
  dateFormat: DateFormat;
  t: InventoryTFn;
  onSyncWeight?: (spool: InventorySpool) => void;
  colorizeLocationSensors: boolean;
  locationSensorAboveColor: LocationSensorAlertColor;
  locationSensorBelowColor: LocationSensorAlertColor;
  locationSensorOptimalColor: LocationSensorAlertColor;
  selectedIds?: Set<number>;
  onToggleSelected?: (id: number) => void;
  onToggleGroupSelected?: (ids: number[], select: boolean) => void;
  renderCell: (colId: string, ctx: InventoryCellCtx) => ReactNode;
}) {
  const allMembersSelected = !!selectedIds && spools.every((s) => selectedIds.has(s.id));
  const headerCtx: InventoryCellCtx = {
    spool: headerSpool,
    remaining,
    pct,
    assignmentMap,
    catalogMap,
    locationReadingsMap,
    currencySymbol,
    dateFormat,
    t,
    onSyncWeight,
    colorizeLocationSensors,
    locationSensorAboveColor,
    locationSensorBelowColor,
    locationSensorOptimalColor,
  };
  return (
    <>
      <tr
        className="border-b border-bambu-dark-tertiary/50 hover:bg-bambu-dark-tertiary/30 transition-colors cursor-pointer bg-bambu-green/5"
        onClick={onToggle}
      >
        <td className="w-10 px-3 py-3" onClick={(e) => e.stopPropagation()}>
          {onToggleGroupSelected && (
            <input
              type="checkbox"
              className="h-4 w-4 cursor-pointer"
              aria-label={t('inventory.bulk.selectGroup')}
              checked={allMembersSelected}
              onChange={(e) => onToggleGroupSelected(spools.map((s) => s.id), e.target.checked)}
            />
          )}
        </td>
        {visibleColumns.map((colId, idx) => (
          <td key={colId} className="py-3 px-4">
            {idx === 0 ? (
              <div className="flex items-center gap-2">
                <ChevronDown className={`w-4 h-4 text-bambu-gray transition-transform ${isExpanded ? '' : '-rotate-90'}`} />
                {renderCell(colId, headerCtx)}
              </div>
            ) : colId === 'id' ? (
              <span className="text-xs font-medium bg-bambu-green/20 text-bambu-green px-2 py-0.5 rounded-full">
                {t('inventory.groupedSpools', { count: spools.length })}
              </span>
            ) : (
              renderCell(colId, headerCtx)
            )}
          </td>
        ))}
        <td className="py-3 px-4">
          <span className="text-xs text-bambu-gray">
            {spools.map((s) => `#${s.id}`).join(', ')}
          </span>
        </td>
      </tr>
      {isExpanded &&
        spools.map((spool) => {
          const r = Math.max(0, spool.label_weight - spool.weight_used);
          const p = spool.label_weight > 0 ? (r / spool.label_weight) * 100 : 0;
          return (
            <SpoolTableRow
              key={spool.id}
              spool={spool}
              remaining={r}
              pct={p}
              isSelected={selectedIds?.has(spool.id)}
              onToggleSelected={onToggleSelected ? () => onToggleSelected(spool.id) : undefined}
              onEdit={() => onEdit(spool)}
              onCopy={onCopy ? () => onCopy(spool) : undefined}
              onRestore={() => {}}
              onArchive={() => onArchive(spool.id)}
              onDelete={() => onDelete(spool.id)}
              onPrintLabel={onPrintLabel ? () => onPrintLabel(spool.id) : undefined}
              onResetConsumedCounter={onResetConsumedCounter ? () => onResetConsumedCounter(spool.id) : undefined}
              visibleColumns={visibleColumns}
              assignmentMap={assignmentMap}
              catalogMap={catalogMap}
              locationReadingsMap={locationReadingsMap}
              currencySymbol={currencySymbol}
              dateFormat={dateFormat}
              t={t}
              onSyncWeight={onSyncWeight}
              colorizeLocationSensors={colorizeLocationSensors}
              locationSensorAboveColor={locationSensorAboveColor}
              locationSensorBelowColor={locationSensorBelowColor}
              locationSensorOptimalColor={locationSensorOptimalColor}
              renderCell={renderCell}
            />
          );
        })}
    </>
  );
}

/* Empty state matching SpoolBuddy's design */
export function EmptyFilterState({
  hasFilters,
  onAddSpool,
  t,
}: {
  hasFilters: boolean;
  onAddSpool: () => void;
  t: (key: string) => string;
}) {
  return (
    <div className="flex flex-col items-center justify-center py-16 px-4">
      <div className="relative mb-6">
        <div className="absolute inset-0 -m-4 bg-bambu-green/5 rounded-full blur-2xl" />
        <div className="relative flex items-center justify-center w-24 h-24 rounded-2xl bg-gradient-to-br from-bambu-dark-secondary to-bambu-dark-tertiary border border-bambu-dark-tertiary shadow-lg">
          <div className="absolute -top-1 -right-1 w-3 h-3 rounded-full bg-bambu-green/30" />
          <div className="absolute -bottom-2 -left-2 w-2 h-2 rounded-full bg-bambu-green/20" />
          {hasFilters ? (
            <Search className="w-10 h-10 text-bambu-gray/40" strokeWidth={1.5} />
          ) : (
            <div className="relative">
              <div className="w-14 h-14 rounded-full border-4 border-bambu-gray/20 flex items-center justify-center">
                <div className="w-6 h-6 rounded-full bg-bambu-gray/10 border-2 border-bambu-gray/20" />
              </div>
              <div className="absolute -bottom-1 -right-1 w-6 h-6 rounded-full bg-bambu-green flex items-center justify-center shadow-md">
                <span className="text-white text-lg font-bold leading-none">+</span>
              </div>
            </div>
          )}
        </div>
      </div>
      <h3 className="text-lg font-semibold text-white mb-2 text-center">
        {hasFilters ? t('inventory.noSpoolsMatch') : t('inventory.noSpools').split('.')[0]}
      </h3>
      <p className="text-sm text-bambu-gray text-center max-w-sm mb-6">
        {hasFilters ? t('inventory.noSpoolsMatchDesc') : t('inventory.noSpools')}
      </p>
      {!hasFilters && (
        <Button onClick={onAddSpool}>
          <Package className="w-4 h-4" />
          {t('inventory.addSpool')}
        </Button>
      )}
    </div>
  );
}
