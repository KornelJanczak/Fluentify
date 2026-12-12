"use client";

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import { getAccessToken, getCurrentUserId } from "@/modules/auth/api";
import {
  getStudyChatHistory,
  type Inspector,
  type StudyChatHistoryMessage,
} from "../api";
import { getStreamError, streamStudyChatRun } from "../stream";
import { getStudyChatThreadId } from "../utils/thread";

export type StudyChatMessage = {
  id: string;
  type: "human" | "ai";
  content: string;
  inlineInspector?: Inspector | null;
};

type UseStudyChatResult = {
  messages: StudyChatMessage[];
  isLoading: boolean;
  isHistoryLoading: boolean;
  isReady: boolean;
  error: string;
  sendMessage: (message: string, languageLevel: string) => Promise<void>;
  streamedReplyText: string;
  isStreaming: boolean;
};

function createMessageId(): string {
  return crypto.randomUUID();
}

function mapHistoryToMessages(
  history: StudyChatHistoryMessage[],
): StudyChatMessage[] {
  return history.map((item) => ({
    id: createMessageId(),
    type: item.role === "user" ? "human" : "ai",
    content: item.content,
    inlineInspector: item.inline_inspector,
  }));
}

export function useStudyChat(flashcardSetId: string): UseStudyChatResult {
  const accessToken = useSyncExternalStore(
    () => () => undefined,
    getAccessToken,
    () => null,
  );

  const currentUserId = useMemo(
    () => getCurrentUserId(accessToken ?? undefined),
    [accessToken],
  );

  const calculatedThreadId = useMemo(() => {
    if (!accessToken || !currentUserId) return null;
    return getStudyChatThreadId(currentUserId, flashcardSetId);
  }, [accessToken, currentUserId, flashcardSetId]);

  const [messages, setMessages] = useState<StudyChatMessage[]>([]);
  const [streamedReplyText, setStreamedReplyText] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [historyState, setHistoryState] = useState<{
    flashcardSetId: string;
    messages: StudyChatMessage[];
    error: string;
  } | null>(null);
  const [submitError, setSubmitError] = useState("");
  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let cancelled = false;
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;

    if (!accessToken) {
      return;
    }

    getStudyChatHistory(flashcardSetId, accessToken)
      .then((history) => {
        if (cancelled) return;
        const historyMessages = mapHistoryToMessages(history);
        setMessages(historyMessages);
        setHistoryState({
          flashcardSetId,
          messages: historyMessages,
          error: "",
        });
      })
      .catch((requestError) => {
        if (!cancelled) {
          setMessages([]);
          setHistoryState({
            flashcardSetId,
            messages: [],
            error: getStreamError(requestError),
          });
        }
      });

    return () => {
      cancelled = true;
      abortControllerRef.current?.abort();
    };
  }, [flashcardSetId, accessToken]);

  const isHistoryLoading =
    Boolean(accessToken) && historyState?.flashcardSetId !== flashcardSetId;
  const historyMessages =
    historyState?.flashcardSetId === flashcardSetId
      ? historyState.messages
      : [];
  const error =
    submitError ||
    (historyState?.flashcardSetId === flashcardSetId
      ? historyState.error
      : "") ||
    (!accessToken ? "Sign in before entering the practice room." : "");

  const sendMessage = async (
    rawMessage: string,
    languageLevel: string,
  ): Promise<void> => {
    const message = rawMessage.trim();
    if (
      !message ||
      isHistoryLoading ||
      isStreaming ||
      !accessToken ||
      !calculatedThreadId
    ) {
      return;
    }

    const humanId = createMessageId();
    const assistantId = createMessageId();
    const inspectionRequestId = crypto.randomUUID();
    const abortController = new AbortController();
    abortControllerRef.current = abortController;

    setSubmitError("");
    setStreamedReplyText("");
    setIsStreaming(true);
    setMessages((current) => [
      ...current,
      { id: humanId, type: "human", content: message },
      { id: assistantId, type: "ai", content: "" },
    ]);

    let accumulated = "";

    try {
      await streamStudyChatRun({
        threadId: calculatedThreadId,
        flashcardSetId,
        message,
        languageLevel,
        inspectionRequestId,
        accessToken,
        signal: abortController.signal,
        onToken: (token) => {
          accumulated += token;
          setStreamedReplyText(accumulated);
          setMessages((current) =>
            current.map((item) =>
              item.id === assistantId ? { ...item, content: accumulated } : item,
            ),
          );
        },
        onValues: (values) => {
          if (values.reply) {
            setStreamedReplyText(values.reply);
            setMessages((current) =>
              current.map((item) =>
                item.id === assistantId
                  ? { ...item, content: values.reply ?? item.content }
                  : item,
              ),
            );
          }
          if (values.inline_inspector) {
            setMessages((current) =>
              current.map((item) =>
                item.id === humanId
                  ? { ...item, inlineInspector: values.inline_inspector }
                  : item,
              ),
            );
          }
        },
      });
    } catch (requestError) {
      if (!abortController.signal.aborted) {
        setSubmitError(getStreamError(requestError));
        setMessages((current) =>
          current.filter(
            (item) => item.id !== assistantId || item.content !== "",
          ),
        );
      }
    } finally {
      if (abortControllerRef.current === abortController) {
        abortControllerRef.current = null;
      }
      setIsStreaming(false);
    }
  };

  return {
    messages: isHistoryLoading
      ? []
      : messages.length
        ? messages
        : historyMessages,
    isLoading: isStreaming,
    isHistoryLoading,
    isReady: Boolean(accessToken),
    error,
    sendMessage,
    streamedReplyText,
    isStreaming,
  };
}
