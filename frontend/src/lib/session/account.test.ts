// @vitest-environment node
import { base64url } from "jose";
import { describe, expect, it } from "vitest";

import { signedInAs } from "./account";

/** An unsigned JWT with these claims: `signedInAs` only decodes. */
const token = (claims: Record<string, unknown>) =>
  [{ alg: "none" }, claims]
    .map((part) => base64url.encode(JSON.stringify(part)))
    .join(".") + ".";

describe("signedInAs", () => {
  it("takes the first name, the full name and the email from the access token", () => {
    expect(
      signedInAs(
        token({
          given_name: "Aino",
          family_name: "Testi",
          name: "Aino Testi",
          email: "aino.testi@example.com",
        }),
      ),
    ).toEqual({
      givenName: "Aino",
      name: "Aino Testi",
      email: "aino.testi@example.com",
    });
  });

  it("shows the email once, in place of a name, when the token carries none", () => {
    expect(signedInAs(token({ email: "x@example.com" }))).toEqual({
      givenName: "x@example.com",
      name: "x@example.com",
      email: null,
    });
  });

  it("is null for a token with neither, or one that isn't a JWT", () => {
    expect(signedInAs(token({ sub: "1", name: " " }))).toBeNull();
    expect(signedInAs("not-a-jwt")).toBeNull();
  });
});
