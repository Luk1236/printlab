import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Box, RotateCcw } from 'lucide-react';
import { api } from '../api/client';
import {
  hasPosition,
  hasRotation,
  normalizeAngle,
  ZERO_POSITION,
  ZERO_ROTATION,
  type ObjectPosition,
  type ObjectPositionMap,
  type ObjectRotationMap,
  type RotationAngles,
} from '../utils/objectRotation';
import { Button } from './Button';
import { ModelViewer, type EditableModelObject } from './ModelViewer';
import { NumberInput } from './NumberInput';
import type { SliceSource } from './SliceModal';

interface SliceObjectOrientationProps {
  source: SliceSource;
  selectedPlateId: number | null;
  sliceAllPlates: boolean;
  rotations: ObjectRotationMap;
  positions: ObjectPositionMap;
  autoOrient: boolean;
  autoArrange: boolean;
  /** Placement is locked by copies of the plate, which the slicer lays out. */
  copiesPlacement?: boolean;
  /** Archive capability already read by the parent; avoids a duplicate fetch. */
  hasSource?: boolean;
  disabled?: boolean;
  onRotationsChange: (rotations: ObjectRotationMap) => void;
  onPositionsChange: (positions: ObjectPositionMap) => void;
}

export function SliceObjectOrientation({
  source,
  selectedPlateId,
  sliceAllPlates,
  rotations,
  positions = {},
  autoOrient = false,
  autoArrange = false,
  copiesPlacement = false,
  hasSource,
  disabled = false,
  onRotationsChange,
  onPositionsChange = () => undefined,
}: SliceObjectOrientationProps) {
  const { t } = useTranslation();
  const [objects, setObjects] = useState<EditableModelObject[]>([]);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [interactionMode, setInteractionMode] = useState<'rotate' | 'move'>('rotate');
  const [url, setUrl] = useState<string | null>(
    source.kind === 'libraryFile' ? api.getLibraryFileDownloadUrl(source.id) : null,
  );
  const [loadError, setLoadError] = useState<string | null>(null);
  const fileType = source.filename.toLowerCase().endsWith('.stl') ? 'stl' : '3mf';

  useEffect(() => {
    let cancelled = false;
    setLoadError(null);
    setObjects([]);
    setSelectedIndex(null);
    if (source.kind === 'libraryFile') {
      setUrl(api.getLibraryFileDownloadUrl(source.id));
    } else if (hasSource === false) {
      // G-code alone is not an editable build-item source. The parent shows
      // the capability note and never normally mounts this editor in that case.
      setUrl(null);
    } else if (hasSource === true) {
      setUrl(api.getSource3mfDownloadUrl(source.id));
    } else {
      setUrl(null);
      // Standalone callers may not have read capabilities yet. Re-slicing uses
      // the source 3MF to preserve the backend's matching build-item indexes;
      // never substitute the G-code archive when no source is available.
      api.getArchiveCapabilities(source.id)
        .then((capabilities) => {
          if (cancelled) return;
          setUrl(capabilities.has_source ? api.getSource3mfDownloadUrl(source.id) : null);
        })
        .catch((error: unknown) => {
          if (!cancelled) setLoadError(error instanceof Error ? error.message : String(error));
        });
    }
    return () => { cancelled = true; };
  }, [source.kind, source.id, hasSource]);

  const activeObjects = useMemo(() => {
    if (sliceAllPlates || selectedPlateId == null || !objects.some((object) => object.plateId != null)) {
      return objects;
    }
    const filtered = objects.filter((object) => object.plateId === selectedPlateId);
    return filtered.length > 0 ? filtered : objects;
  }, [objects, selectedPlateId, sliceAllPlates]);

  useEffect(() => {
    if (selectedIndex != null && activeObjects.some((object) => object.instanceIndex === selectedIndex)) return;
    setSelectedIndex(activeObjects[0]?.instanceIndex ?? null);
  }, [activeObjects, selectedIndex]);

  const changeRotation = (index: number, rotation: RotationAngles) => {
    const next = { ...rotations };
    if (hasRotation(rotation)) next[index] = rotation;
    else delete next[index];
    onRotationsChange(next);
  };

  const changePosition = (index: number, position: ObjectPosition) => {
    const next = { ...positions };
    if (hasPosition(position)) next[index] = position;
    else delete next[index];
    onPositionsChange(next);
  };

  const rotationLocked = disabled || autoOrient;
  const movementLocked = disabled || autoArrange;
  const selectedObject = activeObjects.find((object) => object.instanceIndex === selectedIndex);
  const selectedRotation = (selectedIndex == null ? undefined : rotations[selectedIndex]) ?? ZERO_ROTATION;
  const selectedPosition = (selectedIndex == null ? undefined : positions[selectedIndex]) ?? ZERO_POSITION;
  const objectLabel = (object: EditableModelObject) => object.name
    || t('slice.orientation.objectFallback', { index: object.instanceIndex + 1 });

  return (
    <section className="rounded-md border border-bambu-dark-tertiary bg-bambu-dark/20 p-3" aria-label={t('slice.orientation.title')}>
      <div className="flex items-start justify-between gap-3 mb-3">
        <div>
          <h4 className="text-sm text-white font-medium flex items-center gap-2">
            <Box className="w-4 h-4" />
            {t('slice.orientation.title')}
          </h4>
          <p className="text-xs text-bambu-gray/80 mt-1">{t('slice.orientation.hint')}</p>
        </div>
        {(Object.keys(rotations).length > 0 || Object.keys(positions).length > 0) && (
          <Button variant="secondary" size="sm" disabled={disabled} onClick={() => {
            onRotationsChange({});
            onPositionsChange({});
          }}>
            <RotateCcw className="w-3.5 h-3.5" />
            {t('slice.orientation.resetAll')}
          </Button>
        )}
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(16rem,2fr)]">
        <div className="relative min-h-[400px] overflow-hidden rounded-md border border-bambu-dark-tertiary bg-bambu-dark">
          {loadError ? (
            <div className="absolute inset-0 flex items-center justify-center p-4 text-sm text-red-400" role="alert">
              {t('common.error')}: {loadError}
            </div>
          ) : url ? (
            <ModelViewer
              url={url}
              fileType={fileType}
              selectedPlateId={sliceAllPlates ? null : selectedPlateId}
              geometryEditing
              rotationEditing={!rotationLocked && interactionMode === 'rotate'}
              positionEditing={!movementLocked && interactionMode === 'move'}
              objectRotations={!autoOrient ? rotations : {}}
              objectPositions={!autoArrange ? positions : {}}
              interactionMode={interactionMode}
              selectedInstanceIndex={selectedIndex}
              onSelectInstance={setSelectedIndex}
              onObjectRotationChange={changeRotation}
              onObjectPositionChange={changePosition}
              onEditableObjectsChange={setObjects}
              className="h-[400px]"
            />
          ) : null}
        </div>
        <div className="min-w-0 flex flex-col gap-3">
          <div className="max-h-40 overflow-y-auto flex flex-wrap gap-1.5" aria-label={t('slice.orientation.objects')}>
            {activeObjects.map((object) => (
              <button
                key={object.instanceIndex}
                type="button"
                disabled={disabled}
                onClick={() => setSelectedIndex(object.instanceIndex)}
                aria-pressed={selectedIndex === object.instanceIndex}
                className={`px-2 py-1 rounded text-xs border transition-colors disabled:opacity-50 ${
                  selectedIndex === object.instanceIndex
                    ? 'border-bambu-green bg-bambu-green/20 text-white'
                    : 'border-bambu-dark-tertiary text-bambu-gray hover:text-white'
                }`}
              >
                {objectLabel(object)}
                <span className="ml-1 text-bambu-gray/70">#{object.instanceIndex + 1}</span>
                {(hasRotation(rotations[object.instanceIndex]) || hasPosition(positions[object.instanceIndex])) && (
                  <span className="ml-1 text-bambu-green">●</span>
                )}
              </button>
            ))}
            {activeObjects.length === 0 && !loadError && (
              <p className="text-xs text-bambu-gray" role="status">{t('slice.orientation.empty')}</p>
            )}
          </div>
          {selectedObject && selectedIndex != null && (
            <div className="space-y-3 rounded-md border border-bambu-dark-tertiary p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm text-white truncate" title={objectLabel(selectedObject)}>
                  {objectLabel(selectedObject)}
                </span>
                <button
                  type="button"
                  disabled={disabled || (!hasRotation(rotations[selectedIndex]) && !hasPosition(positions[selectedIndex]))}
                  onClick={() => {
                    changeRotation(selectedIndex, ZERO_ROTATION);
                    changePosition(selectedIndex, ZERO_POSITION);
                  }}
                  className="text-xs text-bambu-gray hover:text-white disabled:opacity-40"
                >
                  {t('slice.orientation.resetObject')}
                </button>
              </div>
              {/* Eine einzelne STL setzt der Slicer immer in die Mitte, Verschieben hätte keine Wirkung */}
              {fileType === '3mf' && <div className="flex gap-2" role="group" aria-label={t('slice.orientation.interactionMode')}>
                <Button
                  variant={interactionMode === 'rotate' ? 'primary' : 'secondary'}
                  size="sm"
                  disabled={rotationLocked}
                  aria-pressed={interactionMode === 'rotate'}
                  onClick={() => setInteractionMode('rotate')}
                >
                  {t('slice.orientation.modeRotate')}
                </Button>
                <Button
                  variant={interactionMode === 'move' ? 'primary' : 'secondary'}
                  size="sm"
                  disabled={movementLocked && !copiesPlacement}
                  aria-pressed={interactionMode === 'move'}
                  onClick={() => setInteractionMode('move')}
                >
                  {t('slice.orientation.modeMove')}
                </Button>
              </div>}
              {rotationLocked && interactionMode === 'rotate' ? (
                <p className="text-xs text-bambu-gray/70">{t('slice.orientation.autoOrientLocked')}</p>
              ) : null}
              {(['x', 'y', 'z'] as const).map((axis) => (
                <div key={`${selectedIndex}-${axis}`} className="grid grid-cols-[1.25rem_minmax(5rem,1fr)_auto_auto] items-center gap-1.5">
                  <label className="uppercase text-xs font-medium text-bambu-gray" htmlFor={`rotation-${selectedIndex}-${axis}`}>
                    {axis}
                  </label>
                  <NumberInput
                    id={`rotation-${selectedIndex}-${axis}`}
                    aria-label={t('slice.orientation.axisLabel', { axis: axis.toUpperCase() })}
                    value={selectedRotation[axis]}
                    integer={false}
                    step={1}
                    fallback={0}
                    disabled={rotationLocked}
                    onChange={(value) => changeRotation(selectedIndex, { ...selectedRotation, [axis]: value })}
                    className="w-full px-2 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-sm"
                  />
                  <button
                    type="button"
                    disabled={rotationLocked}
                    aria-label={t('slice.orientation.rotateMinus', { axis: axis.toUpperCase(), degrees: 90 })}
                    onClick={() => changeRotation(selectedIndex, {
                      ...selectedRotation,
                      [axis]: normalizeAngle(selectedRotation[axis] - 90),
                    })}
                    className="px-2 py-1 rounded border border-bambu-dark-tertiary text-xs text-bambu-gray hover:text-white disabled:opacity-50"
                  >
                    −90°
                  </button>
                  <button
                    type="button"
                    disabled={rotationLocked}
                    aria-label={t('slice.orientation.rotatePlus', { axis: axis.toUpperCase(), degrees: 90 })}
                    onClick={() => changeRotation(selectedIndex, {
                      ...selectedRotation,
                      [axis]: normalizeAngle(selectedRotation[axis] + 90),
                    })}
                    className="px-2 py-1 rounded border border-bambu-dark-tertiary text-xs text-bambu-gray hover:text-white disabled:opacity-50"
                  >
                    +90°
                  </button>
                </div>
              ))}
              {interactionMode === 'move' && (
                <div className="space-y-2 border-t border-bambu-dark-tertiary pt-3">
                  {movementLocked ? (
                    <p className="text-xs text-bambu-gray/70">
                      {t(copiesPlacement && !disabled ? 'slice.orientation.copiesLocked' : 'slice.orientation.autoArrangeLocked')}
                    </p>
                  ) : (
                    (['x', 'y'] as const).map((axis) => (
                      <div key={`${selectedIndex}-position-${axis}`} className="grid grid-cols-[2.5rem_minmax(5rem,1fr)_2.5rem] items-center gap-1.5">
                        <label className="uppercase text-xs font-medium text-bambu-gray" htmlFor={`position-${selectedIndex}-${axis}`}>
                          {axis}
                        </label>
                        <NumberInput
                          id={`position-${selectedIndex}-${axis}`}
                          aria-label={t('slice.orientation.positionAxisLabel', { axis: axis.toUpperCase() })}
                          value={selectedPosition[axis as 'x' | 'y']}
                          integer={false}
                          step={1}
                          fallback={0}
                          disabled={movementLocked}
                          onChange={(value) => changePosition(selectedIndex, { ...selectedPosition, [axis]: value })}
                          className="w-full px-2 py-1.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-white text-sm"
                        />
                        <span className="text-xs text-bambu-gray">{t('slice.orientation.millimetres')}</span>
                      </div>
                    ))
                  )}
                </div>
              )}
              <p className="text-xs text-bambu-gray/70">{t('slice.orientation.degreesHint')}</p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
