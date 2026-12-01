import { Outlet } from "react-router-dom";

/**
 * The layout of launched mode (#258): the page alone. The platform that opened the app owns the
 * navigation, the sign-out, and the language, so the app shows none of its own.
 */
export default function LaunchedShell() {
  return (
    <main className="launched-main">
      <Outlet />
    </main>
  );
}
