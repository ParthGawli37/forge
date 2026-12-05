/** Minimal 3D maths for the bar chart: rotate around Y (yaw) then X (pitch), then perspective. */
export type Vec3 = [number, number, number]
export type Camera = { yaw: number; pitch: number; distance: number; scale: number; cx: number; cy: number }
export type Projected = { x: number; y: number; depth: number }

export function project([x, y, z]: Vec3, cam: Camera): Projected {
  const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw)
  const x1 = x * cy - z * sy
  const z1 = x * sy + z * cy
  const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch)
  const y2 = y * cp - z1 * sp
  const z2 = y * sp + z1 * cp
  const f = cam.distance / (cam.distance + z2)
  return { x: cam.cx + x1 * f * cam.scale, y: cam.cy - y2 * f * cam.scale, depth: z2 }
}

export type Face = { points: Projected[]; depth: number; shade: number }

/** The visible faces of an axis-aligned box, each with an average depth for painter's sorting. */
export function boxFaces(min: Vec3, max: Vec3, cam: Camera): Face[] {
  const [x0, y0, z0] = min
  const [x1, y1, z1] = max
  const v = (x: number, y: number, z: number) => project([x, y, z], cam)
  const quads: [Projected[], number][] = [
    [[v(x0, y1, z0), v(x1, y1, z0), v(x1, y1, z1), v(x0, y1, z1)], 1.0], // top
    [[v(x0, y0, z0), v(x1, y0, z0), v(x1, y1, z0), v(x0, y1, z0)], 0.78], // front (-z)
    [[v(x0, y0, z1), v(x1, y0, z1), v(x1, y1, z1), v(x0, y1, z1)], 0.78], // back (+z)
    [[v(x0, y0, z0), v(x0, y0, z1), v(x0, y1, z1), v(x0, y1, z0)], 0.6], // left
    [[v(x1, y0, z0), v(x1, y0, z1), v(x1, y1, z1), v(x1, y1, z0)], 0.6], // right
  ]
  return quads
    .filter(([pts]) => signedArea(pts) !== 0)
    .map(([points, shade]) => ({ points, shade, depth: points.reduce((d, p) => d + p.depth, 0) / 4 }))
}

export function signedArea(pts: { x: number; y: number }[]): number {
  let a = 0
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i], q = pts[(i + 1) % pts.length]
    a += p.x * q.y - q.x * p.y
  }
  return a / 2
}

/** Ray-casting point-in-polygon test, used for hover picking. */
export function contains(pts: { x: number; y: number }[], x: number, y: number): boolean {
  let inside = false
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const a = pts[i], b = pts[j]
    if (a.y > y !== b.y > y && x < ((b.x - a.x) * (y - a.y)) / (b.y - a.y) + a.x) inside = !inside
  }
  return inside
}
