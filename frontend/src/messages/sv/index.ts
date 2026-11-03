// One file per screen area (ADR-0026), so parallel tasks don't edit the same file.
import errors from "./errors.json";
import shell from "./shell.json";

const messages = { errors, shell };
export default messages;
