import type { PrintQueueItem, PrinterStatus } from '../api/client';
import type { LoadedFilament } from '../hooks/useFilamentMapping';
import type { PlateMetadata } from '../types/plates';
import { formatSlotLabel, getEmptySlotKind } from './amsHelpers';
import { getColorName } from './colors';

export type QueueFilamentDisplay = {
  slotId: number;
  type: string;
  color: string;
  colorName: string;
  slotLabel?: string;
  spoolName?: string;
  extraColors?: string;
  effectType?: string;
  subtype?: string;
  /** The stored mapping names a slot the printer reports as empty. */
  emptySlot?: boolean;
};

/**
 * Slot label for a mapped tray the printer positively reports as empty.
 *
 * The scheduler dispatches a stored mapping as-is, so a spool unloaded after
 * queueing leaves the job pointed at an empty slot. Returns undefined when the
 * status doesn't describe that slot (offline, still loading, unit removed) or
 * when the slot may still hold an unconfigured spool (a non-RFID spool has no
 * tray_type either, #2527), so the card only warns on a positive finding.
 */
export function emptyMappedSlotLabel(status: PrinterStatus | undefined, trayId: number): string | undefined {
  // The external holder reports no presence signal (the status route sends
  // vt_tray without state / exists), so its emptiness can't be confirmed.
  if (!status?.connected || trayId >= 254) return undefined;
  const isHt = trayId >= 128;
  const amsId = isHt ? trayId : Math.floor(trayId / 4);
  const slot = isHt ? 0 : trayId % 4;
  const unit = status.ams?.find((ams) => ams.id === amsId);
  const tray = isHt ? unit?.tray[0] : unit?.tray.find((candidate) => candidate.id === slot);
  if (getEmptySlotKind(tray) !== 'physical') return undefined;
  return formatSlotLabel(amsId, slot, isHt, false);
}

export function queueFilamentLabel(filament: QueueFilamentDisplay): string {
  return filament.slotLabel
    ? [
        filament.slotLabel,
        filament.spoolName || filament.type,
        filament.colorName,
      ].filter(Boolean).join(' · ')
    : filament.colorName;
}

/**
 * Resolve the filament colours a queued job is actually configured to use.
 *
 * Plate metadata is the source of truth for which 3MF slots the selected plate
 * consumes. A queue-level override replaces only its matching slot, so a
 * multi-colour job can mix original 3MF colours and user-selected overrides
 * without losing either (#3132).
 */
export function resolveQueueFilaments(
  item: PrintQueueItem,
  plates: PlateMetadata[],
  loadedFilaments: LoadedFilament[] = [],
  status?: PrinterStatus,
  emptyLabel = 'Empty',
): QueueFilamentDisplay[] {
  // A stored AMS mapping names the physical tray that will actually feed a 3MF
  // slot. Once its live tray data is available, that is more specific than
  // either the queue override or the original slice. When the printer reports
  // that tray as empty, keep the intended colour but say the slot is empty.
  const resolveSlot = (planned: QueueFilamentDisplay): QueueFilamentDisplay => {
    const slotId = planned.slotId;
    const mappedTrayId = slotId > 0 ? item.ams_mapping?.[slotId - 1] : undefined;
    if (mappedTrayId == null || mappedTrayId < 0) return planned;
    const loaded = loadedFilaments.find((filament) => filament.globalTrayId === mappedTrayId);
    if (loaded) {
      return {
        slotId,
        type: loaded.type,
        color: loaded.color,
        colorName: loaded.colorName,
        slotLabel: loaded.label,
        spoolName: loaded.spoolName,
        extraColors: loaded.extraColors,
        effectType: loaded.effectType,
        subtype: loaded.spoolSubtype,
      };
    }
    const emptySlotLabel = emptyMappedSlotLabel(status, mappedTrayId);
    if (emptySlotLabel) {
      return { ...planned, slotLabel: emptySlotLabel, spoolName: emptyLabel, emptySlot: true };
    }
    return planned;
  };

  const selectedPlate =
    item.plate_id != null
      ? plates.find((plate) => plate.index === item.plate_id)
      : plates[0];

  if (selectedPlate) {
    const overrides = new Map(
      (item.filament_overrides ?? []).map((override) => [override.slot_id, override]),
    );

    return selectedPlate.filaments
      .filter((filament) => filament.used_in_plate !== false && filament.used_grams > 0)
      .map((filament) => {
        const override = overrides.get(filament.slot_id);
        const color = override?.color ?? filament.color;
        const type = override?.type ?? filament.type;

        return resolveSlot({
          slotId: filament.slot_id,
          type,
          color,
          colorName: override?.color_name?.trim() || getColorName(color, type),
        });
      });
  }

  // The queue row can render before plate metadata arrives (or an old source
  // may no longer expose it). Prefer a resolved physical tray when possible,
  // then explicit queue overrides because they describe the user's intention.
  if (item.filament_overrides?.length) {
    return item.filament_overrides.map((override) =>
      resolveSlot({
        slotId: override.slot_id,
        type: override.type,
        color: override.color,
        colorName:
          override.color_name?.trim() ||
          getColorName(override.color, override.type),
      }),
    );
  }

  // Last-resort compatibility fallback for older/simpler queue responses.
  if (item.filament_color) {
    return [
      resolveSlot({
        slotId: 1,
        type: item.filament_type ?? '',
        color: item.filament_color,
        colorName: getColorName(item.filament_color, item.filament_type),
      }),
    ];
  }

  return [];
}

export function formatWeight(g: number, useKg = false): string {
  if (useKg && g >= 1000) return `${(g / 1000).toFixed(1)}kg`;
  return `${Math.round(g)}g`;
}
