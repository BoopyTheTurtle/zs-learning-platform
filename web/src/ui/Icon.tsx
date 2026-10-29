import type { ReactNode } from "react";

// Contour-line icons drawn from map contours, profiles, and survey marks. Inline, so closed mode
// loads no icon font.
const PATHS: Record<string, ReactNode> = {
  home: (
    <>
      <path d="M3.6 12.3c-.2-4.6 3.4-8.2 8.6-8.4 4.9-.2 8.4 3 8.3 7.6-.1 4.8-3.8 8.5-8.9 8.5-4.6 0-7.8-3.2-8-7.7z" />
      <path d="M7.4 12.1c0-2.7 2.1-4.7 5-4.7 2.7 0 4.6 1.8 4.5 4.4-.1 2.7-2.2 4.4-4.9 4.4-2.6 0-4.6-1.6-4.6-4.1z" />
      <path d="M10.6 12c.1-.9.8-1.5 1.6-1.4.8 0 1.4.7 1.3 1.5-.1.8-.8 1.3-1.6 1.3-.8-.1-1.4-.6-1.3-1.4z" />
    </>
  ),
  play: (
    <>
      <path d="M6.2 12.4c-.3-3.4 2.3-6.3 5.9-6.4 3.3-.1 5.8 2.3 5.8 5.6 0 3.5-2.6 6.3-6.1 6.3-3.1 0-5.4-2.4-5.6-5.5z" />
      <path d="M12 1.8v4.4M12 17.9v4.3M1.8 12h4.4M17.9 12h4.3" />
      <circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none" />
    </>
  ),
  chat: (
    <>
      <path d="M4.4 7.2c1.9-2.9 7.8-3.6 11.6-2.1 3.6 1.4 4.9 4.9 3.3 7.7-1.6 2.8-5.6 4-9.3 3.5l-4.4 3 .9-4.2C3.7 13.4 2.9 9.6 4.4 7.2z" />
      <path d="M8.3 10.3c.9-1.3 3.4-1.6 5.1-.9 1.5.6 2 1.9 1.2 3" />
    </>
  ),
  chart: (
    <>
      <path d="M2.5 18.5c2.1-.4 3.1-2.9 4.9-3 1.6-.1 2.1 1.4 3.5.8 1.9-.8 2.4-5.4 4.6-6.6 1.5-.8 2.3.9 3.6-.4 1-1 1.6-3.1 2.4-4.3" />
      <path d="M2.5 21.3h19" strokeDasharray="1 2.2" />
    </>
  ),
  book: (
    <>
      <path d="M2.5 6.6c2.3-1.6 4.2 1.4 6.8.1 2.7-1.4 4.3-1.6 6.6.3 1.9 1.5 3.6.6 5.6-.6" />
      <path d="M2.5 12c2.6-1.9 4.6 1.5 7.4.2 2.3-1.1 3.9-1.9 6.2-.1 1.9 1.4 3.4.5 5.4-.6" />
      <path d="M2.5 17.4c2.4-1.5 4.4 1.2 7 .2 2.6-1 4.2-1.8 6.5 0 1.9 1.5 3.5.6 5.5-.5" />
    </>
  ),
  back: <path d="M15 5 8 12l7 7" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  shield: (
    <>
      <path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z" />
      <path d="M8 12.5c1.4-1.2 2.6.6 4 0s2.6-1.2 4 0" />
    </>
  ),
  inbox: <path d="M3 13h5l1 3h6l1-3h5M5 5h14l2 8v6H3v-6z" />,
  list: <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />,
  users: (
    <path d="M16 20v-1a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v1M9.5 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM21 20v-1a4 4 0 0 0-3-3.8M15.5 4.2a3.5 3.5 0 0 1 0 6.6" />
  ),
  lock: <path d="M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4" />,
  info: <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5h.01" />,
  send: <path d="M4 12 20 4l-6 16-3-7z" />,
  clock: <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2" />,
  search: <path d="M10.5 18a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15zM16 16l5 5" />,
  layers: <path d="m12 3 9 5-9 5-9-5zM3 13l9 5 9-5" />,
};

export type IconName = keyof typeof PATHS;

export default function Icon({ name, size = 22 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.3}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {PATHS[name]}
    </svg>
  );
}
