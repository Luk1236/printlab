import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CalibrationResultDialog } from './CalibrationResultDialog';
import { PENDING_CALIBRATION_KEY, sliceCalibrationApi } from './sliceCalibration';

const LATER_KEY = 'printlab-calibration-later';

function readLater(): number[] {
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem(LATER_KEY) ?? '[]');
    return Array.isArray(stored) ? stored.filter((id): id is number => typeof id === 'number') : [];
  } catch {
    return [];
  }
}

/** Öffnet das Eingabefenster von selbst, sobald einer der vier Testdrucke fertig ist. */
export function CalibrationPrompt() {
  const queryClient = useQueryClient();
  // „Später“ gilt bis zum Schließen des Tabs, danach fragt PrintLab wieder.
  const [later, setLater] = useState(readLater);
  const { data } = useQuery({
    queryKey: PENDING_CALIBRATION_KEY,
    queryFn: sliceCalibrationApi.pending,
    refetchInterval: 60_000,
    retry: false,
  });
  const print = Array.isArray(data) ? data.find((item) => !later.includes(item.archive_id)) : undefined;
  if (!print) return null;

  const hide = () => {
    const next = [...later, print.archive_id];
    setLater(next);
    try {
      sessionStorage.setItem(LATER_KEY, JSON.stringify(next));
    } catch {
      // Ohne Speicher bleibt es bei dieser Ansicht.
    }
  };
  const dismiss = () => {
    hide();
    sliceCalibrationApi
      .dismiss(print.archive_id)
      .catch(() => {})
      .finally(() => queryClient.invalidateQueries({ queryKey: PENDING_CALIBRATION_KEY }));
  };
  return <CalibrationResultDialog key={print.archive_id} test={print.test} print={print} onClose={hide} onDismiss={dismiss} />;
}
