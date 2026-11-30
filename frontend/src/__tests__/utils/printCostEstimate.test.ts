import { describe, expect, it } from 'vitest';
import { estimatePrintCost, formatCostEstimate } from '../../utils/printCostEstimate';

describe('estimatePrintCost', () => {
  it('calculates combined material and energy costs', () => {
    const res = estimatePrintCost({
      filamentGrams: 100,
      printTimeSeconds: 7200,
      costPerKg: 20,
      energyCostPerKwh: 0.35,
      printerWatts: 100,
    });
    expect(res).not.toBeNull();
    expect(res!.materialCost).toBeCloseTo(2.0, 4);
    expect(res!.energyCost).toBeCloseTo(0.07, 4);
    expect(res!.totalCost).toBeCloseTo(2.07, 4);
    expect(formatCostEstimate(res!.totalCost, '€')).toBe('~€2.07');
  });

  it('handles material-only or energy-only estimates cleanly', () => {
    const matOnly = estimatePrintCost({ filamentGrams: 50, costPerKg: 24, printTimeSeconds: null });
    expect(matOnly?.materialCost).toBeCloseTo(1.2, 4);
    expect(matOnly?.energyCost).toBe(0);

    const energyOnly = estimatePrintCost({ printTimeSeconds: 3600, energyCostPerKwh: 0.4, printerWatts: 120 });
    expect(energyOnly?.materialCost).toBe(0);
    expect(energyOnly?.energyCost).toBeCloseTo(0.048, 4);
  });

  it('returns null when neither material nor energy yields positive cost', () => {
    expect(estimatePrintCost({ filamentGrams: 0, printTimeSeconds: 0, costPerKg: 20 })).toBeNull();
    expect(estimatePrintCost({ filamentGrams: 100, costPerKg: 0, energyCostPerKwh: 0 })).toBeNull();
  });
});
