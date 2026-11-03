// One file per screen area (ADR-0026), so parallel tasks don't edit the same file.
import auth from "./auth.json";
import documents from "./documents.json";
import errors from "./errors.json";
import objects from "./objects.json";
import onboarding from "./onboarding.json";
import provenance from "./provenance.json";
import shell from "./shell.json";

const messages = {
  auth,
  documents,
  errors,
  objects,
  onboarding,
  provenance,
  shell,
};
export default messages;
