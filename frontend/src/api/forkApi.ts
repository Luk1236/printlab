/**
 * API-Funktionen der PrintLab-Erweiterungen (Fernzugriff, Angebote, Zustand des Geräts, Meldewege, Sicherungen,
 * Kamera-Einmessung, Checkliste). Aus `client.ts` ausgelagert, damit diese Datei nicht weiter wächst
 * (siehe backend/tests/unit/test_file_size_budget.py). `client.ts` reicht die Hilfen von dort herein und bindet das
 * Ergebnis in `api` ein; die Typen werden von dort weiter ausgegeben.
 */
import type { AutoSliceStart, SliceRequest } from './types_slicer';

export interface RemoteAccessStatus {
  supported: boolean;
  installed: boolean;
  managed: boolean;
  daemon_running: boolean;
  state: 'off' | 'stopped' | 'login' | 'connected';
  login_url: string | null;
  ips: string[];
  dns_name: string;
  serving: boolean;
  enabled: boolean;
  slicer: boolean;
  https: boolean;
  https_url: string;
  error: string | null;
  auth_enabled: boolean;
}

export interface CompanyProfile {
  name: string;
  address: string;
  tax_id: string;
  email: string;
  phone: string;
  iban: string;
  bic: string;
  footer: string;
  vat_percent: number;
  vat_note: string;
  valid_days: number;
  number_prefix: string;
  number_format: string;
  invoice_prefix: string;
  invoice_format: string;
  payment_days: number;
  has_logo: boolean;
}

export interface CrashReport {
  detected_at: string;
  is_system_reboot: boolean;
  is_service_crash: boolean;
  previous_boot_id: string | null;
  current_boot_id: string | null;
  last_heartbeat: number;
  cause: string;
  title: string;
  explanation: string;
  recommendations: string[];
  throttled_flags: string[];
  recent_logs: string[];
  dismissed: boolean;
}

/** Woraus sich ein Auftrag für eine andere Druckplatte neu slicen lässt (services/plate_type.py). */
export interface SpoolSlotRef {
  ams_id: number;
  tray_id: number;
}

export interface SpoolBackupSlot extends SpoolSlotRef {
  material: string;
  preset: string | null;
  name: string;
  color: string | null;
  has_chip: boolean;
}

export interface SpoolBackupLink {
  primary: SpoolSlotRef;
  backup: SpoolSlotRef;
  /** `printer`: der Drucker verwaltet sie selbst. `matched`: PrintLab hat die Fachdaten angeglichen. */
  kind: 'printer' | 'matched';
  active: boolean;
  /** Angaben des Ersatzfachs vor dem Angleichen. */
  original?: { name: string; color: string | null };
}

export interface SpoolBackupOverview {
  free_choice: boolean;
  links: SpoolBackupLink[];
  slots: SpoolBackupSlot[];
}

export interface FaultAutoIgnoreStatus {
  groups: { key: string; enabled: boolean; risky: boolean }[];
  history: { at: string; code: string; description: string | null }[];
}

/** Ergebnis der Abnahme am eigenen Drucker; `null` heißt: dort noch nicht bestätigt. */
export interface AcceptanceFeature {
  key: string;
  result: 'ok' | 'failed' | null;
  note?: string;
  at?: string;
  version?: string;
}

export interface ExternalBackupStatus {
  target: string | null;
  /** `env`: fest in printlab.env eingetragen, hier nicht änderbar. */
  source: 'env' | 'app' | null;
  reachable: boolean;
  drives: { path: string; free_bytes: number; total_bytes: number }[];
  last: { ok: boolean; detail: string; at: string } | null;
}

/** Eigene Druckplatte, auch ein Nachbau; `base` ist die Platte von Bambu, für die der Slicer rechnet. */
export interface BuildPlateValues {
  name: string;
  base: string;
  bed_temp: number | null;
  /** Leer heißt: alle. */
  materials: string[];
  /** Fehlergruppen, die PrintLab übergeht, solange die Platte eingelegt ist. */
  ignore: string[];
}

export interface BuildPlate extends BuildPlateValues {
  id: string;
}

export interface BuildPlateOverview {
  plates: BuildPlate[];
  /** Drucker-id → id der eingelegten eigenen Platte. */
  loaded: Record<string, string>;
}

export interface PlateReslice {
  name: string | null;
  sliced_for: string | null;
  loaded_bed_type: string | null;
  is_active_print: boolean;
  /** direct: gleiche Einstellungen, nur andere Platte. dialog: Slice-Fenster öffnen. none: keine Modelldatei da. */
  mode: 'direct' | 'dialog' | 'none';
  source: { kind: 'libraryFile' | 'archive'; id: number; filename: string } | null;
  request: SliceRequest | null;
}

export interface PlateResliceTarget {
  archiveId?: number;
  libraryFileId?: number;
  plateId?: number | null;
}

export interface PrintStepEntry {
  step: string;
  started_at: number;
  seconds: number;
}

export interface PrintStepHistory {
  name: string | null;
  started_at: number | null;
  ended_at: number | null;
  current: { step: string; started_at: number } | null;
  steps: PrintStepEntry[];
  totals: Array<{ step: string; count: number; seconds: number }>;
}

export interface PiHealthWarning {
  level: 'warn' | 'crit';
  code: string;
  text: string;
  params: Record<string, number>;
}

export interface PiHealth {
  cpu_temp_c: number | null;
  throttled: { value: number; flags: string[] } | null;
  disk: { total: number; free: number } | null;
  storage: { device: string; kind: 'sd' | 'usb' | 'nvme' | 'other' } | null;
  memory: { total: number; available: number; swap_total: number; swap_free: number } | null;
  uptime_seconds: number | null;
  backup: { path: string; age_days: number } | null;
  external_backup: { ok: boolean; detail: string; at: string } | null;
  warnings: PiHealthWarning[];
  crash_report?: CrashReport | null;
}

export interface AlertChannelsStatus {
  telegram: boolean;
  telegram_chat: string;
  ntfy: boolean;
  ntfy_host: string;
}

export interface DatabaseStatus {
  supported: boolean;
  dialect: string;
  path: string | null;
  size_bytes: number | null;
}

export interface DatabaseMaintenanceResult {
  ok: boolean;
  action: 'check' | 'vacuum';
  detail: string[];
  size_bytes: number | null;
  saved_bytes: number;
}

export interface PushStatus {
  subscriptions: number;
  configured: boolean;
  last_success_at: string | null;
}

export interface GlobalSearchHit {
  kind: 'printer' | 'archive' | 'library' | 'queue';
  id: number;
  title: string;
  subtitle: string;
}

export interface GlobalSearchResult {
  query: string;
  results: GlobalSearchHit[];
}

export interface FactoryResetPreview {
  supported: boolean;
  data_dir: string;
  items: string[];
  kept: string[];
  pending: boolean;
}

export interface FactoryResetArchive {
  name: string;
  modified: string;
  has_database: boolean;
  backup: string | null;
}

export interface FactoryResetResult {
  ok: boolean;
  backup: string;
  moved_to: string | null;
  message: string;
}

export interface SetupStatus {
  items: { id: string; level: 'required' | 'recommended' | 'optional'; done: boolean | null }[];
  done: number;
  total: number;
  required_open: number;
}

export interface AutoSetupItem {
  id: 'guard' | 'assistant' | 'remote';
  state: 'done' | 'todo' | 'changed' | 'needs_user' | 'manual' | 'failed';
  detail: string;
}

export interface AutoSetupPlan {
  items: AutoSetupItem[];
  todo: number;
}

export interface AutoSetupResult {
  items: AutoSetupItem[];
  changed: number;
}

export interface UpdateBackup {
  name: string;
  created: string;
  files: string[];
  size_bytes: number;
}

export interface UpdateBackups {
  backups: UpdateBackup[];
  restore_pending: string | null;
  restored: { name: string; restored: string[]; at: string } | null;
  can_restore: boolean;
}

export interface PlateTuningAnalysis {
  empty: { name: string; score: number }[];
  occupied: { name: string; score: number }[];
  suggestion: {
    threshold: number;
    min_confidence: number;
    separable: boolean;
    quality: 'good' | 'ok' | 'weak' | 'overlap';
    missed_objects: number;
    false_alarms: number;
    empty_max: number;
    occupied_min: number;
    message: string;
  };
}

export interface QuoteItem {
  description: string;
  quantity: number;
  unit_price: number;
  amount: number;
}

export interface QuoteActualsLine {
  archive_id: number;
  filename: string;
  status: string;
  grams: number;
  minutes: number;
  material: number;
  energy: number;
  estimated: boolean;
}

export interface QuoteActuals {
  quote_id: string;
  currency: string;
  linked: number;
  lines: QuoteActualsLine[];
  grams: number;
  minutes: number;
  material: number;
  energy: number;
  labor: number;
  labor_measured: boolean;
  work_minutes: number | null;
  actual_cost: number;
  quoted_cost: number;
  deviation: number;
  revenue: number;
  profit: number;
  missing_ids: number[];
}

export interface AssistantConfig {
  enabled: boolean;
  base_url: string;
  model: string;
  timeout_seconds: number;
  max_tokens: number;
}

export interface AssistantStatus {
  config: AssistantConfig;
  server: { reachable: boolean; models: string[]; model_present: boolean; error: string };
}

export interface AssistantAction {
  type: 'set_priority' | 'set_due_date';
  item_id: number;
  label: string;
  priority?: number;
  due_at?: string | null;
}

export interface AssistantAnswer {
  reply: string;
  actions: AssistantAction[];
  rejected: number;
  seconds: number;
}

/** Vorschlag des KI-Slice-Beraters für eine Einstellung (services/slice_advisor.py). */
export interface SliceAdviceSetting {
  key: string;
  label: string;
  current: string | null;
  /** Wert in der Form, die das Einstellungs-Panel bearbeitet (Prozent ohne Zeichen, Schalter als boolean). */
  value: string | boolean;
  /** Derselbe Wert, wie ihn das Prozess-Profil speichert („40%“, „1“). */
  serialized: string;
  reason: string;
}

/** Rückfrage des Beraters, wenn der Text etwas Wichtiges offen lässt. */
export interface SliceAdviceQuestion {
  id: string;
  text: string;
  options: { id: string; label: string }[];
}

export interface SliceAdvice {
  ai: 'used' | 'off' | 'busy' | 'failed' | 'reused';
  /** Einordnung des Modells; bei Rückfragen unverändert zurückschicken, dann wird das Modell nicht erneut gefragt. */
  model_traits: Record<string, unknown> | null;
  traits: { code: string; label: string }[];
  settings: SliceAdviceSetting[];
  notes: { level: 'info' | 'warning'; code: string; text: string }[];
  questions: SliceAdviceQuestion[];
  /** Bisher beantwortete Rückfragen (ohne übersprungene). */
  answered: { id: string; question: string; answer: string }[];
}

export interface SliceAdviceRequest {
  purpose: string;
  current: Record<string, unknown>;
  material: string;
  nozzle?: number;
  lang: 'de' | 'en';
  /** Frage → Antwort; „skip“ überspringt eine Frage. */
  answers?: Record<string, string>;
  model_traits?: Record<string, unknown>;
}

export interface QuoteQueueRequest {
  printer_id?: number | null;
  target_model?: string | null;
  priority?: number;
  quantity?: number;
}

export interface QuoteQueueResult {
  quote_id: string;
  queued: { archive_id: number; queue_item_id: number | null }[];
  errors: { archive_id: number; detail: string }[];
  message: string;
}

export interface SelfTestResult {
  id: string;
  title: string;
  status: 'ok' | 'warn' | 'fail' | 'skip';
  detail: string;
  fix: string | null;
}

export interface FailureImage {
  name: string;
  event: string;
  timestamp: string;
  size: number;
  mtime: number;
}

export interface Customer {
  id: number;
  name: string;
  address: string;
  email: string;
  phone: string;
  note?: string | null;
}

export interface MonthlyReportMoney {
  count: number;
  open: number;
  paid: number;
  cancelled: number;
  total: number;
  overdue_count: number;
  overdue: number;
}

export interface MonthlyReport {
  year: number;
  month: number;
  period: { start: string; end: string };
  invoices: Record<string, MonthlyReportMoney>;
  quotes: Record<string, number>;
  profit: {
    quotes: number;
    estimated_quotes: number;
    per_currency: Record<string, { revenue: number; actual_cost: number; profit: number }>;
  };
  production: {
    prints: number;
    failed: number;
    minutes: number;
    grams: number;
    material_cost: number;
    energy_cost: number;
    by_filament_type: { type: string; grams: number }[];
    by_printer: { name: string; prints: number; minutes: number }[];
  };
}

export interface SelfTestReport {
  checked_at: string;
  results: SelfTestResult[];
  summary: { ok: number; warn: number; fail: number; skip: number };
}

export interface Invoice {
  id: string;
  number: string;
  status: 'open' | 'paid' | 'cancelled';
  quote_id: string;
  quote_number: string;
  issued: string;
  service_date: string;
  due: string;
  paid_at: string | null;
  customer: string;
  customer_address: string;
  description: string;
  currency: string;
  total: number;
}

export interface InvoicesResponse {
  invoices: Invoice[];
  totals: Record<string, { open: number; overdue: number; paid: number }>;
  overdue_ids: string[];
}

export interface ErrorPatternAction {
  id: string;
  title: string;
  title_en: string;
  command: string;
  effect: string;
  effect_en: string;
  requires: string;
}

export interface ErrorPattern {
  id: string;
  category: string;
  title: string;
  title_en: string;
  summary: string;
  summary_en: string;
  causes: string[];
  slicer: string[];
  automation: string[];
  actions: string[];
  rules: string[];
}

export interface ErrorCategory {
  id: string;
  title: string;
  title_en: string;
  hint: string;
  hint_en: string;
}

export interface CountermeasureRuleInfo {
  title: string;
  title_en: string;
  patterns: string[];
}

export interface ErrorHelpCatalog {
  categories: ErrorCategory[];
  patterns: ErrorPattern[];
  manual_actions: ErrorPatternAction[];
  rules: Record<string, CountermeasureRuleInfo>;
}

export interface CountermeasuresConfig {
  enabled: boolean;
  dry_run: boolean;
  printers: Record<string, { enabled: boolean; rules: Record<string, boolean> }>;
  thresholds: { hot_c: number; cold_c: number };
  cooldown_seconds: number;
  max_per_print: number;
}

export interface CountermeasurePrinter {
  id: number;
  name: string;
  model: string | null;
  chamber_supported: boolean;
  enabled: boolean;
  rules: Record<string, boolean>;
  running: boolean;
  state: string | null;
  layer: number;
  material: string | null;
  chamber_c: number | null;
  available_actions: { id: string; command: string }[];
}

export interface CountermeasuresResponse {
  config: CountermeasuresConfig;
  rules: Record<string, CountermeasureRuleInfo>;
  printers: CountermeasurePrinter[];
}

export interface CountermeasureLogEntry {
  ts: string;
  action: string;
  ok: boolean;
  message: string;
  printer_id: number | null;
  details?: Record<string, unknown>;
}

export interface AiScanFinding {
  id: string;
  ts: string;
  pattern_id: string;
  confidence: number;
  reason: string;
  model: string | null;
  duration_ms: number | null;
  source: 'upload' | 'failure_image' | string;
  printer_id: number | null;
  image_name: string | null;
  verdict?: 'correct' | 'wrong' | null;
  actual_pattern_id?: string | null;
}

export interface AiQualityRow {
  pattern_id: string;
  correct: number;
  wrong: number;
  total: number;
  accuracy: number;
  suggested_threshold: number | null;
  current_threshold: number;
}

export interface AiQuality {
  patterns: AiQualityRow[];
  confusion: { predicted: string; actual: string; count: number }[];
  feedback: { correct: number; wrong: number };
}

export interface AiScanBatch {
  running: boolean;
  done: number;
  total: number;
  matched: number;
  errors: number;
  started: string | null;
}

export interface AiScanConfigState {
  vision_model: string;
  error_scan_enabled: boolean;
  error_scan_min_confidence: number;
  error_scan_notify: boolean;
  model: string;
}

export interface AiScanServer {
  reachable: boolean;
  models: string[];
  model_present: boolean;
  error: string;
}

export interface AiScanResult {
  pattern_id: string | null;
  confidence: number;
  reason: string;
  model?: string;
  duration_ms?: number;
}

export interface AiScanResponse {
  config: AiScanConfigState;
  server: AiScanServer;
  vision_model: string;
  vision_present: boolean;
  findings: AiScanFinding[];
  counts: Record<string, number>;
  feedback?: { correct: number; wrong: number };
  feedback_by_pattern?: Record<string, { correct: number; wrong: number; total: number; accuracy: number }>;
  quality?: AiQuality;
  batch?: AiScanBatch;
}

export interface QuoteShareLink {
  created_at: string | null;
  expires_at: string | null;
  status: 'open' | 'accepted' | 'declined' | 'revoked';
  responded_at: string | null;
  note: string;
  expired: boolean;
  token_tail: string;
}

export interface PlateWizardState {
  printer_id: number;
  steps: Record<
    string,
    { at?: string; position?: { x: number; y: number; z: number }; confirmed?: boolean; sensor?: boolean; note?: string }
  >;
  started_at: string | null;
  completed_at: string | null;
  operator: string;
  revision: number;
  steps_required: string[];
  steps_optional: string[];
  missing: string[];
  started: boolean;
  complete: boolean;
  position_problem: string | null;
  blocks_plate_change?: boolean;
}

export interface ReorderProposal {
  material: string;
  subtype: string | null;
  brand: string | null;
  color_name: string | null;
  remaining_g: number;
  daily_rate_g: number;
  days_remaining: number | null;
  lead_time_days: number;
  coverage_days: number;
  stock_break: boolean;
  rolls: number;
  grams: number;
  spool_size_g: number;
  supplier: string | null;
  price_per_kg: number | null;
  estimated_cost: number | null;
  reason: string;
}

/** Spülabfall der Mehrfarbdrucke (GET /archives/stats/waste). */
export interface WasteBalance {
  total_grams: number;
  total_cost: number;
  share_percent: number;
  prints: number;
  measuring: boolean;
  months: { month: string; grams: number; cost: number; prints: number }[];
  top: {
    archive_id: number;
    name: string;
    date: string;
    changes: number;
    grams: number;
    cost: number;
    share_percent: number | null;
    order_saving_grams: number;
    worst_change: string | null;
    worst_change_grams: number;
  }[];
}

/** Ein Eintrag der To-do-Liste der Warteschlange (GET /queue/todo). */
export interface QueueTodoEntry {
  kind: 'plate_clear' | 'no_sd_card' | 'sensor' | 'load_filament' | 'spool_short' | 'start';
  printer_id: number | null;
  printer_name: string | null;
  detail: string | null;
  filaments: { type: string; color: string }[];
  jobs: { id: number; name: string }[];
}

export interface AutoRequeueConfig {
  enabled: boolean;
  max_retries: number;
  require_sibling: boolean;
}

export interface AiWatchConfig {
  enabled: boolean;
  interval_seconds: number;
  min_confidence: number;
  min_consecutive: number;
  action: 'notify' | 'pause';
  cooldown_minutes: number;
  printers: number[];
  frames: number;
  frame_gap_seconds: number;
  thresholds: Record<string, number>;
  min_progress_percent: number;
}

export interface AiWatchPrinter {
  id: number;
  name: string;
  pattern?: string | null;
  count?: number;
  last_checked?: string | null;
  last_confidence?: number | null;
  last_error?: string | null;
  last_action?: string | null;
}

export interface AiWatchStatus {
  config: AiWatchConfig;
  state: { started: string | null; last_run: string | null; last_error: string | null };
  printers: AiWatchPrinter[];
}

export interface ForkApiDeps {
  request: <T>(endpoint: string, options?: RequestInit) => Promise<T>;
  apiBase: string;
  getAuthToken: () => string | null;
}

export function createForkApi({ request, apiBase, getAuthToken }: ForkApiDeps) {
  return {
    runSelfTest: () => request<SelfTestReport>('/selftest', { method: 'POST' }),
  listFailureImages: () => request<FailureImage[]>('/failure-images/'),
    exportFailureImages: async (): Promise<{ blob: Blob; filename: string }> => {
      const token = getAuthToken();
      const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
      const response = await fetch(`${apiBase}/failure-images/export`, { headers });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
      }
      const disposition = response.headers.get('Content-Disposition') ?? '';
      const match = disposition.match(/filename="?([^";]+)"?/);
      return { blob: await response.blob(), filename: match?.[1] ?? 'fehlerbilder.zip' };
    },
  deleteFailureImage: (name: string) =>
    request<{ message: string }>(`/failure-images/${encodeURIComponent(name)}`, { method: 'DELETE' }),
    getAssistantStatus: () => request<AssistantStatus>('/assistant/status'),
    autoSetupAssistant: () =>
      request<{ result: Record<string, unknown>; config: AssistantConfig; server: unknown }>('/assistant/auto-setup', {
        method: 'POST',
      }),
    warmupAssistant: () =>
      request<{ warmed: boolean; model: string; duration_ms: number; error: string | null }>('/assistant/warmup', {
        method: 'POST',
      }),
    saveAssistantConfig: (update: Record<string, unknown>) =>
      request<AssistantStatus>('/assistant/config', { method: 'PUT', body: JSON.stringify(update) }),
    assistantChat: (messages: { role: 'user' | 'assistant'; content: string }[], lang: string) =>
      request<AssistantAnswer>('/assistant/chat', { method: 'POST', body: JSON.stringify({ messages, lang }) }),
    getSliceAdvice: (body: SliceAdviceRequest) =>
      request<SliceAdvice>('/assistant/slice-advice', { method: 'POST', body: JSON.stringify(body) }),
    // Modell hochladen und im Hintergrund slicen; der Druck wartet danach mit „Start per Klick“ (routes/auto_slice.py).
    startAutoSlice: async (file: File, printerId: number, notes: string, lang: 'de' | 'en'): Promise<AutoSliceStart> => {
      const form = new FormData();
      form.append('file', file);
      form.append('printer_id', String(printerId));
      form.append('notes', notes);
      form.append('lang', lang);
      const token = getAuthToken();
      const response = await fetch(`${apiBase}/auto-slice`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: form,
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
      }
      return response.json();
    },
    // Wort-für-Wort-Antwort über SSE (routes/assistant.py chat-stream). Aktionen kommen nur im „done“-Ereignis.
    streamAssistantChat: async (
      messages: { role: 'user' | 'assistant'; content: string }[],
      lang: string,
      onDelta: (text: string) => void,
      signal?: AbortSignal,
    ): Promise<AssistantAnswer> => {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (getAuthToken()) headers['Authorization'] = `Bearer ${getAuthToken()}`;
      const response = await fetch(`${apiBase}/assistant/chat-stream`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ messages, lang }),
        signal,
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
      }
      if (!response.body) {
        throw new Error('assistant stream aborted');
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffered = '';
      let answer: AssistantAnswer | null = null;
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffered += decoder.decode(value, { stream: true });
        let sep = buffered.indexOf('\n\n');
        while (sep !== -1) {
          const frame = buffered.slice(0, sep);
          buffered = buffered.slice(sep + 2);
          const line = frame.split('\n').find((row) => row.startsWith('data: '));
          if (line) {
            const event = JSON.parse(line.slice(6)) as
              | { type: 'delta'; text: string }
              | (AssistantAnswer & { type: 'done' })
              | { type: 'error'; detail: string };
            if (event.type === 'delta') onDelta(event.text);
            else if (event.type === 'done') answer = event;
            else if (event.type === 'error') throw new Error(event.detail);
          }
          sep = buffered.indexOf('\n\n');
        }
      }
      if (!answer) {
        throw new Error('assistant stream aborted');
      }
      return answer;
    },
    getQuoteActuals: (id: string) => request<QuoteActuals>(`/quote/history/${encodeURIComponent(id)}/actuals`),
    setQuoteWorkMinutes: (id: string, minutes: number | null) =>
      request<Record<string, unknown>>(`/quote/history/${encodeURIComponent(id)}/work-minutes`, {
        method: 'PUT',
        body: JSON.stringify({ work_minutes: minutes }),
      }),
    queueQuotePrints: (id: string, payload: QuoteQueueRequest) =>
      request<QuoteQueueResult>(`/quote/history/${encodeURIComponent(id)}/queue`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    linkQuoteArchives: (id: string, archiveIds: number[]) =>
      request<{ archive_ids: number[] }>(`/quote/history/${encodeURIComponent(id)}/archives`, {
        method: 'PUT',
        body: JSON.stringify({ archive_ids: archiveIds }),
      }),
    getInvoices: () => request<InvoicesResponse>('/quote/invoices'),
    listCustomers: () => request<Customer[]>('/customers/'),
    createCustomer: (data: Omit<Customer, 'id'>) =>
      request<Customer>('/customers/', { method: 'POST', body: JSON.stringify(data) }),
    updateCustomer: (id: number, data: Omit<Customer, 'id'>) =>
      request<Customer>(`/customers/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
    deleteCustomer: (id: number) => request<{ message: string }>(`/customers/${id}`, { method: 'DELETE' }),
    getMonthlyReport: (year: number, month: number) => request<MonthlyReport>(`/monthly-report/${year}/${month}`),
    createInvoice: (quoteId: string, serviceDate?: string) =>
      request<Invoice>(`/quote/history/${encodeURIComponent(quoteId)}/invoice`, {
        method: 'POST',
        body: JSON.stringify(serviceDate ? { service_date: serviceDate } : {}),
      }),
    markInvoicePaid: (id: string, paidAt?: string) =>
      request<Invoice>(`/quote/invoices/${encodeURIComponent(id)}/paid`, {
        method: 'POST',
        body: JSON.stringify(paidAt ? { paid_at: paidAt } : {}),
      }),
    reopenInvoice: (id: string) => request<Invoice>(`/quote/invoices/${encodeURIComponent(id)}/reopen`, { method: 'POST' }),
    cancelInvoice: (id: string, reason = '') =>
      request<Invoice>(`/quote/invoices/${encodeURIComponent(id)}/cancel`, { method: 'POST', body: JSON.stringify({ reason }) }),
    downloadInvoicePdf: async (id: string, lang: string): Promise<{ blob: Blob; filename: string }> => {
      const headers: Record<string, string> = {};
      const token = getAuthToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const response = await fetch(`${apiBase}/quote/invoices/${encodeURIComponent(id)}/pdf?lang=${lang}`, { headers });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
      }
      const match = (response.headers.get('Content-Disposition') ?? '').match(/filename="?([^";]+)"?/);
      return { blob: await response.blob(), filename: match?.[1] ?? 'Rechnung.pdf' };
    },
  getPlateTuning: (printerId: number) =>
    request<{ saved: number | null; default: number; effective: number }>(
      `/printers/${printerId}/camera/plate-detection/tuning`
    ),
  analyzePlateTuning: async (printerId: number, empty: File[], occupied: File[]): Promise<PlateTuningAnalysis> => {
    const form = new FormData();
    empty.forEach((file) => form.append('empty', file));
    occupied.forEach((file) => form.append('occupied', file));
    const headers: Record<string, string> = {};
    if (getAuthToken()) headers['Authorization'] = `Bearer ${getAuthToken()}`;
    const response = await fetch(`${apiBase}/printers/${printerId}/camera/plate-detection/tuning/analyze`, {
      method: 'POST',
      headers,
      body: form,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
    }
    return response.json();
  },
  savePlateTuning: (printerId: number, threshold: number) =>
    request<{ saved: number }>(`/printers/${printerId}/camera/plate-detection/tuning`, {
      method: 'PUT',
      body: JSON.stringify({ threshold }),
    }),
  resetPlateTuning: (printerId: number) =>
    request<{ reset: boolean }>(`/printers/${printerId}/camera/plate-detection/tuning`, { method: 'DELETE' }),
  getSetupStatus: () => request<SetupStatus>('/system/setup-status'),
  getAutoSetup: () => request<AutoSetupPlan>('/system/auto-setup'),
  runAutoSetup: () =>
    request<AutoSetupResult>('/system/auto-setup', { method: 'POST', body: JSON.stringify({}) }),
  getDatabaseStatus: () => request<DatabaseStatus>('/system/database'),
  runDatabaseMaintenance: (action: 'check' | 'vacuum') =>
    request<DatabaseMaintenanceResult>('/system/database/maintenance', {
      method: 'POST',
      body: JSON.stringify({ action }),
    }),
  getFactoryResetPreview: () => request<FactoryResetPreview>('/system/factory-reset'),
  searchGlobal: (query: string) => request<GlobalSearchResult>(`/search?q=${encodeURIComponent(query)}`),
  getPushKey: () => request<{ public_key: string }>('/push/key'),
  getPushStatus: () => request<PushStatus>('/push/status'),
  subscribePush: (subscription: PushSubscriptionJSON) =>
    request<{ ok: boolean }>('/push/subscribe', {
      method: 'POST',
      body: JSON.stringify(subscription),
    }),
  unsubscribePush: (endpoint: string) =>
    request<{ ok: boolean }>('/push/unsubscribe', {
      method: 'POST',
      body: JSON.stringify({ endpoint }),
    }),
  sendTestPush: () => request<{ sent: number; failed: number }>('/push/test', { method: 'POST' }),
  getFactoryResetArchives: () =>
    request<{ archives: FactoryResetArchive[] }>('/system/factory-reset/archives'),
  restoreFactoryReset: (name: string, confirm: string) =>
    request<{ ok: boolean; restored: string; safety: string; items: number; message: string }>(
      '/system/factory-reset/restore',
      { method: 'POST', body: JSON.stringify({ name, confirm }) }
    ),
  runFactoryReset: (confirm: string) =>
    request<FactoryResetResult>('/system/factory-reset', {
      method: 'POST',
      body: JSON.stringify({ confirm }),
    }),
  getAlertChannels: () => request<AlertChannelsStatus>('/system/alerts'),
  saveAlertChannels: (update: Record<string, string>) =>
    request<AlertChannelsStatus>('/system/alerts', { method: 'PUT', body: JSON.stringify(update) }),
  testAlertChannels: () => request<{ sent: string[]; errors: string[] }>('/system/alerts/test', { method: 'POST' }),
  getUpdateBackups: () => request<UpdateBackups>('/updates/backups'),
  restoreUpdateBackup: (name: string) =>
    request<{ success: boolean; name: string }>(`/updates/backups/${encodeURIComponent(name)}/restore`, { method: 'POST' }),
  dismissRestoreNotice: () => request<{ ok: boolean }>('/updates/restore-notice/dismiss', { method: 'POST' }),
  dismissRollbackNotice: () => request<{ ok: boolean }>('/updates/rollback-notice/dismiss', { method: 'POST' }),

  uploadCompanyLogo: async (file: File): Promise<{ has_logo: boolean }> => {
    const form = new FormData();
    form.append('file', file);
    const headers: Record<string, string> = {};
    if (getAuthToken()) headers['Authorization'] = `Bearer ${getAuthToken()}`;
    const response = await fetch(`${apiBase}/quote/company/logo`, { method: 'PUT', headers, body: form });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
    }
    return response.json();
  },
  deleteCompanyLogo: () => request<{ deleted: boolean }>('/quote/company/logo', { method: 'DELETE' }),
  getCompanyProfile: () => request<CompanyProfile>('/quote/company'),
  saveCompanyProfile: (data: Partial<CompanyProfile>) =>
    request<CompanyProfile>('/quote/company', { method: 'PUT', body: JSON.stringify(data) }),
  downloadQuotePdf: async (id: string, lang: string): Promise<{ blob: Blob; filename: string }> => {
    const headers: Record<string, string> = {};
    if (getAuthToken()) headers['Authorization'] = `Bearer ${getAuthToken()}`;
    const response = await fetch(`${apiBase}/quote/history/${encodeURIComponent(id)}/pdf?lang=${lang}`, { headers });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
    }
    const match = (response.headers.get('Content-Disposition') ?? '').match(/filename="?([^";]+)"?/);
    return { blob: await response.blob(), filename: match?.[1] ?? 'Angebot.pdf' };
  },
  downloadMonthlyReportPdf: async (year: number, month: number, lang: string): Promise<{ blob: Blob; filename: string }> => {
    const headers: Record<string, string> = {};
    if (getAuthToken()) headers['Authorization'] = `Bearer ${getAuthToken()}`;
    const response = await fetch(`${apiBase}/monthly-report/${year}/${month}/pdf?lang=${lang}`, { headers });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
    }
    const match = (response.headers.get('Content-Disposition') ?? '').match(/filename="?([^";]+)"?/);
    return { blob: await response.blob(), filename: match?.[1] ?? 'Monatsreport.pdf' };
  },
  getPiHealth: () => request<PiHealth>('/system/pi-health'),
  dismissCrashReport: () => request<{ status: string; dismissed: boolean }>('/system/crash-report/dismiss', { method: 'POST' }),
  getCrashReport: () => request<{ crash_report: CrashReport | null }>('/system/crash-report'),
  getRemoteAccess: () => request<RemoteAccessStatus>('/remote-access'),
  setupRemoteAccess: () => request<RemoteAccessStatus>('/remote-access/setup', { method: 'POST' }),
  shareRemoteAccess: () => request<RemoteAccessStatus>('/remote-access/share', { method: 'POST' }),
  setRemoteAccessHttps: (enabled: boolean) =>
    request<RemoteAccessStatus>(`/remote-access/https?enabled=${enabled}`, { method: 'POST' }),
  setRemoteAccessSlicer: (enabled: boolean) =>
    request<RemoteAccessStatus>(`/remote-access/slicer?enabled=${enabled}`, { method: 'POST' }),
  disableRemoteAccess: () => request<RemoteAccessStatus>('/remote-access/disable', { method: 'POST' }),
  getErrorHelp: () => request<ErrorHelpCatalog>('/error-help'),
  getCountermeasures: () => request<CountermeasuresResponse>('/error-help/countermeasures'),
  saveCountermeasures: (update: Partial<CountermeasuresConfig>) =>
    request<CountermeasuresConfig>('/error-help/countermeasures', { method: 'PUT', body: JSON.stringify(update) }),
  runCountermeasure: (printerId: number, actionId: string) =>
    request<{ success: boolean; command: string; message: string }>(
      `/error-help/countermeasures/${printerId}/action`,
      { method: 'POST', body: JSON.stringify({ action_id: actionId }) }
    ),
  getCountermeasureLog: (limit = 30) =>
    request<CountermeasureLogEntry[]>(`/error-help/countermeasures/log?limit=${limit}`),
  // Angebots-Link: öffentliche Seite ohne Anmeldung, Zusage/Ablehnung durch den Kunden.
  createQuoteShare: (quoteId: string, days = 14) =>
    request<{ token: string; url: string; expires_at: string }>(`/quote/history/${quoteId}/share`, {
      method: 'POST',
      body: JSON.stringify({ days }),
    }),
  listQuoteShares: (quoteId: string) =>
    request<{ shares: QuoteShareLink[] }>(`/quote/history/${quoteId}/shares`),
  revokeQuoteShare: (quoteId: string) =>
    request<{ revoked: boolean }>(`/quote/history/${quoteId}/share`, { method: 'DELETE' }),
  // E-Rechnung: Pflichtangaben prüfen und XML laden.
  checkEInvoice: (invoiceId: string) =>
    request<{ valid: boolean; issues: string[] }>(`/quote/invoices/${invoiceId}/einvoice/check`),
  downloadEInvoiceXml: async (invoiceId: string): Promise<{ blob: Blob; filename: string }> => {
    const token = getAuthToken();
    const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
    const response = await fetch(`${apiBase}/quote/invoices/${invoiceId}/einvoice`, { headers });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      const detail = error.detail;
      const message = typeof detail === 'string' ? detail : detail?.issues?.join(' ') || `HTTP ${response.status}`;
      throw new Error(message);
    }
    const match = (response.headers.get('Content-Disposition') ?? '').match(/filename="?([^";]+)"?/);
    return { blob: await response.blob(), filename: match?.[1] ?? 'XRechnung.xml' };
  },
  // Zeitraffer aus aufbewahrten Schichtbildern.
  getTimelapseFrames: (archiveId: number) =>
    request<{ sources: { session: string; frames: number }[]; exports: { name: string; bytes: number; created: string }[] }>(
      `/archives/${archiveId}/timelapse/frames`
    ),
  renderTimelapseMp4: (archiveId: number, fps?: number) =>
    request<{ name: string; frames: number; fps: number; bytes: number }>(
      `/archives/${archiveId}/timelapse/frames/export`,
      { method: 'POST', body: JSON.stringify({ fps: fps ?? null }) }
    ),
  downloadTimelapseMp4: async (archiveId: number, name: string): Promise<{ blob: Blob; filename: string }> => {
    const token = getAuthToken();
    const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
    const response = await fetch(
      `${apiBase}/archives/${archiveId}/timelapse/frames/exports/${encodeURIComponent(name)}`,
      { headers }
    );
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
    }
    return { blob: await response.blob(), filename: name };
  },
  getTimelapseExportConfig: () =>
    request<{ keep_frames: boolean; retention_days: number; max_kept_per_archive: number; max_exports_per_archive: number; fps: number }>(
      '/archives/timelapse-export/config'
    ),
  saveTimelapseExportConfig: (update: Record<string, unknown>) =>
    request('/archives/timelapse-export/config', { method: 'PUT', body: JSON.stringify(update) }),
  // Automatische Umverteilung gescheiterter Aufträge.
  getWasteBalance: (options: { dateFrom?: string; dateTo?: string; createdById?: number }) => {
    const params = new URLSearchParams();
    if (options.dateFrom) params.set('date_from', options.dateFrom);
    if (options.dateTo) params.set('date_to', options.dateTo);
    if (options.createdById !== undefined) params.set('created_by_id', String(options.createdById));
    const qs = params.toString();
    return request<WasteBalance>(`/archives/stats/waste${qs ? `?${qs}` : ''}`);
  },
  getQueueTodo: () => request<QueueTodoEntry[]>('/queue/todo'),
  getAutoRequeue: () => request<AutoRequeueConfig>('/auto-requeue/config'),
  saveAutoRequeue: (update: Partial<AutoRequeueConfig>) =>
    request<AutoRequeueConfig>('/auto-requeue/config', { method: 'PUT', body: JSON.stringify(update) }),
  getAutoRequeueLog: (limit = 20) =>
    request<{ entries: { root_id: number; retry_id: number; target: string; reason: string; at: string }[] }>(
      `/auto-requeue/log?limit=${limit}`
    ),
  // Nachbestellvorschlag.
  getReorderProposals: () =>
    request<{ mode: string; proposals: ReorderProposal[]; checked_skus: number }>('/reorder/proposals'),
  getReorderConfig: () => request<{ coverage_days: number; min_order_grams: number }>('/reorder/config'),
  saveReorderConfig: (update: Record<string, unknown>) =>
    request('/reorder/config', { method: 'PUT', body: JSON.stringify(update) }),
  // Einmess-Assistent Plattenwechsel.
  getPlateWizard: (printerId: number) => request<PlateWizardState>(`/printers/${printerId}/hardware/plate-wizard`),
  savePlateWizardStep: (printerId: number, step: string, payload: Record<string, unknown>) =>
    request<PlateWizardState>(`/printers/${printerId}/hardware/plate-wizard/steps/${step}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  completePlateWizard: (printerId: number, operator: string) =>
    request<PlateWizardState>(`/printers/${printerId}/hardware/plate-wizard/complete`, {
      method: 'POST',
      body: JSON.stringify({ operator }),
    }),
  resetPlateWizard: (printerId: number) =>
    request<PlateWizardState>(`/printers/${printerId}/hardware/plate-wizard/reset`, { method: 'POST' }),
  getAiScan: () => request<AiScanResponse>('/error-help/ai-scan'),
  saveAiScan: (update: Partial<AiScanConfigState>) =>
    request<AiScanResponse>('/error-help/ai-scan', { method: 'PUT', body: JSON.stringify(update) }),
  scanAiErrorImage: async (file: File): Promise<{ result: AiScanResult; findings: AiScanFinding[]; counts: Record<string, number> }> => {
    const form = new FormData();
    form.append('file', file);
    const headers: Record<string, string> = {};
    if (getAuthToken()) headers['Authorization'] = `Bearer ${getAuthToken()}`;
    const response = await fetch(`${apiBase}/error-help/ai-scan/upload`, { method: 'POST', headers, body: form });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
    }
    return response.json();
  },
  scanFailureImage: (name: string) =>
    request<{ result: AiScanResult; findings: AiScanFinding[]; counts: Record<string, number> }>(
      `/error-help/ai-scan/failure-image/${encodeURIComponent(name)}`,
      { method: 'POST' }
    ),
  getAiFindings: (limit: number, patternId?: string) =>
    request<{ findings: AiScanFinding[]; counts: Record<string, number> }>(
      `/error-help/ai-scan/findings?limit=${limit}${patternId ? `&pattern_id=${encodeURIComponent(patternId)}` : ''}`
    ),
  sendAiFeedback: (findingId: string, verdict: 'correct' | 'wrong', actualPatternId?: string) =>
    request<{ findings: AiScanFinding[]; feedback: { correct: number; wrong: number }; quality?: AiQuality }>(
      `/error-help/ai-scan/findings/${encodeURIComponent(findingId)}/feedback`,
      { method: 'POST', body: JSON.stringify({ verdict, actual_pattern_id: actualPatternId ?? null }) }
    ),
  scanAiCollection: (limit = 10) =>
    request<AiScanBatch>('/error-help/ai-scan/scan-collection', {
      method: 'POST',
      body: JSON.stringify({ limit }),
    }),
  getAiWatch: () => request<AiWatchStatus>('/error-help/ai-watch'),
  saveAiWatch: (update: Partial<AiWatchConfig>) =>
    request<AiWatchStatus>('/error-help/ai-watch', { method: 'PUT', body: JSON.stringify(update) }),
  checkAiWatch: (printerId?: number) =>
    request<{ results: Array<Record<string, unknown>>; status: AiWatchStatus }>('/error-help/ai-watch/check', {
      method: 'POST',
      body: JSON.stringify(printerId ? { printer_id: printerId } : {}),
    }),
  // Falsche Druckplatte: Quelle zum Neu-Slicen, eingelegte Platte merken.
  getPlateReslice: (printerId: number, target: PlateResliceTarget = {}) => {
    const params = new URLSearchParams();
    if (target.archiveId != null) params.set('archive_id', String(target.archiveId));
    if (target.libraryFileId != null) params.set('library_file_id', String(target.libraryFileId));
    if (target.plateId != null) params.set('plate_id', String(target.plateId));
    const query = params.toString();
    return request<PlateReslice>(`/printers/${printerId}/plate-reslice${query ? `?${query}` : ''}`);
  },
  setLoadedPlate: (printerId: number, bedType: string | null) =>
    request<{ loaded_bed_type: string | null }>(`/printers/${printerId}/loaded-plate`, {
      method: 'PUT',
      body: JSON.stringify({ bed_type: bedType }),
    }),
  getAcceptance: () => request<{ features: AcceptanceFeature[] }>('/acceptance'),
  setAcceptance: (feature: string, result: AcceptanceFeature['result'], note = '') =>
    request<{ features: AcceptanceFeature[] }>(`/acceptance/${feature}`, {
      method: 'PUT',
      body: JSON.stringify({ result, note }),
    }),
  getExternalBackup: () => request<ExternalBackupStatus>('/external-backup'),
  setExternalBackup: (drive: string | null) =>
    request<ExternalBackupStatus>('/external-backup', { method: 'PUT', body: JSON.stringify({ drive }) }),
  runExternalBackup: () => request<ExternalBackupStatus>('/external-backup/run', { method: 'POST' }),
  getBuildPlates: () => request<BuildPlateOverview>('/build-plates'),
  saveBuildPlate: (values: BuildPlateValues, id?: string) =>
    request<BuildPlate>(id ? `/build-plates/${encodeURIComponent(id)}` : '/build-plates', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(values),
    }),
  deleteBuildPlate: (id: string) => request<void>(`/build-plates/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  setLoadedBuildPlate: (printerId: number, plateId: string | null) =>
    request<BuildPlateOverview>(`/build-plates/loaded/${printerId}`, {
      method: 'PUT',
      body: JSON.stringify({ plate_id: plateId }),
    }),
  getSpoolBackup: (printerId: number) => request<SpoolBackupOverview>(`/printers/${printerId}/spool-backup`),
  setSpoolBackup: (printerId: number, primary: SpoolSlotRef, backup: SpoolSlotRef) => {
    const ref = ({ ams_id, tray_id }: SpoolSlotRef) => ({ ams_id, tray_id });
    return request<SpoolBackupOverview>(`/printers/${printerId}/spool-backup`, {
      method: 'PUT',
      body: JSON.stringify({ primary: ref(primary), backup: ref(backup) }),
    });
  },
  removeSpoolBackup: (printerId: number, backup: SpoolSlotRef) =>
    request<SpoolBackupOverview>(`/printers/${printerId}/spool-backup/${backup.ams_id}/${backup.tray_id}`, {
      method: 'DELETE',
    }),
  getFaultAutoIgnore: (printerId: number) =>
    request<FaultAutoIgnoreStatus>(`/printers/${printerId}/fault-auto-ignore`),
  setFaultAutoIgnore: (printerId: number, groups: string[]) =>
    request<FaultAutoIgnoreStatus>(`/printers/${printerId}/fault-auto-ignore`, {
      method: 'PUT',
      body: JSON.stringify({ groups }),
    }),
  getPrintSteps: (printerId: number) => request<PrintStepHistory>(`/printers/${printerId}/steps`),
  getFaultTexts: (printerId: number, lang: string, codes: string[]) =>
    request<Record<string, string>>(
      `/printers/${printerId}/fault-texts?lang=${encodeURIComponent(lang)}&codes=${encodeURIComponent(codes.join(','))}`
    ),
  };
}
