/**
 * Split a snippet into plain and matching parts so the page can mark the query terms (the API
 * sends plain text). Latvian words change their endings, so a long term matches by its stem:
 * "pārvietošanās" also marks "pārvietošanos". Short terms must match the word start exactly.
 */
export interface Part {
  text: string;
  match: boolean;
}

function stem(term: string): string {
  return term.length >= 6 ? term.slice(0, -2) : term;
}

function escape(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function highlight(snippet: string | null | undefined, query: string): Part[] {
  if (!snippet) return [];
  const stems = [...new Set(query.toLowerCase().match(/\p{L}[\p{L}\p{N}]*/gu) ?? [])]
    .filter((term) => term.length >= 3)
    .map((term) => escape(stem(term)));
  if (stems.length === 0) return [{ text: snippet, match: false }];
  const pattern = new RegExp(`(?<![\\p{L}\\p{N}])(?:${stems.join("|")})[\\p{L}\\p{N}]*`, "giu");
  const parts: Part[] = [];
  let last = 0;
  for (const m of snippet.matchAll(pattern)) {
    if (m.index > last) parts.push({ text: snippet.slice(last, m.index), match: false });
    parts.push({ text: m[0], match: true });
    last = m.index + m[0].length;
  }
  if (last < snippet.length) parts.push({ text: snippet.slice(last), match: false });
  return parts;
}
