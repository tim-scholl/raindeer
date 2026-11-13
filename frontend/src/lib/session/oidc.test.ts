// @vitest-environment node
import { describe, expect, it } from "vitest";

import { loginParameters } from "./oidc";

describe("loginParameters", () => {
  it("asks Keycloak for the app's language", () => {
    expect(loginParameters({ locale: "sv", register: false })).toEqual({
      ui_locales: "sv",
    });
  });

  it("asks for the registration page first with prompt=create (Keycloak 26)", () => {
    expect(loginParameters({ locale: "en", register: true })).toEqual({
      ui_locales: "en",
      prompt: "create",
    });
  });
});
