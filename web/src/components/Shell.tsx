import { useAuth } from "../auth/AuthContext";
import { useLaunch } from "../lti/launch";
import DeskShell from "./DeskShell";
import LaunchedShell from "./LaunchedShell";
import LearnerShell from "./LearnerShell";

/** Learners get the phone layout with tabs; every other role gets the desk layout with a left nav. */
export default function Shell() {
  const { user } = useAuth();
  // Launched from a learning platform (#258): the page alone, without our navigation.
  if (useLaunch()) return <LaunchedShell />;
  const learnerOnly = !!user && user.roles.every((role) => role === "learner");
  return learnerOnly ? <LearnerShell /> : <DeskShell />;
}
