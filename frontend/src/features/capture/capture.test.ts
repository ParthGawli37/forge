import { describe, expect, it } from 'vitest'
import { buildBugReport, captureFileName, readImageFile } from './capture'

const ctx = {
  notes: 'Pay button does nothing\nClicked Pay twice, no spinner',
  path: '/w/1/projects/2',
  when: new Date('2026-12-05T10:20:30Z'),
  userAgent: 'TestBrowser/1.0',
  width: 1366,
  height: 768,
  dpr: 2,
  fileName: 'forge-capture-2026-12-05-10-20-30.png',
}

describe('buildBugReport', () => {
  it('uses the first line as the title and fills in the environment', () => {
    const md = buildBugReport(ctx)
    expect(md).toContain('## Bug: Pay button does nothing')
    expect(md).toContain('**Where:** /w/1/projects/2')
    expect(md).toContain('**Screen:** 1366×768 @2x')
    expect(md).toContain('Clicked Pay twice, no spinner')
    expect(md).toContain('Attached: forge-capture-2026-12-05-10-20-30.png')
  })
  it('gives placeholders when no notes were written', () => {
    expect(buildBugReport({ ...ctx, notes: '' })).toContain('## Bug: Describe the bug in one line')
  })
})

describe('files', () => {
  it('names captures by time, safe for every file system', () => {
    expect(captureFileName(ctx.when)).toBe('forge-capture-2026-12-05-10-20-30.png')
  })
  it('refuses files that are not images', async () => {
    await expect(readImageFile(new Blob(['x'], { type: 'text/plain' }))).rejects.toThrow('Not an image')
  })
  it('reads images as data URLs', async () => {
    const url = await readImageFile(new Blob([new Uint8Array([137, 80, 78, 71])], { type: 'image/png' }))
    expect(url.startsWith('data:image/png;base64,')).toBe(true)
  })
})
