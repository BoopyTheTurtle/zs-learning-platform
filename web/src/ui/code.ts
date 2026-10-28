/**
 * A learner shows as a short code such as ZS-Q2X9, never as a name. The code derives from the
 * pseudonymous ID: the last four characters, upper case. It identifies nobody outside the system.
 */
export function displayCode(sub: string): string {
  return `ZS-${sub.slice(-4).toUpperCase()}`;
}

/** The Latvian or English text of a content title, falling back to the other language. */
export function localized(title: { lv: string; en: string }, lang: "lv" | "en"): string {
  return title[lang] || title.lv || title.en;
}

/** URL of a lesson or missed-part picture; core stores its path as `<module>/images/<file>`. */
export function pictureUrl(path: string): string {
  return `/v1/content/images/${path.replace("/images/", "/")}`;
}
