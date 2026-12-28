export interface RotationAngles {
  x: number;
  y: number;
  z: number;
}

export const ZERO_ROTATION: Readonly<RotationAngles> = Object.freeze({ x: 0, y: 0, z: 0 });

export type ObjectRotationMap = Readonly<Record<number, RotationAngles>>;

export interface ObjectPosition {
  x: number;
  y: number;
}

export type ObjectPositionMap = Readonly<Record<number, ObjectPosition>>;

export const ZERO_POSITION: Readonly<ObjectPosition> = Object.freeze({ x: 0, y: 0 });

/** Lightweight placement-state helpers shared by the dialog and lazy editor. */
/** Beide Änderungen je Objekt als ``object_rotations`` für den Slice-Auftrag. */
export function objectEdits(rotations: ObjectRotationMap, positions: ObjectPositionMap, ignorePositions: boolean) {
  const indexes = new Set([...Object.keys(rotations), ...Object.keys(positions)].map(Number));
  return [...indexes]
    .sort((a, b) => a - b)
    .flatMap((index) => {
      const rotation = rotations[index];
      const moved = !ignorePositions && hasPosition(positions[index]);
      if (!hasRotation(rotation) && !moved) return [];
      return [
        {
          instance_index: index,
          x: rotation?.x ?? 0,
          y: rotation?.y ?? 0,
          z: rotation?.z ?? 0,
          ...(moved ? { translate_x_mm: positions[index].x, translate_y_mm: positions[index].y } : {}),
        },
      ];
    });
}

export function hasPosition(position: ObjectPosition | undefined): boolean {
  return Boolean(position && (position.x !== 0 || position.y !== 0));
}

export function hasRotation(rotation: RotationAngles | undefined): boolean {
  return Boolean(rotation && (rotation.x !== 0 || rotation.y !== 0 || rotation.z !== 0));
}
