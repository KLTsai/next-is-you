// The day the app works in. Every supported hospital is in Taiwan, so a day is a
// Taipei day (Asia/Taipei, UTC+8, no daylight saving) whatever the browser's zone
// or locale is. CODING_STANDARDS.md rule 9.

// The Taipei day of `now`, as "YYYY-MM-DD". Reads the parts, not the formatted
// string, so the result does not depend on how a locale orders or separates them.
export function taipeiDay(now = new Date()) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Taipei",
      calendar: "gregory",
      numberingSystem: "latn",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    })
      .formatToParts(now)
      .map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}`;
}
