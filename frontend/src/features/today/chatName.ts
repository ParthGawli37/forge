/** "WhatsApp Chat with QA Group.zip" (Android) and "WhatsApp Chat - QA Group.zip" (iPhone). */
export function chatNameFrom(filename: string): string {
  return /^WhatsApp Chat (?:with |- )(.+?)(?: ?\(\d+\))?\.(?:zip|txt)$/i.exec(filename)?.[1] ?? ''
}
