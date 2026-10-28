import { useAuth } from "../auth/AuthContext";
import DeskShell from "./DeskShell";
import LearnerShell from "./LearnerShell";

/** Learners get the phone layout with tabs; every other role gets the desk layout with a left nav. */
export default function Shell() {
  const { user } = useAuth();
  const learnerOnly = !!user && user.roles.every((role) => role === "learner");
  return learnerOnly ? <LearnerShell /> : <DeskShell />;
}
