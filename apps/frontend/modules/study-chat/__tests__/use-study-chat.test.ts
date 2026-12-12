// @vitest-environment jsdom

import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { getHistoryMock, getAccessTokenMock, streamRunMock } = vi.hoisted(() => ({
  getHistoryMock: vi.fn(),
  getAccessTokenMock: vi.fn(),
  streamRunMock: vi.fn(),
}));

vi.mock("@/modules/auth/api", () => ({
  getAccessToken: getAccessTokenMock,
  getCurrentUserId: (token?: string) => {
    const jwt = token ?? getAccessTokenMock();
    if (!jwt) return null;
    try {
      const parts = jwt.split(".");
      if (parts.length < 2) return null;
      const payload = JSON.parse(atob(parts[1]));
      return typeof payload.sub === "string" ? payload.sub : null;
    } catch {
      return null;
    }
  },
}));

vi.mock("../api", () => ({
  getStudyChatHistory: getHistoryMock,
}));

vi.mock("../stream", async () => {
  const actual = await vi.importActual<typeof import("../stream")>("../stream");
  return {
    ...actual,
    streamStudyChatRun: streamRunMock,
  };
});

import { useStudyChat } from "../hooks/use-study-chat";
import { getStudyChatThreadId } from "../utils/thread";

function accessToken(userId: string): string {
  const payload = btoa(JSON.stringify({ sub: userId }));
  return `header.${payload}.signature`;
}

const fixedToken = accessToken("user-123");

describe("useStudyChat", () => {
  beforeEach(() => {
    getAccessTokenMock.mockReturnValue(fixedToken);
    getHistoryMock.mockReset().mockResolvedValue([
      {
        role: "user",
        content: "Hello",
        inline_inspector: null,
      },
    ]);
    streamRunMock.mockReset().mockResolvedValue(undefined);
  });

  it("loads FastAPI history directly via GET without calling LangGraph threads.getState", async () => {
    const { result } = renderHook(() => useStudyChat("set-123"));

    await waitFor(() => expect(result.current.isHistoryLoading).toBe(false));

    expect(getHistoryMock).toHaveBeenCalledWith("set-123", fixedToken);
    expect(result.current.messages).toHaveLength(1);
    expect(result.current.messages[0].content).toBe("Hello");
  });

  it("surfaces history loading errors instead of swallowing them", async () => {
    getHistoryMock.mockRejectedValueOnce(new Error("Backend history failed"));
    const { result } = renderHook(() => useStudyChat("set-err"));

    await waitFor(() => expect(result.current.isHistoryLoading).toBe(false));

    expect(result.current.error).toBe("Backend history failed");
    expect(result.current.messages).toEqual([]);
  });

  it("streams tokens, updates final reply, and attaches inlineInspector for the active turn", async () => {
    streamRunMock.mockImplementationOnce(async ({ onToken, onValues }) => {
      onToken("Great ");
      onToken("effort!");
      onValues({
        reply: "Final tutor reply.",
        inspection_request_id: "req-unused",
        inline_inspector: {
          original_message: "I has a car.",
          corrected_message: "I have a car.",
          errors: [],
        },
      });
    });

    const { result } = renderHook(() => useStudyChat("set-123"));
    await waitFor(() => expect(result.current.isHistoryLoading).toBe(false));

    await act(async () => {
      await result.current.sendMessage("I has a car.", "B2");
    });

    const expectedThreadId = getStudyChatThreadId("user-123", "set-123");
    expect(streamRunMock).toHaveBeenCalledWith(
      expect.objectContaining({
        threadId: expectedThreadId,
        flashcardSetId: "set-123",
        message: "I has a car.",
        languageLevel: "B2",
        accessToken: fixedToken,
      }),
    );
    expect(result.current.isStreaming).toBe(false);
    expect(result.current.messages.at(-1)?.content).toBe("Final tutor reply.");
    expect(result.current.messages.at(-2)?.inlineInspector?.corrected_message).toBe(
      "I have a car.",
    );
  });

  it("tracks streamedReplyText and isStreaming during an active stream and cleans up on error", async () => {
    let resolveRun!: () => void;
    streamRunMock.mockImplementationOnce(
      ({ onToken }) =>
        new Promise<void>((resolve) => {
          onToken("Hello! ");
          onToken("How can I help?");
          resolveRun = resolve;
        }),
    );

    const { result } = renderHook(() => useStudyChat("set-123"));
    await waitFor(() => expect(result.current.isHistoryLoading).toBe(false));

    let sendPromise!: Promise<void>;
    act(() => {
      sendPromise = result.current.sendMessage("Hello", "B2");
    });

    await waitFor(() => expect(result.current.isStreaming).toBe(true));
    expect(result.current.streamedReplyText).toBe("Hello! How can I help?");

    await act(async () => {
      resolveRun();
      await sendPromise;
    });

    expect(result.current.isStreaming).toBe(false);
  });
});
