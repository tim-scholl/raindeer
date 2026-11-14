import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const nextConfig: NextConfig = {
  // `next dev` would otherwise write AGENTS.md and CLAUDE.md here; the repo root has its own.
  agentRules: false,
  // The "N" badge `next dev` shows; it covers the mobile bar in screenshots and reviews.
  devIndicators: false,
  // The callback's query holds the authorization code.
  logging: { incomingRequests: { ignore: [/\/auth\/callback/] } },
};

export default createNextIntlPlugin()(nextConfig);
