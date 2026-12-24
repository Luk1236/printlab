import type { InventorySpool } from '../../api/client';
import { formatDateInput, parseUTCDate, type DateFormat } from '../../utils/date';

// "55°C · 8h" for the last drying (#2863); empty when neither is known, which
// is the case for a date set by hand or a run PrintLab did not start or watch.
export function formatLastDriedDetails(spool: InventorySpool): string {
  const parts: string[] = [];
  if (spool.last_dried_temp != null) parts.push(`${spool.last_dried_temp}°C`);
  if (spool.last_dried_hours != null) parts.push(`${Number(spool.last_dried_hours.toFixed(1))}h`);
  return parts.join(' · ');
}

export function formatInventoryDate(dateStr: string | null, dateFormat: DateFormat = 'system'): string {
  if (!dateStr) return '-';
  const date = parseUTCDate(dateStr);
  if (!date) return '-';
  return formatDateInput(date, dateFormat);
}
