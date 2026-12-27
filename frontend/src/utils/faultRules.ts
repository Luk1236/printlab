import type { HMSError } from '../api/client';

/** Knöpfe aus Bambus Katalog, die einen angehaltenen Druck weiterlaufen lassen. */
const CONTINUES = new Set([
  'RESUME_PRINTING', 'RESUME_PRINTING_DEFECTS', 'RESUME_PRINTING_PROBELM_SOLVED', 'PROBLEM_SOLVED_RESUME',
  'FILAMENT_LOAD_RESUME', 'PROCEED', 'IGNORE_RESUME', 'IGNORE_NO_REMINDER_NEXT_TIME', 'DBL_CHECK_RESUME',
  'CONTINUE', 'RETRY_PROBLEM_SOLVED', 'RETRY_FILAMENT_EXTRUDED', 'FILAMENT_EXTRUDED', 'DBL_CHECK_RETRY', 'DBL_CHECK_DONE',
]);

/** Knöpfe, die in Bambu Studio nur dort etwas öffnen: PrintLab hat dafür kein Ziel und schickt dem Drucker nichts. */
const WITHOUT_EFFECT = new Set(['CHECK_ASSISTANT', 'JUMP_TO_LIVEVIEW', 'LOAD_VIRTUAL_TRAY']);

/** Knöpfe, die nur das Fenster schließen. */
export const CLOSE_ONLY = new Set(['CANCLE', 'DBL_CHECK_CANCEL', 'REMOVE_CLOSE_BTN', 'OK_JUMP_RACK']);

const ACTIVE_STATES = new Set(['RUNNING', 'PAUSE', 'PREPARE', 'SLICING']);

/** Gleiche Regel wie hms_fault_counts im Backend, das danach benachrichtigt. */
export function faultCounts(error: HMSError): boolean {
  if (!(error.severity >= 1)) return false;
  if ((error.actions?.length ?? 0) > 0) return true;
  const isHmsNotice = error.full_code?.length === 16 && error.severity === 3;
  return !!error.description && !isHmsNotice;
}

const isSevere = (error: HMSError) => error.severity === 1 || error.severity === 2;

/** Ob die Störung sichtbar sein muss: Bei angehaltenem Druck auch dann, wenn Bambu keinen Text dazu veröffentlicht. */
export function faultNeedsAttention(error: HMSError, state: string | null | undefined): boolean {
  return faultCounts(error) || (state === 'PAUSE' && isSevere(error));
}

/**
 * Störungen, für die sich das Fenster von selbst öffnet: alles, was der Drucker selbst als Fenster zeigt
 * (`print_error`, 8 Stellen), dazu schwere Störungen, die den Druck anhalten oder abbrechen.
 */
export function faultsToPrompt(errors: HMSError[], state: string | null | undefined): HMSError[] {
  return errors.filter((error) => {
    if (error.auto_ignored || !faultNeedsAttention(error, state)) return false;
    if (error.full_code?.length === 8) return true;
    return error.severity === 1 || (error.severity === 2 && (state === 'PAUSE' || state === 'FAILED'));
  });
}

export interface FaultChoices {
  /** Knöpfe aus Bambus Katalog, die in PrintLab etwas bewirken. */
  catalogue: string[];
  /** „Ignorieren und weiterdrucken“, wenn der Katalog keinen Weg nach vorn anbietet. */
  ignore: boolean;
  /** „Druck abbrechen“, wenn der Katalog es nicht anbietet. */
  stop: boolean;
  /** Meldung am Drucker schließen, wenn kein Druck mehr läuft. */
  dismiss: boolean;
  /** Eine schwere Störung hat den Druck beendet oder sperrt ihn: Ignorieren ist nicht möglich. */
  blocked: boolean;
}

export function faultChoices(error: HMSError, errors: HMSError[], state: string | null | undefined): FaultChoices {
  const catalogue = (error.actions ?? []).filter((action) => !WITHOUT_EFFECT.has(action));
  const active = ACTIVE_STATES.has(state ?? '');
  // „Weiter“ gilt für den ganzen Druck, also sperrt es auch eine zweite, schwere Störung.
  const blocked = errors.some((other) => other.severity === 1);
  return {
    catalogue,
    ignore: state === 'PAUSE' && !blocked && !catalogue.some((action) => CONTINUES.has(action)),
    stop: active && !catalogue.includes('STOP_PRINTING'),
    dismiss: !!state && !active && error.full_code?.length === 8 && !catalogue.includes('OK_BUTTON'),
    blocked: blocked && error.severity === 1,
  };
}
