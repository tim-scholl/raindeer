// One file per screen area (ADR-0026), so parallel tasks don't edit the same file.
import auth from "./auth.json";
import benefits from "./benefits.json";
import chat from "./chat.json";
import decision from "./decision.json";
import documents from "./documents.json";
import drafts from "./drafts.json";
import errors from "./errors.json";
import file from "./file.json";
import landing from "./landing.json";
import now from "./now.json";
import objects from "./objects.json";
import onboarding from "./onboarding.json";
import provenance from "./provenance.json";
import pwa from "./pwa.json";
import settings from "./settings.json";
import shell from "./shell.json";
import timeline from "./timeline.json";
import whatIf from "./whatIf.json";

const messages = {
  auth,
  benefits,
  chat,
  decision,
  documents,
  drafts,
  errors,
  file,
  landing,
  now,
  objects,
  onboarding,
  provenance,
  pwa,
  settings,
  shell,
  timeline,
  whatIf,
};
export default messages;
