import { AppShell } from "@/components/shell/app-shell";
import { currentAccount } from "@/lib/session/account";
import { AccountProvider } from "@/lib/session/account-provider";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <AccountProvider account={await currentAccount()}>
      <AppShell>{children}</AppShell>
    </AccountProvider>
  );
}
