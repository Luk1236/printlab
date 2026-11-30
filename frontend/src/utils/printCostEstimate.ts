export const DEFAULT_PRINTER_WATTS = 120;

export interface PrintCostEstimate {
  materialCost: number;
  energyCost: number;
  totalCost: number;
}

/**
 * Estimates combined material + electricity print cost from filament grams,
 * print duration, and global printer tariff settings.
 */
export function estimatePrintCost(input: {
  filamentGrams?: number | null;
  printTimeSeconds?: number | null;
  costPerKg?: number | null;
  energyCostPerKwh?: number | null;
  printerWatts?: number;
}): PrintCostEstimate | null {
  const grams = Number(input.filamentGrams ?? 0);
  const seconds = Number(input.printTimeSeconds ?? 0);
  const costPerKg = Number(input.costPerKg ?? 0);
  const kwhRate = Number(input.energyCostPerKwh ?? 0);
  const watts = input.printerWatts ?? DEFAULT_PRINTER_WATTS;

  const materialCost = grams > 0 && costPerKg > 0 ? (grams / 1000) * costPerKg : 0;
  const energyCost = seconds > 0 && kwhRate > 0 ? (seconds / 3600) * (watts / 1000) * kwhRate : 0;
  const totalCost = materialCost + energyCost;

  if (!Number.isFinite(totalCost) || totalCost <= 0) {
    return null;
  }

  return {
    materialCost,
    energyCost,
    totalCost,
  };
}

export function formatCostEstimate(amount: number, currencySymbol: string): string {
  return `~${currencySymbol}${amount.toFixed(2)}`;
}
