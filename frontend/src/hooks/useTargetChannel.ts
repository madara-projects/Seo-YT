import { useCallback, useState } from "react";
import {
  readRememberedTargetChannel,
  rememberTargetChannel,
  type TargetChannelChoice,
} from "@/lib/targetChannel";

/**
 * "This video is for" on a page that has no form of its own (Ideas, Demand).
 * It starts from the choice remembered across pages and remembers every
 * change, because a run of videos is usually for the same channel.
 */
export function useTargetChannelChoice(): [TargetChannelChoice, (next: TargetChannelChoice) => void] {
  const [choice, setChoice] = useState<TargetChannelChoice>(readRememberedTargetChannel);
  const update = useCallback((next: TargetChannelChoice) => {
    setChoice(next);
    rememberTargetChannel(next);
  }, []);
  return [choice, update];
}
