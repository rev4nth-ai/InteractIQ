/**
 * Read a CSV file the way Excel writes it. Excel saves accents in the old Windows encoding
 * unless "CSV UTF-8" is chosen, and reading that as UTF-8 would damage names.
 */
export function decodeCsv(bytes: ArrayBuffer): string {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

export const readCsv = async (file: File) => decodeCsv(await file.arrayBuffer());
