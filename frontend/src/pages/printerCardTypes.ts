import type {
  InventorySpool,
  LinkedSpoolInfo,
  Printer,
  SpoolAssignment,
} from '../api/client';
import type { AiDetection } from '../utils/aiDetection';
import type { CameraViewMode } from '../utils/camera';
import type { DryingPreset } from '../utils/dryingPresets';
import type {
  PrinterMaintenanceInfo,
  SpoolmanSlotAssignmentRow,
  ViewMode,
} from './printerCardHelpers';

export interface PrinterCardProps {
  printer: Printer;
  hideIfDisconnected?: boolean;
  maintenanceInfo?: PrinterMaintenanceInfo;
  viewMode?: ViewMode;
  cardSize?: number;
  amsThresholds?: {
    humidityGood: number;
    humidityFair: number;
    tempGood: number;
    tempFair: number;
  };
  spoolmanEnabled?: boolean;
  hasUnlinkedSpools?: boolean;
  linkedSpools?: Record<string, LinkedSpoolInfo>;
  spoolmanUrl?: string | null;
  spoolmanSyncMode?: string | null;
  spoolAssignments?: SpoolAssignment[];
  onGetAssignment?: (printerId: number, amsId: number, trayId: number) => SpoolAssignment | undefined;
  onUnassignSpool?: (printerId: number, amsId: number, trayId: number) => void;
  spoolmanSpools?: InventorySpool[];
  spoolmanSlotAssignments?: SpoolmanSlotAssignmentRow[];
  spoolmanLoading?: boolean;
  onUnassignSpoolmanSpool?: (spoolmanSpoolId: number) => void;
  timeFormat?: 'system' | '12h' | '24h';
  cameraViewMode?: CameraViewMode;
  onOpenEmbeddedCamera?: (printerId: number, printerName: string) => void;
  onSelectCameraViewMode?: (mode: CameraViewMode) => void;
  checkPrinterFirmware?: boolean;
  dryingPresets?: Record<string, DryingPreset>;
  requirePlateClear?: boolean;
  selectionMode?: boolean;
  isSelected?: boolean;
  onToggleSelect?: (id: number) => void;
  onOpenCompactCard?: (id: number) => void;
  nozzleTempPresets?: readonly [number, number, number];
  bedTempPresets?: readonly [number, number, number];
  chamberTempPresets?: readonly [number, number, number];
  fanSpeedPresets?: readonly [number, number, number];
  aiDetectionEnabled?: boolean;
  aiDetection?: AiDetection;
  aiLastError?: string | null;
}
