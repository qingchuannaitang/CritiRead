import type { NextConfig } from "next";

const disableStaticExport = process.env.NEXT_OUTPUT_STANDALONE === "1";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  ...(disableStaticExport ? {} : { output: "export" }),
  images: {
    unoptimized: true,
  },
};

export default nextConfig;
