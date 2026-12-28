/**
 * "WhatsApp Chat with QA Group.zip" (Android), "WhatsApp Chat - QA Group.zip" (iPhone), or a ZIP that
 * another tool named after the chat. The user can correct it before importing.
 */
export function chatNameFrom(filename: string): string {
  const exported = /^WhatsApp Chat (?:with |- )(.+?)(?: ?\(\d+\))?\.(?:zip|txt)$/i.exec(filename)
  return (exported ?? /^(.+?)(?: ?\(\d+\))?\.zip$/i.exec(filename))?.[1] ?? ''
}
