import type { NextConfig } from "next";

const config: NextConfig = {
  // Keep development server startup from generating repo instruction files.
  agentRules: false,
};

export default config;
