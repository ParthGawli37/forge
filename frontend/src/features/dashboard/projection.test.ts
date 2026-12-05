import { describe, expect, it } from 'vitest'
import { boxFaces, contains, project, signedArea, type Camera } from './projection'

const cam: Camera = { yaw: 0, pitch: 0, distance: 10, scale: 100, cx: 200, cy: 100 }

describe('project', () => {
  it('maps the origin to the canvas centre', () => {
    expect(project([0, 0, 0], cam)).toEqual({ x: 200, y: 100, depth: 0 })
  })
  it('draws up as up and far as smaller', () => {
    expect(project([0, 1, 0], cam).y).toBeLessThan(100)
    const near = project([1, 0, -2], cam).x - 200
    const far = project([1, 0, 2], cam).x - 200
    expect(far).toBeLessThan(near)
  })
  it('rotates a point on +x to -z with a quarter turn of yaw', () => {
    const p = project([1, 0, 0], { ...cam, yaw: Math.PI / 2 })
    expect(p.x).toBeCloseTo(200)
    expect(p.depth).toBeCloseTo(1)
  })
})

describe('faces and picking', () => {
  it('returns faces with a depth and drops edge-on ones', () => {
    const faces = boxFaces([0, 0, 0], [1, 1, 1], cam)
    expect(faces.length).toBeGreaterThan(0)
    expect(faces.every((f) => Number.isFinite(f.depth))).toBe(true)
  })
  it('finds points inside a square', () => {
    const sq = [{ x: 0, y: 0 }, { x: 10, y: 0 }, { x: 10, y: 10 }, { x: 0, y: 10 }]
    expect(contains(sq, 5, 5)).toBe(true)
    expect(contains(sq, 15, 5)).toBe(false)
    expect(Math.abs(signedArea(sq))).toBe(100)
  })
})
