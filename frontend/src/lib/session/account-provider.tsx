"use client";

import { createContext, useContext, type ReactNode } from "react";

import type { SignedIn } from "./account";

const AccountContext = createContext<SignedIn | null>(null);

/** The signed-in account, read by the server layout, for the user menu and Settings. */
export function AccountProvider({
  account,
  children,
}: {
  account: SignedIn | null;
  children: ReactNode;
}) {
  return (
    <AccountContext.Provider value={account}>
      {children}
    </AccountContext.Provider>
  );
}

/** Null outside the provider or when the token carries no name: the UI then says "Account". */
export const useAccount = () => useContext(AccountContext);
