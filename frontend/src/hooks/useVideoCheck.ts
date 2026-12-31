import { useMutation, useMutationState, type MutationStatus } from "@tanstack/react-query";
import { apiRequest } from "@/api/client";
import type { VideoCheckRequest, VideoCheckResponse } from "@/api/videoCheckTypes";

/** One key for every check, so the page finds a check started before it was (re)mounted. */
export const videoCheckMutationKey = ["video-check"] as const;

export interface VideoCheckRun {
  status: MutationStatus;
  data: VideoCheckResponse | undefined;
  error: unknown;
  /** The link or ID that was submitted, already trimmed. */
  variables: string | undefined;
  submittedAt: number;
}

/**
 * A check's answer, or an error. A 200 with an empty or non-JSON body, or one
 * without a `findings` list, is not a report: shown as one it would read as
 * "no findings", a clean result nobody produced.
 */
export function videoCheckReport(data: unknown): VideoCheckResponse {
  const findings = data && typeof data === "object" ? (data as { findings?: unknown }).findings : undefined;
  if (!Array.isArray(findings)) {
    throw new Error("The video check returned no report, so nothing was checked. Try again.");
  }
  return data as VideoCheckResponse;
}

/**
 * Reads one published video's public data. It spends a few YouTube Data API
 * quota units, so it only runs when asked and a failure is shown rather than
 * retried behind the user's back. Read-only: nothing on YouTube is changed.
 */
export function useVideoCheck() {
  return useMutation<VideoCheckResponse, unknown, string>({
    mutationKey: videoCheckMutationKey,
    retry: false,
    mutationFn: (url) => {
      const body: VideoCheckRequest = { url: url.trim() };
      return apiRequest<unknown>("/api/video-check", { method: "POST", body }).then(videoCheckReport);
    },
  });
}

/**
 * The newest check, from the mutation cache rather than page state: a check
 * still running when the page was left is found on return, so the same quota
 * is not spent twice, and its report is shown when it arrives.
 */
export function useLatestVideoCheck(): VideoCheckRun | null {
  const runs = useMutationState({
    filters: { mutationKey: videoCheckMutationKey },
    select: (mutation): VideoCheckRun => ({
      status: mutation.state.status,
      data: mutation.state.data as VideoCheckResponse | undefined,
      error: mutation.state.error,
      variables: mutation.state.variables as string | undefined,
      submittedAt: mutation.state.submittedAt,
    }),
  });
  return runs.reduce<VideoCheckRun | null>(
    (newest, run) => (run.status !== "idle" && (!newest || run.submittedAt >= newest.submittedAt) ? run : newest),
    null,
  );
}
