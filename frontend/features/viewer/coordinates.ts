type Point3 = readonly [number, number, number];

/** Convert project-local metre coordinates from Z-up into Three.js Y-up. */
export function toRenderCoordinates([x, y, z]: Point3): Point3 {
  return [x, z, y === 0 ? 0 : -y];
}
