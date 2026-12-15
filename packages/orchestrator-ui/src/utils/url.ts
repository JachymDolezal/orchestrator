/**
 * Strip any hallucinated domain an LLM may have prepended (e.g. https://workforcehub.com/hr/…)
 * and fix bare relative paths that are missing a leading slash (e.g. hr/employee/… → /hr/employee/…).
 *
 * Pass the raw href from a markdown link and get back a clean internal path.
 */
export function normalizeInternalPath(rawHref: string): string {
  let href = rawHref
  try {
    href = new URL(rawHref).pathname
  } catch {
    // rawHref is already a relative path — leave it as-is
  }
  if (/^[a-z]/.test(href) && !href.startsWith('//')) {
    href = '/' + href
  }
  return href
}
