import { describe, expect, it } from 'vitest';
import type { TFunction } from 'i18next';
import { currentStep, isSlowStep, statusLabel } from '../../utils/printSteps';
import en from '../../i18n/locales/en';
import { bedTypeLabel, normalizeBedType, platesDiffer, slicerBedType } from '../../utils/bedType';

const t = ((key: string, options?: { defaultValue?: string } | string) => {
  const value = key.split('.').reduce<unknown>((node, part) => (node as Record<string, unknown> | undefined)?.[part], en);
  return typeof value === 'string' ? value : typeof options === 'string' ? options : (options?.defaultValue ?? key);
}) as unknown as TFunction;

describe('currentStep', () => {
  it('prefers the step the backend names', () => {
    expect(currentStep({ state: 'RUNNING', step: 'heating_bed', stg_cur: 255, stg_cur_name: 'Heating heatbed' })).toBe('heating_bed');
  });

  it('derives it from an older backend or the overlay feed', () => {
    expect(currentStep({ state: 'RUNNING', stg_cur: 74, stg_cur_name: 'x' })).toBe('74');
    expect(currentStep({ state: 'PAUSE', stg_cur: 0, stg_cur_name: 'Printing' })).toBe('paused');
    expect(currentStep({ state: 'RUNNING', stg_cur: 255, stg_cur_name: 'Heating nozzle' })).toBe('heating_nozzle');
    expect(currentStep({ state: 'IDLE', stg_cur: 0, stg_cur_name: null })).toBeNull();
  });
});

describe('statusLabel', () => {
  it('names steps, states and anything unknown', () => {
    expect(statusLabel({ state: 'RUNNING', step: '11' }, t)).toBe('Identifying build plate type');
    expect(statusLabel({ state: 'FINISH' }, t)).toBe('Finished');
    expect(statusLabel({ state: 'IDLE' }, t)).toBe('Idle');
    expect(statusLabel({ state: null }, t)).toBe('Idle');
    expect(statusLabel({ state: 'SLICING' }, t)).toBe('Slicing');
    expect(statusLabel({ state: 'RUNNING', stg_cur: 90, stg_cur_name: 'Something new' }, t)).toBe('Something new');
  });

  it('has a text for every stage from 0 to 77', () => {
    const stages = en.printSteps.stage as Record<string, string>;
    for (let stage = 0; stage <= 77; stage += 1) expect(stages[String(stage)], String(stage)).toBeTruthy();
  });
});

describe('isSlowStep', () => {
  it('only flags steps that have a usual length', () => {
    expect(isSlowStep('1', 21 * 60)).toBe(true);
    expect(isSlowStep('1', 5 * 60)).toBe(false);
    expect(isSlowStep('49', 45 * 60)).toBe(false);
    expect(isSlowStep('0', 99_999)).toBe(false);
    expect(isSlowStep('paused', 99_999)).toBe(false);
    expect(isSlowStep('6', 99_999)).toBe(false);
  });
});

describe('bed types', () => {
  it('reads both slicer spellings as one plate', () => {
    expect(normalizeBedType('Supertack Plate')).toBe('Cool Plate (SuperTack)');
    expect(platesDiffer('Supertack Plate', 'Cool Plate (SuperTack)')).toBe(false);
    expect(platesDiffer('Textured PEI Plate', 'Cool Plate')).toBe(true);
    expect(platesDiffer(null, 'Cool Plate')).toBe(false);
    expect(platesDiffer('Default Plate', 'Cool Plate')).toBe(false);
    expect(bedTypeLabel('Glass', t)).toBe('Glass');
  });

  it('uses the names the slicer knows', () => {
    expect(slicerBedType('Smooth PEI Plate')).toBe('High Temp Plate');
    expect(slicerBedType('Cool Plate (SuperTack)')).toBe('Supertack Plate');
    expect(slicerBedType('Textured PEI Plate')).toBe('Textured PEI Plate');
    expect(platesDiffer('Smooth PEI Plate', 'High Temp Plate')).toBe(false);
  });
});
