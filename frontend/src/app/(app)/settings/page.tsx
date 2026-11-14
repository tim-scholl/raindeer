import { accountConsoleUrl } from "@/lib/session/oidc";

import { Settings } from "./settings";

export default function Page() {
  return <Settings consoleUrl={accountConsoleUrl} />;
}
