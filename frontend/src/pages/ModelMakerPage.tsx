import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { AlertTriangle, Loader2, Save, Shapes, Slice, Sparkles } from 'lucide-react';
import { ApiError } from '../api/core';
import { modelMakerApi, type ModelField, type ModelParamValue, type ModelPlan } from '../api/modelMaker';
import { Button } from '../components/Button';
import { Card, CardContent } from '../components/Card';
import { ModelViewer } from '../components/ModelViewer';
import { SliceModal } from '../components/SliceModal';
import { Toggle } from '../components/Toggle';
import { useToast } from '../contexts/ToastContext';

const INPUT =
  'w-full px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-white focus:border-bambu-green focus:outline-none';
const SMALL_THREADS = ['M3', 'M4', 'M5'];
const BUILD_DELAY_MS = 400;

const START: ModelPlan = { generator: 'bolt', params: {} };

/** Fehlercode des Backends → Text; mehrere Codes teilen sich eine Meldung. */
const ERROR_KEYS: Record<string, string> = {
  value: 'value',
  range: 'value',
  text: 'text',
  glyph: 'text',
  ai_off: 'aiOff',
  ai_busy: 'aiBusy',
  ai_failed: 'aiFailed',
  ai_unusable: 'aiUnusable',
  expired: 'expired',
};

function useDelayed<T>(value: T, delay: number): T {
  const [delayed, setDelayed] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDelayed(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return delayed;
}

/** Modell-Werkstatt: Teile beschreiben oder aus Maßen bauen, ansehen, speichern und slicen. */
export function ModelMakerPage() {
  const { t, i18n } = useTranslation();
  const { showToast } = useToast();
  const [text, setText] = useState('');
  const [plan, setPlan] = useState<ModelPlan>(START);
  const [partial, setPartial] = useState(false);
  const [name, setName] = useState('');
  const [saved, setSaved] = useState<{ buildId: string; name: string; id: number; filename: string } | null>(null);
  const [slicing, setSlicing] = useState(false);

  const catalog = useQuery({ queryKey: ['model-maker', 'generators'], queryFn: modelMakerApi.generators });
  const wanted = useDelayed(plan, BUILD_DELAY_MS);
  const build = useQuery({
    queryKey: ['model-maker', 'build', wanted],
    queryFn: () => modelMakerApi.build(wanted),
    placeholderData: keepPreviousData,
    // Der Server behält nur die letzten Vorschauen, ein alter Treffer wäre dort schon weg.
    gcTime: 0,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const model = build.isError ? undefined : build.data;
  const settled = Boolean(model) && !build.isFetching && wanted === plan;

  const free = 'parts' in plan ? plan : null;
  const generator = 'generator' in plan ? plan.generator : null;
  const fields = (generator && catalog.data?.generators[generator]) || [];
  const params = 'params' in plan ? plan.params : {};
  const valueOf = (field: ModelField) => params[field.key] ?? field.default;

  const errorText = (error: Error) => {
    const code = error instanceof ApiError ? error.code : null;
    if (!code?.startsWith('model_maker_')) return error.message;
    const raw = error instanceof ApiError ? String(error.detail?.detail ?? '') : '';
    // „length: 5 – 120“: den internen Namen durch die Beschriftung des Feldes ersetzen.
    const detail = raw.replace(/^[a-z_]+/, (key) => (fields.some((f) => f.key === key) ? t(`modelMaker.fields.${key}`) : key));
    return t(`modelMaker.errors.${ERROR_KEYS[code.slice('model_maker_'.length)] ?? 'build'}`, { detail });
  };

  const show = (next: ModelPlan) => {
    setPlan(next);
    setPartial(false);
    setName('');
  };

  const design = useMutation({
    mutationFn: () => modelMakerApi.plan(text.trim(), free ?? undefined),
    onSuccess: (result) => {
      show(
        'parts' in result
          ? { name: result.name, parts: result.parts }
          : { generator: result.generator, params: result.params },
      );
      setPartial(result.partial);
      setText('');
    },
    onError: (error: Error) => showToast(errorText(error), 'error'),
  });

  const defaultName = () => {
    if (free) return free.name || t('modelMaker.title');
    const size = fields.find((f) => f.key === 'size');
    const length = fields.find((f) => f.key === 'length');
    const label = fields.find((f) => f.key === 'text');
    return [
      t(`modelMaker.generators.${generator}`).replace(/\s*\(.*\)$/, ''),
      size && valueOf(size),
      length && `${valueOf(length)} mm`,
      label && valueOf(label),
    ]
      .filter(Boolean)
      .join(' ');
  };
  const fileName = name.trim() || defaultName();
  const current = saved && saved.buildId === model?.id && saved.name === fileName ? saved : null;

  const save = useMutation<NonNullable<typeof saved>, Error, { slice: boolean }>({
    mutationFn: async () => {
      if (current) return current;
      const buildId = model!.id;
      return { buildId, name: fileName, ...(await modelMakerApi.save(buildId, fileName)) };
    },
    onSuccess: (file, { slice }) => {
      setSaved(file);
      if (slice) setSlicing(true);
      else showToast(t('modelMaker.saved', { name: file.filename }), 'success');
    },
    onError: (error) => {
      showToast(errorText(error), 'error');
      if (error instanceof ApiError && error.code === 'model_maker_expired') build.refetch();
    },
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (text.trim().length >= 3 && !design.isPending) design.mutate();
  };

  const setParam = (key: string, value: ModelParamValue) =>
    generator && setPlan({ generator, params: { ...params, [key]: value } });

  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 });
  const thread = params.size ?? 'M8';

  return (
    <div className="p-4 md:p-6 space-y-5 max-w-6xl mx-auto" data-testid="model-maker-page">
      <div>
        <h1 className="text-2xl font-semibold text-white flex items-center gap-2">
          <Shapes className="w-6 h-6 text-bambu-green" />
          {t('modelMaker.title')}
        </h1>
        <p className="text-bambu-gray mt-1">{t('modelMaker.intro')}</p>
      </div>

      <Card>
        <CardContent>
          <form onSubmit={submit} className="space-y-2">
            <label htmlFor="model-maker-text" className="text-sm text-white">
              {t(free ? 'modelMaker.change' : 'modelMaker.describe')}
            </label>
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                id="model-maker-text"
                className={INPUT}
                value={text}
                maxLength={600}
                placeholder={t(free ? 'modelMaker.changePlaceholder' : 'modelMaker.describePlaceholder')}
                onChange={(e) => setText(e.target.value)}
              />
              <Button type="submit" disabled={text.trim().length < 3 || design.isPending}>
                {design.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                {t('modelMaker.create')}
              </Button>
            </div>
            {design.isPending && <p className="text-xs text-bambu-gray">{t('modelMaker.thinking')}</p>}
            {catalog.data && !catalog.data.ai && (
              <p className="text-xs text-bambu-gray">
                {t('modelMaker.errors.aiOff')}{' '}
                <Link to="/assistant" className="text-bambu-green hover:underline">
                  {t('nav.assistant')}
                </Link>
              </p>
            )}
            {partial && (
              <p className="text-xs text-yellow-500 flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                {t('modelMaker.partial')}
              </p>
            )}
          </form>
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <Card>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-2" role="group" aria-label={t('modelMaker.pick')}>
              {Object.keys(catalog.data?.generators ?? {}).map((id) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={id === generator}
                  onClick={() => show({ generator: id, params: {} })}
                  className={`px-3 py-1.5 rounded-lg border text-sm transition-colors ${
                    id === generator
                      ? 'border-bambu-green bg-bambu-green/20 text-white'
                      : 'border-bambu-dark-tertiary text-bambu-gray hover:text-white'
                  }`}
                >
                  {t(`modelMaker.generators.${id}`)}
                </button>
              ))}
            </div>
            {catalog.isError && <p className="text-sm text-red-400">{catalog.error.message}</p>}

            {free && (
              <p className="text-sm text-yellow-500 flex items-start gap-1.5">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                {t('modelMaker.aiCheck')}
              </p>
            )}

            <div className="grid grid-cols-2 gap-3">
              {fields.map((field) => {
                const id = `model-maker-${field.key}`;
                const label = t(`modelMaker.fields.${field.key}`);
                if (field.type === 'bool') {
                  return (
                    <label key={field.key} className="flex items-center justify-between gap-2 text-sm text-white">
                      {label}
                      <Toggle checked={Boolean(valueOf(field))} onChange={(value) => setParam(field.key, value)} />
                    </label>
                  );
                }
                return (
                  <div key={field.key} className={field.type === 'text' ? 'col-span-2' : ''}>
                    <label htmlFor={id} className="block text-sm text-white mb-1">
                      {label}
                      {field.type === 'number' && ' (mm)'}
                    </label>
                    {field.type === 'choice' ? (
                      <select
                        id={id}
                        className={INPUT}
                        value={String(valueOf(field))}
                        onChange={(e) => setParam(field.key, e.target.value)}
                      >
                        {field.options?.map((option) => (
                          <option key={option}>{option}</option>
                        ))}
                      </select>
                    ) : (
                      <input
                        id={id}
                        type={field.type}
                        className={INPUT}
                        value={String(valueOf(field))}
                        min={field.min}
                        max={field.max}
                        step={field.type === 'number' ? 'any' : undefined}
                        maxLength={field.type === 'text' ? field.max : undefined}
                        // Leeres Zahlenfeld bleibt beim Tippen leer; der Server lehnt es dann ab.
                        onChange={(e) =>
                          setParam(
                            field.key,
                            field.type === 'number' && e.target.value !== '' ? Number(e.target.value) : e.target.value,
                          )
                        }
                      />
                    )}
                  </div>
                );
              })}
            </div>
            {(generator === 'bolt' || generator === 'nut') && SMALL_THREADS.includes(String(thread)) && (
              <p className="text-xs text-bambu-gray">{t('modelMaker.smallThread')}</p>
            )}

            <div>
              <label htmlFor="model-maker-name" className="block text-sm text-white mb-1">
                {t('modelMaker.name')}
              </label>
              <input
                id="model-maker-name"
                className={INPUT}
                value={name}
                maxLength={100}
                placeholder={defaultName()}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => save.mutate({ slice: true })} disabled={!settled || save.isPending}>
                <Slice className="w-4 h-4" />
                {t('modelMaker.saveSlice')}
              </Button>
              <Button
                variant="secondary"
                onClick={() => save.mutate({ slice: false })}
                disabled={!settled || save.isPending || Boolean(current)}
              >
                <Save className="w-4 h-4" />
                {t('modelMaker.save')}
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="space-y-2">
            <div className="h-[22rem] lg:h-[32rem] relative">
              {model && <ModelViewer key={model.id} url={modelMakerApi.stlUrl(model.id)} fileType="stl" className="w-full h-full" />}
              {build.isFetching && (
                <Loader2 className="w-5 h-5 animate-spin text-bambu-green absolute top-3 right-3" aria-hidden />
              )}
              {build.isError && (
                <p role="alert" className="text-sm text-red-400 p-4">
                  {errorText(build.error)}
                </p>
              )}
            </div>
            {model && (
              <p className="text-sm text-bambu-gray" data-testid="model-maker-info">
                {model.size.map((v) => number.format(v)).join(' × ')} mm · {number.format(model.volume_cm3)} cm³
              </p>
            )}
            {free && model && model.pieces > 1 && (
              <p className="text-sm text-yellow-500">{t('modelMaker.pieces', { number: model.pieces })}</p>
            )}
          </CardContent>
        </Card>
      </div>

      {slicing && saved && (
        <SliceModal
          source={{ kind: 'libraryFile', id: saved.id, filename: saved.filename }}
          onClose={() => setSlicing(false)}
        />
      )}
    </div>
  );
}
