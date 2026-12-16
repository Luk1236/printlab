import { useMutation } from '@tanstack/react-query';
import { AlertTriangle, HelpCircle, Info, Loader2, Wand2, X } from 'lucide-react';
import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api/client';
import type { SliceAdvice, SliceAdviceQuestion, SliceAdviceSetting } from '../../api/forkApi';

interface SliceAdvisorProps {
  /** Werte, mit denen jetzt gesliced würde (Profil, Datei und eigene Änderungen). */
  current: Record<string, unknown>;
  material: string;
  nozzle: number | undefined;
  disabled?: boolean;
  onApply: (settings: SliceAdviceSetting[]) => void;
}

/** Nur diese Werte liest der Berater; alles andere bleibt im Browser. */
const USED_KEYS = [
  'layer_height',
  'wall_loops',
  'sparse_infill_density',
  'sparse_infill_pattern',
  'top_shell_layers',
  'bottom_shell_layers',
  'enable_support',
  'support_type',
  'brim_type',
  'brim_width',
];

/** Was beim Nachfragen gleich bleibt: der Text, die Einordnung des Modells und ob es mitgeholfen hat. */
interface AskedPurpose {
  purpose: string;
  modelTraits: Record<string, unknown>;
  ai: SliceAdvice['ai'];
}

interface AdviceCall {
  text: string;
  answers: Record<string, string>;
  /** Nur bei Rückfragen gesetzt: Einordnung aus der ersten Antwort, damit das Modell nicht erneut rechnet. */
  modelTraits?: Record<string, unknown>;
}

/**
 * „Was muss das Teil können?“ — der Server schlägt Slicer-Werte mit Begründung vor.
 * Lässt der Text etwas Wichtiges offen, stellt der Berater Rückfragen; jede Antwort rechnet den Vorschlag neu.
 * Geändert wird erst etwas, wenn der Benutzer die angekreuzten Vorschläge übernimmt.
 */
export function SliceAdvisor({ current, material, nozzle, disabled = false, onApply }: SliceAdvisorProps) {
  const { t, i18n } = useTranslation();
  const inputId = useId();
  const [purpose, setPurpose] = useState('');
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const [appliedCount, setAppliedCount] = useState<number | null>(null);
  const [asked, setAsked] = useState<AskedPurpose | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  // Letzter Vorschlag; bleibt beim Nachfragen sichtbar, bis der neue da ist.
  const [advice, setAdvice] = useState<SliceAdvice | undefined>(undefined);

  const adviceMutation = useMutation({
    mutationFn: ({ text, answers: given, modelTraits }: AdviceCall) =>
      api.getSliceAdvice({
        purpose: text,
        current: Object.fromEntries(USED_KEYS.filter((key) => current[key] != null).map((key) => [key, current[key]])),
        material,
        ...(nozzle != null ? { nozzle } : {}),
        lang: i18n.language?.toLowerCase().startsWith('de') ? 'de' : 'en',
        answers: given,
        ...(modelTraits ? { model_traits: modelTraits } : {}),
      }),
    onMutate: ({ modelTraits }) => {
      setSkipped(new Set());
      setAppliedCount(null);
      if (!modelTraits) setAdvice(undefined);
    },
    onSuccess: (data, { text, modelTraits }) => {
      setAdvice(data);
      if (!modelTraits) setAsked({ purpose: text, modelTraits: data.model_traits ?? {}, ai: data.ai });
    },
  });
  const busy = adviceMutation.isPending;
  const chosen = advice?.settings.filter((item) => !skipped.has(item.key)) ?? [];

  const ask = () => {
    const text = purpose.trim();
    if (!text || disabled || busy) return;
    setAnswers({});
    adviceMutation.mutate({ text, answers: {} });
  };

  /** Antwort setzen (oder mit ``null`` zurücknehmen) und den Vorschlag zum selben Text neu holen. */
  const answer = (question: string, option: string | null) => {
    if (!asked || disabled || busy) return;
    const next = { ...answers };
    if (option == null) delete next[question];
    else next[question] = option;
    setAnswers(next);
    adviceMutation.mutate({ text: asked.purpose, answers: next, modelTraits: asked.modelTraits });
  };

  const yesNo = (item: SliceAdviceSetting, raw: string) => {
    if (typeof item.value !== 'boolean') return raw;
    return raw === '1' ? t('sliceAdvisor.on') : t('sliceAdvisor.off');
  };

  return (
    <section
      aria-label={t('sliceAdvisor.title')}
      className="mb-3 rounded border border-bambu-dark-tertiary bg-bambu-dark/30 p-3"
    >
      <label htmlFor={inputId} className="flex items-center gap-1.5 text-xs font-medium text-white">
        <Wand2 className="h-3.5 w-3.5 text-bambu-green" />
        {t('sliceAdvisor.title')}
      </label>
      <p className="mb-2 text-xs text-bambu-gray/70">{t('sliceAdvisor.hint')}</p>
      <div className="flex flex-col gap-2 sm:flex-row">
        <textarea
          id={inputId}
          rows={2}
          maxLength={1000}
          value={purpose}
          disabled={disabled}
          onChange={(e) => setPurpose(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              ask();
            }
          }}
          placeholder={t('sliceAdvisor.placeholder')}
          className="min-w-0 flex-1 resize-y rounded border border-bambu-dark-tertiary bg-bambu-dark px-2 py-1.5 text-sm text-white placeholder:text-bambu-gray/60 disabled:opacity-50"
        />
        <button
          type="button"
          onClick={ask}
          disabled={disabled || busy || !purpose.trim()}
          className="inline-flex shrink-0 items-center justify-center gap-1.5 self-start rounded border border-bambu-green/50 bg-bambu-green/15 px-3 py-1.5 text-sm text-bambu-green hover:bg-bambu-green/25 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {busy ? t('sliceAdvisor.asking') : t('sliceAdvisor.ask')}
        </button>
      </div>

      {adviceMutation.isError && (
        <p role="alert" className="mt-2 text-xs text-red-700 dark:text-red-400">
          {adviceMutation.error instanceof Error ? adviceMutation.error.message : String(adviceMutation.error)}
        </p>
      )}

      {advice && (
        <div
          className={`mt-3 space-y-2 border-t border-bambu-dark-tertiary pt-3 text-xs ${busy ? 'opacity-60' : ''}`}
          aria-live="polite"
          aria-busy={busy}
        >
          {advice.traits.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5 text-bambu-gray">
              <span>{t('sliceAdvisor.understood')}</span>
              {advice.traits.map((trait) => (
                <span key={trait.code} className="rounded bg-bambu-dark-tertiary/60 px-1.5 py-0.5 text-white">
                  {trait.label}
                </span>
              ))}
            </div>
          ) : (
            advice.questions.length === 0 && <p className="text-bambu-gray">{t('sliceAdvisor.notUnderstood')}</p>
          )}

          {advice.answered.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-bambu-gray">
              <span>{t('sliceAdvisor.yourAnswers')}</span>
              {advice.answered.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  title={item.question}
                  aria-label={t('sliceAdvisor.changeAnswer', { question: item.question, answer: item.answer })}
                  disabled={disabled || busy}
                  onClick={() => answer(item.id, null)}
                  className="inline-flex items-center gap-1 rounded bg-bambu-dark-tertiary/60 px-1.5 py-0.5 text-white hover:bg-bambu-dark-tertiary disabled:cursor-not-allowed"
                >
                  {item.answer}
                  <X className="h-3 w-3 text-bambu-gray" />
                </button>
              ))}
            </div>
          )}

          {advice.questions.length > 0 && (
            <AdvisorQuestions
              questions={advice.questions}
              disabled={disabled || busy}
              onAnswer={answer}
            />
          )}

          {advice.traits.length > 0 && advice.settings.length === 0 && (
            <p className="text-bambu-gray">{t('sliceAdvisor.alreadyGood')}</p>
          )}

          {advice.settings.length > 0 && (
            <ul className="space-y-1.5">
              {advice.settings.map((item) => (
                <li key={item.key}>
                  <label className="flex cursor-pointer items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-0.5 cursor-pointer"
                      checked={!skipped.has(item.key)}
                      disabled={disabled}
                      onChange={(e) =>
                        setSkipped((prev) => {
                          const next = new Set(prev);
                          if (e.target.checked) next.delete(item.key);
                          else next.add(item.key);
                          return next;
                        })
                      }
                    />
                    <span className="min-w-0">
                      <span className="text-white">
                        {item.label}:{' '}
                        {item.current != null && (
                          <span className="text-bambu-gray">{yesNo(item, item.current)} → </span>
                        )}
                        <strong className="text-bambu-green">{yesNo(item, item.serialized)}</strong>
                      </span>
                      <span className="block text-bambu-gray/80">{item.reason}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}

          {advice.notes.map((note) => (
            <p
              key={note.code}
              className={`flex items-start gap-1.5 ${
                note.level === 'warning' ? 'text-amber-700 dark:text-amber-400' : 'text-bambu-gray'
              }`}
            >
              {note.level === 'warning' ? (
                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
              ) : (
                <Info className="mt-0.5 h-3 w-3 shrink-0" />
              )}
              <span>{note.text}</span>
            </p>
          ))}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-bambu-gray/70">{t(`sliceAdvisor.ai.${asked?.ai ?? advice.ai}`)}</span>
            {advice.settings.length > 0 &&
              (appliedCount != null ? (
                <span role="status" className="text-bambu-green">
                  {t('sliceAdvisor.applied', { count: appliedCount })}
                </span>
              ) : (
                <button
                  type="button"
                  disabled={disabled || chosen.length === 0}
                  onClick={() => {
                    onApply(chosen);
                    setAppliedCount(chosen.length);
                  }}
                  className="rounded bg-bambu-green px-3 py-1 text-sm font-medium text-white hover:bg-bambu-green/90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {t('sliceAdvisor.apply', { count: chosen.length })}
                </button>
              ))}
          </div>
        </div>
      )}
    </section>
  );
}

interface AdvisorQuestionsProps {
  questions: SliceAdviceQuestion[];
  disabled: boolean;
  onAnswer: (question: string, option: string) => void;
}

/** Rückfragen mit festen Antworten; „Überspringen“ lässt die Frage offen, ohne dass sie wiederkommt. */
function AdvisorQuestions({ questions, disabled, onAnswer }: AdvisorQuestionsProps) {
  const { t } = useTranslation();
  return (
    <div className="rounded border border-bambu-green/30 bg-bambu-green/5 p-2">
      <p className="mb-1.5 flex items-center gap-1.5 text-bambu-gray">
        <HelpCircle className="h-3 w-3 shrink-0 text-bambu-green" />
        {t('sliceAdvisor.questions')}
      </p>
      <ul className="space-y-2">
        {questions.map((question) => (
          <li key={question.id} role="group" aria-label={question.text}>
            <p className="mb-1 text-white">{question.text}</p>
            <div className="flex flex-wrap gap-1.5">
              {question.options.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  disabled={disabled}
                  onClick={() => onAnswer(question.id, option.id)}
                  className="rounded border border-bambu-green/50 px-2 py-0.5 text-bambu-green hover:bg-bambu-green/15 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {option.label}
                </button>
              ))}
              <button
                type="button"
                disabled={disabled}
                onClick={() => onAnswer(question.id, 'skip')}
                className="px-1.5 py-0.5 text-bambu-gray/80 underline-offset-2 hover:underline disabled:cursor-not-allowed disabled:opacity-50"
              >
                {t('sliceAdvisor.skip')}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
