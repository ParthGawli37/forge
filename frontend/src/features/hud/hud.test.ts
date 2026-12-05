import { describe, expect, it } from 'vitest'
import { tiltFor } from './hudMode'

describe('tiltFor', () => {
  it('is flat at the centre and leans towards the pointer, clamped', () => {
    expect(tiltFor(50, 50, 100, 100)).toEqual({ rx: 0, ry: 0 })
    expect(tiltFor(100, 0, 100, 100, 4)).toEqual({ rx: 4, ry: 4 })
    expect(tiltFor(500, 500, 100, 100, 4)).toEqual({ rx: -4, ry: 4 })
    expect(tiltFor(1, 1, 0, 0)).toEqual({ rx: 0, ry: 0 })
  })
})
