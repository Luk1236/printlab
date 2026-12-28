import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SliceObjectOrientation } from '../../components/SliceObjectOrientation';
import type { EditableModelObject } from '../../components/ModelViewer';
import type { SliceRequest } from '../../api/client';
import type { ObjectPosition, ObjectPositionMap, ObjectRotationMap, RotationAngles } from '../../utils/objectRotation';

interface ViewerProps {
  url: string;
  fileType?: string;
  objectRotations: ObjectRotationMap;
  objectPositions: ObjectPositionMap;
  geometryEditing: boolean;
  rotationEditing: boolean;
  positionEditing: boolean;
  interactionMode: 'rotate' | 'move';
  selectedInstanceIndex: number | null;
  onSelectInstance: (index: number) => void;
  onObjectRotationChange: (index: number, rotation: RotationAngles) => void;
  onObjectPositionChange: (index: number, position: ObjectPosition) => void;
  onEditableObjectsChange: (objects: EditableModelObject[]) => void;
}

const viewerMock = vi.hoisted(() => ({ props: null as ViewerProps | null }));
vi.mock('../../components/ModelViewer', () => ({
  ModelViewer: (props: ViewerProps) => {
    viewerMock.props = props;
    return <div data-testid="orientation-viewer" />;
  },
}));

const apiMocks = vi.hoisted(() => ({
  getLibraryFileDownloadUrl: vi.fn(() => '/api/v1/library/files/100/download'),
  getArchiveCapabilities: vi.fn(),
  getSource3mfDownloadUrl: vi.fn(() => '/api/v1/archives/42/source-3mf'),
  getArchiveDownload: vi.fn(() => '/api/v1/archives/42/download'),
}));
vi.mock('../../api/client', () => ({ api: apiMocks }));
const { getLibraryFileDownloadUrl } = apiMocks;

interface HarnessProps {
  plate?: number | null;
  all?: boolean;
  autoOrient?: boolean;
  autoArrange?: boolean;
  filename?: string;
  initialRotations?: ObjectRotationMap;
  initialPositions?: ObjectPositionMap;
  archive?: boolean;
  hasSource?: boolean;
}

function Harness({
  plate = 1,
  all = false,
  autoOrient = false,
  autoArrange = false,
  filename = 'copies.3mf',
  initialRotations = {},
  initialPositions = {},
  archive = false,
  hasSource,
}: HarnessProps) {
  const [rotations, setRotations] = useState<ObjectRotationMap>(initialRotations);
  const [positions, setPositions] = useState<ObjectPositionMap>(initialPositions);
  return (
    <>
      <output data-testid="rotation-state">{JSON.stringify(rotations)}</output>
      <output data-testid="position-state">{JSON.stringify(positions)}</output>
      <SliceObjectOrientation
        source={archive
          ? { kind: 'archive', id: 42, filename }
          : { kind: 'libraryFile', id: 100, filename }}
        selectedPlateId={plate}
        sliceAllPlates={all}
        rotations={rotations}
        positions={positions}
        autoOrient={autoOrient}
        autoArrange={autoArrange}
        hasSource={hasSource}
        onRotationsChange={setRotations}
        onPositionsChange={setPositions}
      />
    </>
  );
}

const instances: EditableModelObject[] = [
  { instanceIndex: 0, name: 'Cube', plateId: 1 },
  { instanceIndex: 1, name: 'Cube', plateId: 1 },
];

function rotationState(): ObjectRotationMap {
  return JSON.parse(screen.getByTestId('rotation-state').textContent || '{}');
}

function positionState(): ObjectPositionMap {
  return JSON.parse(screen.getByTestId('position-state').textContent || '{}');
}

describe('SliceObjectOrientation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    viewerMock.props = null;
    getLibraryFileDownloadUrl.mockReturnValue('/api/v1/library/files/100/download');
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('selects duplicate mesh instances independently for numeric and handle edits', () => {
    render(<Harness />);
    act(() => viewerMock.props!.onEditableObjectsChange(instances));

    expect(screen.getAllByRole('button', { name: /Cube/ })).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: /Cube #2/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Rotate X by +90 degrees' }));
    expect(rotationState()).toEqual({ 1: { x: 90, y: 0, z: 0 } });

    // An edit originating at TransformControls follows the same controlled
    // state path as the numeric buttons, without being applied twice.
    act(() => viewerMock.props!.onObjectRotationChange(1, { x: 90, y: 15, z: 0 }));
    expect(rotationState()).toEqual({ 1: { x: 90, y: 15, z: 0 } });
    expect(viewerMock.props!.objectRotations).toEqual({ 1: { x: 90, y: 15, z: 0 } });

    fireEvent.click(screen.getByRole('button', { name: 'Reset object' }));
    expect(rotationState()).toEqual({});
  });

  it('keeps original instance indexes when a plate filter changes the visible list', () => {
    render(<Harness plate={2} />);
    act(() => viewerMock.props!.onEditableObjectsChange([
      { instanceIndex: 0, name: 'First', plateId: 1 },
      { instanceIndex: 8, name: 'Second', plateId: 2 },
    ]));

    expect(screen.queryByRole('button', { name: /First/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Rotate X by +90 degrees' }));
    expect(rotationState()).toEqual({ 8: { x: 90, y: 0, z: 0 } });
  });

  it('retains edits across plates when slicing the whole project', () => {
    render(<Harness plate={1} all />);
    act(() => viewerMock.props!.onEditableObjectsChange([
      { instanceIndex: 0, name: 'First', plateId: 1 },
      { instanceIndex: 8, name: 'Second', plateId: 2 },
    ]));

    fireEvent.click(screen.getByRole('button', { name: /Second #9/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Rotate Z by +90 degrees' }));
    expect(rotationState()).toEqual({ 8: { x: 0, y: 0, z: 90 } });
    fireEvent.click(screen.getByRole('button', { name: 'Reset all changes' }));
    expect(rotationState()).toEqual({});
  });

  it('moves an independent instance by exact millimetre values', () => {
    render(<Harness />);
    act(() => viewerMock.props!.onEditableObjectsChange(instances));
    fireEvent.click(screen.getByRole('button', { name: 'Move' }));
    fireEvent.click(screen.getByRole('button', { name: /Cube #2/ }));
    fireEvent.change(screen.getByLabelText('Position X (mm)'), { target: { value: '12.5' } });
    fireEvent.change(screen.getByLabelText('Position Y (mm)'), { target: { value: '-8' } });

    expect(positionState()).toEqual({ 1: { x: 12.5, y: -8 } });
    act(() => viewerMock.props!.onObjectPositionChange(1, { x: 10, y: 20 }));
    expect(positionState()).toEqual({ 1: { x: 10, y: 20 } });
    fireEvent.click(screen.getByRole('button', { name: 'Rotate X by +90 degrees' }));
    expect(rotationState()).toEqual({ 1: { x: 90, y: 0, z: 0 } });
    expect(viewerMock.props!.objectRotations).toEqual({ 1: { x: 90, y: 0, z: 0 } });
    fireEvent.click(screen.getByRole('button', { name: 'Reset object' }));
    expect(positionState()).toEqual({});
    expect(rotationState()).toEqual({});
  });

  it('locks only the controls owned by the corresponding automatic option', () => {
    render(<Harness autoOrient autoArrange={false} />);
    act(() => viewerMock.props!.onEditableObjectsChange(instances));

    expect(screen.getByLabelText('X rotation in degrees')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Rotate' })).toBeDisabled();
    expect(viewerMock.props!.geometryEditing).toBe(true);
    expect(viewerMock.props!.rotationEditing).toBe(false);
    expect(viewerMock.props!.positionEditing).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Move' }));
    expect(viewerMock.props!.rotationEditing).toBe(false);
    expect(viewerMock.props!.positionEditing).toBe(true);
    expect(screen.getByLabelText('Position X (mm)')).toBeEnabled();
  });

  it('keeps automatic translation controls disabled while rotation remains editable', () => {
    render(<Harness autoArrange />);
    act(() => viewerMock.props!.onEditableObjectsChange(instances));
    expect(screen.getByRole('button', { name: 'Move' })).toBeDisabled();
    expect(screen.getByLabelText('X rotation in degrees')).toBeEnabled();
  });

  it('does not substitute G-code when the archive has no source', async () => {
    vi.useFakeTimers();
    render(<Harness archive hasSource={false} autoArrange />);

    await act(async () => { await vi.advanceTimersByTimeAsync(800); });
    expect(apiMocks.getArchiveCapabilities).not.toHaveBeenCalled();
    expect(apiMocks.getArchiveDownload).not.toHaveBeenCalled();
    expect(screen.queryByTestId('orientation-viewer')).toBeNull();
  });

});
