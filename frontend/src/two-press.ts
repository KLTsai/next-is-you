// A button that cannot be undone takes two presses (#241, #252). A second press
// this soon after the first is the same gesture, such as a double tap, so it is
// ignored.
const SECOND_PRESS_AFTER_MS = 600;

export function createTwoPress() {
  let armedAt = Number.NEGATIVE_INFINITY;
  return {
    /** The first press: the confirm step is now shown. */
    arm(): void {
      armedAt = performance.now();
    },
    tooSoon: (): boolean => performance.now() - armedAt < SECOND_PRESS_AFTER_MS,
  };
}
