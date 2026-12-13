import type { HMSError } from '../../api/client';

/** `print_error`-Codes für „Platte passt nicht zur G-Code-Datei“ (gleich wie services/plate_type.py). */
const PLATE_MISMATCH_CODES = new Set(['03008011', '05008051']);

export function isPlateMismatch(error: HMSError): boolean {
  if (error.full_code) return PLATE_MISMATCH_CODES.has(error.full_code.toUpperCase());
  // Ältere Backends liefern nur attr/code; bei einem print_error ist attr der ganze Code.
  return PLATE_MISMATCH_CODES.has((error.attr >>> 0).toString(16).padStart(8, '0').toUpperCase());
}
