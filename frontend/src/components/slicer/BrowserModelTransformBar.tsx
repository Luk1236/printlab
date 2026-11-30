import { RotateCcw, RotateCw, Scaling } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DEFAULT_MODEL_TRANSFORM, type ModelTransform } from '../../lib/browserSlice';

interface BrowserModelTransformBarProps {
  value: ModelTransform;
  disabled?: boolean;
  onChange: (next: ModelTransform) => void;
}

/**
 * Compact scale & 90°-step rotation bar rendered above browser slicing when
 * `isBrowserEngine` is active, letting users adjust STL/plate orientation
 * without a desktop slicer.
 */
export function BrowserModelTransformBar({ value, disabled = false, onChange }: BrowserModelTransformBarProps) {
  const { i18n } = useTranslation();
  const isDe = i18n.language?.toLowerCase().startsWith('de') ?? false;
  const [open, setOpen] = useState(false);

  const isModified =
    value.scalePercent !== 100 ||
    value.rotateXDeg % 360 !== 0 ||
    value.rotateYDeg % 360 !== 0 ||
    value.rotateZDeg % 360 !== 0;

  const rotateAxis = (axis: 'rotateXDeg' | 'rotateYDeg' | 'rotateZDeg') => {
    onChange({
      ...value,
      [axis]: (value[axis] + 90) % 360,
    });
  };

  return (
    <div className="mb-3 rounded border border-bambu-dark-tertiary bg-bambu-dark/30 p-2.5">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-1.5 text-xs font-medium text-white hover:text-bambu-green transition-colors"
          aria-expanded={open}
        >
          <Scaling className="h-3.5 w-3.5 text-bambu-green" />
          <span>{isDe ? 'Modell anpassen (Skalierung & Drehung)' : 'Model transform (scale & rotation)'}</span>
          {isModified && (
            <span className="rounded bg-bambu-green/15 px-1.5 py-0.5 text-[10px] text-bambu-green">
              {value.scalePercent}% · {value.rotateXDeg}°/{value.rotateYDeg}°/{value.rotateZDeg}°
            </span>
          )}
        </button>
        {isModified && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(DEFAULT_MODEL_TRANSFORM)}
            className="inline-flex items-center gap-1 text-[11px] text-bambu-gray hover:text-white disabled:opacity-50"
          >
            <RotateCcw className="h-3 w-3" />
            {isDe ? 'Reset' : 'Reset'}
          </button>
        )}
      </div>

      {open && (
        <div className="mt-2.5 flex flex-wrap items-center gap-3 border-t border-bambu-dark-tertiary/60 pt-2.5 text-xs">
          <div className="flex items-center gap-1.5">
            <span className="text-bambu-gray">{isDe ? 'Größe:' : 'Scale:'}</span>
            <input
              type="number"
              min={10}
              max={400}
              step={5}
              disabled={disabled}
              value={value.scalePercent}
              onChange={(e) => {
                const parsed = Number(e.target.value);
                if (Number.isFinite(parsed)) {
                  onChange({ ...value, scalePercent: Math.max(10, Math.min(400, Math.round(parsed))) });
                }
              }}
              aria-label={isDe ? 'Skalierung in Prozent' : 'Scale percentage'}
              className="w-16 rounded border border-bambu-dark-tertiary bg-bambu-dark px-1.5 py-0.5 text-white focus:border-bambu-green focus:outline-none"
            />
            <span className="text-bambu-gray">%</span>
            {[50, 100, 150].map((pct) => (
              <button
                key={pct}
                type="button"
                disabled={disabled}
                onClick={() => onChange({ ...value, scalePercent: pct })}
                className={`rounded border px-1.5 py-0.5 text-[11px] transition-colors ${
                  value.scalePercent === pct
                    ? 'border-bambu-green bg-bambu-green/15 text-bambu-green'
                    : 'border-bambu-dark-tertiary text-bambu-gray hover:text-white'
                }`}
              >
                {pct}%
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-bambu-gray">{isDe ? 'Drehen:' : 'Rotate:'}</span>
            {(
              [
                ['rotateXDeg', 'X'],
                ['rotateYDeg', 'Y'],
                ['rotateZDeg', 'Z'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                disabled={disabled}
                onClick={() => rotateAxis(key)}
                className="inline-flex items-center gap-1 rounded border border-bambu-dark-tertiary bg-bambu-dark px-2 py-0.5 text-[11px] text-white hover:border-bambu-green disabled:opacity-50"
              >
                <RotateCw className="h-3 w-3 text-bambu-green" />
                {label} +90° ({value[key]}°)
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
