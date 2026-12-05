/** "browser: chrome, firefox" per line becomes {browser: ["chrome", "firefox"]}. */
export function parseParameters(text: string): Record<string, string[]> {
  const params: Record<string, string[]> = {}
  for (const line of text.split('\n')) {
    const at = line.indexOf(':')
    if (at < 1) continue
    params[line.slice(0, at).trim()] = line
      .slice(at + 1)
      .split(',')
      .map((v) => v.trim())
      .filter(Boolean)
  }
  return params
}
