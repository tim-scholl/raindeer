// One file per screen area (ADR-0026), so parallel tasks don't edit the same file.
import auth from "./auth.json";
import errors from "./errors.json";
import objects from "./objects.json";
import provenance from "./provenance.json";
import shell from "./shell.json";

const messages = { auth, errors, objects, provenance, shell };
export default messages;
