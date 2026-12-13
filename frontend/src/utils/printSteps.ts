import type { TFunction } from 'i18next';

/**
 * Schritte des Druckers in der Sprache der Oberfläche.
 *
 * Ein Schritt ist die Phasennummer des Druckers als Text oder einer der Namen, die PrintLab selbst ableitet
 * (backend/app/services/print_steps.py). Die Texte stehen unter `printSteps.stage`.
 */

const HIGHEST_STAGE = 77;

const DERIVED: Record<string, string> = {
  'Heating heatbed': 'heating_bed',
  'Heating nozzle': 'heating_nozzle',
  Preparing: 'preparing',
};

/** Phasen, in denen der Drucker steht und auf jemanden wartet. */
const PAUSE_STEPS = new Set([
  'paused', '5', '6', '16', '17', '20', '21', '23', '26', '27', '28', '30', '32', '33', '34', '35',
]);

/** Ab wann ein Schritt auffällig lange dauert (Minuten). Großzügig gewählt, es ist nur ein Hinweis. */
const SLOW_AFTER_DEFAULT = 20;
const SLOW_AFTER: Record<string, number> = {
  '2': 30, '50': 30, '54': 30, heating_bed: 30,
  // Druckraum heizen, kühlen, ausgleichen und Luft reinigen dauert je nach Material lange.
  '29': 60, '49': 60, '63': 60, '66': 60,
};

export interface StepStatus {
  state?: string | null;
  stg_cur?: number | null;
  stg_cur_name?: string | null;
  step?: string | null;
}

export function isPauseStep(step: string | null | undefined): boolean {
  return !!step && PAUSE_STEPS.has(step);
}

/** Der laufende Schritt, auch wenn das Backend (älter oder Overlay) nur Nummer oder Namen liefert. */
export function currentStep(status: StepStatus): string | null {
  if (status.step) return status.step;
  if (!status.stg_cur_name) return null;
  const stage = status.stg_cur;
  if (stage != null && stage >= 0 && stage <= HIGHEST_STAGE) {
    // Phase 0 („Drucken“) bleibt bei mehreren Modellen auch in der Pause stehen.
    return stage === 0 && status.state === 'PAUSE' ? 'paused' : String(stage);
  }
  return DERIVED[status.stg_cur_name] ?? null;
}

export function stepLabel(step: string, t: TFunction): string {
  return t(`printSteps.stage.${step}`, { defaultValue: step });
}

/** Was der Drucker gerade macht, als eine Zeile. */
export function statusLabel(status: StepStatus, t: TFunction): string {
  const step = currentStep(status);
  if (step) return stepLabel(step, t);
  if (status.stg_cur_name) return status.stg_cur_name;
  switch (status.state) {
    case 'RUNNING': return t('printSteps.stage.0');
    case 'PREPARE': return t('printSteps.stage.preparing');
    case 'PAUSE': return t('printSteps.stage.paused');
    case 'FINISH': return t('printSteps.state.finished');
    case 'FAILED': return t('printSteps.state.failed');
    case 'IDLE':
    case null:
    case undefined:
    case '':
      return t('printSteps.state.idle');
    default:
      return status.state.charAt(0) + status.state.slice(1).toLowerCase();
  }
}

/** Warten (Pause) und Drucken dürfen beliebig dauern; alles andere hat eine übliche Obergrenze. */
export function isSlowStep(step: string | null | undefined, seconds: number): boolean {
  if (!step || step === '0' || isPauseStep(step)) return false;
  return seconds > (SLOW_AFTER[step] ?? SLOW_AFTER_DEFAULT) * 60;
}
