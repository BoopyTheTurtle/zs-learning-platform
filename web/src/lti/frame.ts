/** True when the app runs inside another page's frame, as a platform embeds a tool. */
export function framed(): boolean {
  try {
    return window.self !== window.top;
  } catch {
    return true; // a cross-origin parent refuses the comparison
  }
}
