// One file per screen area (ADR-0026), so parallel tasks don't edit the same file.
import auth from "./auth.json";
import decision from "./decision.json";
import documents from "./documents.json";
import drafts from "./drafts.json";
import errors from "./errors.json";
import now from "./now.json";
import objects from "./objects.json";
import onboarding from "./onboarding.json";
import provenance from "./provenance.json";
import shell from "./shell.json";
import timeline from "./timeline.json";

const messages = {
  auth,
  decision,
  documents,
  drafts,
  errors,
  now,
  objects,
  onboarding,
  provenance,
  shell,
  timeline,
};
export default messages;
