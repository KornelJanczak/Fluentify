// @vitest-environment jsdom

import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getApiUrl, getServiceUrl, resolveApiUrl } from "../client";

describe("getApiUrl, getServiceUrl, and resolveApiUrl", () => {
  const originalNextPublicApiUrl = process.env.NEXT_PUBLIC_API_URL;
  const originalNextPublicLangGraphUrl =
    process.env.NEXT_PUBLIC_LANGGRAPH_API_URL;
  const originalBackendUrl = process.env.BACKEND_URL;
  const originalVercel = process.env.VERCEL;

  beforeEach(() => {
    delete process.env.NEXT_PUBLIC_API_URL;
    delete process.env.NEXT_PUBLIC_LANGGRAPH_API_URL;
    delete process.env.BACKEND_URL;
    delete process.env.VERCEL;
    vi.stubGlobal("location", {
      ...window.location,
      hostname: "localhost",
      origin: "http://localhost:3000",
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    if (originalNextPublicApiUrl === undefined) {
      delete process.env.NEXT_PUBLIC_API_URL;
    } else {
      process.env.NEXT_PUBLIC_API_URL = originalNextPublicApiUrl;
    }
    if (originalNextPublicLangGraphUrl === undefined) {
      delete process.env.NEXT_PUBLIC_LANGGRAPH_API_URL;
    } else {
      process.env.NEXT_PUBLIC_LANGGRAPH_API_URL =
        originalNextPublicLangGraphUrl;
    }
    if (originalBackendUrl === undefined) {
      delete process.env.BACKEND_URL;
    } else {
      process.env.BACKEND_URL = originalBackendUrl;
    }
    if (originalVercel === undefined) {
      delete process.env.VERCEL;
    } else {
      process.env.VERCEL = originalVercel;
    }
  });

  it("uses NEXT_PUBLIC_API_URL when configured", () => {
    process.env.NEXT_PUBLIC_API_URL = "https://api.example.com/";
    expect(getApiUrl()).toBe("https://api.example.com");
    expect(resolveApiUrl("/auth/login")).toBe("https://api.example.com/auth/login");
  });

  it("falls back to /api on non-localhost browser origins so Vercel uses same-origin rewrites", () => {
    process.env.NEXT_PUBLIC_API_URL = "   ";
    process.env.BACKEND_URL = "https://internal-backend.vercel.internal";
    vi.stubGlobal("location", {
      ...window.location,
      hostname: "english-ai-tutor.vercel.app",
      origin: "https://english-ai-tutor.vercel.app",
    });

    expect(getApiUrl()).toBe("/api");
    expect(resolveApiUrl("study-chat/123/history")).toBe(
      "/api/study-chat/123/history",
    );
  });

  it("falls back to http://127.0.0.1:8000 on localhost and 127.0.0.1", () => {
    expect(getApiUrl()).toBe("http://127.0.0.1:8000");

    vi.stubGlobal("location", {
      ...window.location,
      hostname: "127.0.0.1",
      origin: "http://127.0.0.1:3000",
    });

    expect(getApiUrl()).toBe("http://127.0.0.1:8000");
    expect(resolveApiUrl("/flashcard-sets")).toBe(
      "http://127.0.0.1:8000/flashcard-sets",
    );
  });

  it("uses BACKEND_URL on the server when window is undefined", () => {
    process.env.BACKEND_URL = "https://backend.service.internal/";
    vi.stubGlobal("window", undefined);

    expect(getApiUrl()).toBe("https://backend.service.internal");
    expect(resolveApiUrl("/health")).toBe(
      "https://backend.service.internal/health",
    );
  });

  it("resolves chatGraph URL from central config locally and on deployed browsers", () => {
    expect(getServiceUrl("chatGraph", { absolute: true })).toBe(
      "http://127.0.0.1:8123",
    );

    process.env.NEXT_PUBLIC_LANGGRAPH_API_URL = "http://127.0.0.1:8123";
    vi.stubGlobal("location", {
      ...window.location,
      hostname: "fluentify-gules.vercel.app",
      origin: "https://fluentify-gules.vercel.app",
    });

    expect(getServiceUrl("chatGraph")).toBe("/chat-graph");
    expect(getServiceUrl("chatGraph", { absolute: true })).toBe(
      "https://fluentify-gules.vercel.app/chat-graph",
    );

    process.env.NEXT_PUBLIC_LANGGRAPH_API_URL = "https://graph.example.com/";
    expect(getServiceUrl("chatGraph", { absolute: true })).toBe(
      "https://graph.example.com",
    );
  });

  it("keeps frontend services.config.json in sync with repo root", () => {
    const frontendConfig = JSON.parse(
      readFileSync(path.resolve(__dirname, "../../../services.config.json"), "utf-8"),
    );
    const rootConfig = JSON.parse(
      readFileSync(path.resolve(__dirname, "../../../../../services.config.json"), "utf-8"),
    );
    expect(frontendConfig).toEqual(rootConfig);
  });

  it("uses VERCEL_URL instead of production URL during Vercel Preview SSR", () => {
    const originalVercelEnv = process.env.VERCEL_ENV;
    const originalVercelUrl = process.env.VERCEL_URL;
    const originalProdUrl = process.env.VERCEL_PROJECT_PRODUCTION_URL;

    try {
      process.env.VERCEL = "1";
      process.env.VERCEL_ENV = "preview";
      process.env.VERCEL_URL = "preview-branch.vercel.app";
      process.env.VERCEL_PROJECT_PRODUCTION_URL = "prod.vercel.app";
      process.env.NEXT_PUBLIC_LANGGRAPH_API_URL = "http://127.0.0.1:8123";
      vi.stubGlobal("window", undefined);

      expect(getServiceUrl("chatGraph", { absolute: true })).toBe(
        "https://preview-branch.vercel.app/chat-graph",
      );
      expect(getServiceUrl("backend")).toBe(
        "https://preview-branch.vercel.app/api",
      );
    } finally {
      if (originalVercelEnv === undefined) delete process.env.VERCEL_ENV;
      else process.env.VERCEL_ENV = originalVercelEnv;
      if (originalVercelUrl === undefined) delete process.env.VERCEL_URL;
      else process.env.VERCEL_URL = originalVercelUrl;
      if (originalProdUrl === undefined)
        delete process.env.VERCEL_PROJECT_PRODUCTION_URL;
      else process.env.VERCEL_PROJECT_PRODUCTION_URL = originalProdUrl;
    }
  });
});
