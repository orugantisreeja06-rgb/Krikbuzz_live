import type { NextConfig } from "next";

if (process.env.NODE_ENV === "production") {
  const apiUrl = process.env.NEXT_PUBLIC_API_URL;
  const websocketUrl = process.env.NEXT_PUBLIC_WS_URL;

  if (!apiUrl || !websocketUrl) {
    throw new Error(
      "Production builds require NEXT_PUBLIC_API_URL and NEXT_PUBLIC_WS_URL.",
    );
  }

  try {
    const apiOrigin = new URL(apiUrl);
    const websocketOrigin = new URL(websocketUrl);
    if (
      apiOrigin.protocol !== "https:" ||
      apiOrigin.hostname.includes("*") ||
      apiOrigin.pathname !== "/" ||
      apiOrigin.search ||
      apiOrigin.hash ||
      apiOrigin.username ||
      apiOrigin.password
    ) {
      throw new Error("NEXT_PUBLIC_API_URL must be an HTTPS origin.");
    }
    if (
      websocketOrigin.protocol !== "wss:" ||
      websocketOrigin.hostname.includes("*") ||
      websocketOrigin.pathname !== "/" ||
      websocketOrigin.search ||
      websocketOrigin.hash ||
      websocketOrigin.username ||
      websocketOrigin.password
    ) {
      throw new Error("NEXT_PUBLIC_WS_URL must be a WSS origin.");
    }
  } catch (error) {
    if (error instanceof Error && error.message.startsWith("NEXT_PUBLIC_")) {
      throw error;
    }
    throw new Error(
      "NEXT_PUBLIC_API_URL and NEXT_PUBLIC_WS_URL must be absolute origins.",
    );
  }
}

const nextConfig: NextConfig = {
  reactStrictMode: true,
};

export default nextConfig;
