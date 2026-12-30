import { beforeEach, describe, expect, it } from "vitest";
import {
  DEFAULT_TARGET_CHANNEL,
  channelScopeNote,
  readRememberedTargetChannel,
  rememberTargetChannel,
  runChannelChip,
  targetChannelBlocker,
  targetChannelOfBrief,
  targetChannelValue,
} from "./targetChannel";

describe("remembered target channel", () => {
  beforeEach(() => localStorage.clear());

  it("starts from the connected channel", () => {
    expect(readRememberedTargetChannel()).toEqual({ target_channel_mode: "connected", target_channel: "" });
  });

  it("remembers another channel by name, and keeps the name when switching back", () => {
    rememberTargetChannel({ target_channel_mode: "other", target_channel: "  Therla Bro Facts " });
    expect(readRememberedTargetChannel()).toEqual({ target_channel_mode: "other", target_channel: "Therla Bro Facts" });
    rememberTargetChannel({ target_channel_mode: "connected", target_channel: "Therla Bro Facts" });
    expect(readRememberedTargetChannel()).toEqual({ target_channel_mode: "connected", target_channel: "Therla Bro Facts" });
  });

  it("ignores a damaged stored value", () => {
    localStorage.setItem("win-engine-target-channel", "{not json");
    expect(readRememberedTargetChannel().target_channel_mode).toBe("connected");
    localStorage.setItem("win-engine-target-channel", JSON.stringify({ target_channel_mode: "everyone" }));
    expect(readRememberedTargetChannel().target_channel_mode).toBe("connected");
  });
});

describe("targetChannelValue", () => {
  it('sends "" for the connected channel, even with a name left in the field', () => {
    expect(targetChannelValue({ target_channel_mode: "connected", target_channel: "Therla Bro Facts" })).toBe("");
    expect(targetChannelValue({})).toBe("");
  });

  it("sends the other channel's name, trimmed", () => {
    expect(targetChannelValue({ target_channel_mode: "other", target_channel: "  Therla Bro Facts " })).toBe("Therla Bro Facts");
  });
});

describe("channelScopeNote", () => {
  it("says the history was applied, and to which channel", () => {
    expect(channelScopeNote({ channel_scope: "connected", target_channel: "" }, "Kind of Lost")).toEqual({
      applied: true,
      text: "Channel history: applied (Kind of Lost)",
      detail: "",
    });
    // The channel's name as the run saved it wins over whichever channel is connected now.
    expect(
      channelScopeNote({ channel_scope: "connected", target_channel: "", channel_title: "Kind of Lost" }, "Another One")?.text,
    ).toBe("Channel history: applied (Kind of Lost)");
  });

  it("uses the run's own line and reason when it saved them (generation_trace.channel_history)", () => {
    // As strategy_engine.channel_history_trace writes it for another channel.
    const trace = {
      scope: "other",
      applied: false,
      target_channel: "Therla Bro Facts",
      channel_title: "Therla Bro Facts",
      channel_id: "",
      label: "Channel history: not applied (other channel: Therla Bro Facts)",
      reason:
        "This package is for another channel (Therla Bro Facts), not the connected one. The connected channel's video results, title examples and upload history describe a different audience, so none of them were used.",
      evidence_status: "other_channel_not_applied",
    };
    expect(channelScopeNote({ channel_scope: "other", target_channel: "Therla Bro Facts" }, "Kind of Lost", trace)).toEqual({
      applied: false,
      text: "Channel history: not applied (other channel: Therla Bro Facts)",
      detail: trace.reason,
    });
    expect(
      channelScopeNote({ channel_scope: "connected" }, "", {
        scope: "connected",
        applied: true,
        label: "Channel history: applied (Kind of Lost).",
        reason: "This package is for the connected channel, so its own video results and earlier titles were consulted.",
      }),
    ).toMatchObject({ applied: true, text: "Channel history: applied (Kind of Lost)" });
  });

  it("never reads a label as applied for another channel, and says nothing for a scope it does not know", () => {
    expect(channelScopeNote({ channel_scope: "other" }, "", { scope: "other", applied: true, label: "Channel history: applied" })?.applied).toBe(false);
    expect(channelScopeNote({ channel_scope: "connected" }, "", { scope: "connected", applied: false, label: "Channel history: none" })?.applied).toBe(false);
    expect(channelScopeNote({ channel_scope: "shared" }, "Kind of Lost")).toBeNull();
    expect(channelScopeNote({}, "Kind of Lost", { scope: "borrowed", label: "Channel history: applied" })).toBeNull();
  });

  it("says it was not applied for another channel, naming both", () => {
    expect(channelScopeNote({ channel_scope: "other", target_channel: "Therla Bro Facts" }, "Kind of Lost")).toEqual({
      applied: false,
      text: "Channel history: not applied: this video is for Therla Bro Facts, and this tool only has history for Kind of Lost",
      detail: "",
    });
  });

  it("still reads when the connected channel's name is unknown", () => {
    expect(channelScopeNote({ channel_scope: "other", target_channel: "Therla Bro Facts" }, "")?.text).toBe(
      "Channel history: not applied: this video is for Therla Bro Facts, and this tool only has history for your connected channel",
    );
    expect(channelScopeNote({ channel_scope: "connected" }, null)?.text).toBe("Channel history: applied (your connected channel)");
  });

  it("says so when no channel is connected, and nothing for a run that recorded no scope", () => {
    expect(channelScopeNote({ channel_scope: "none_connected" }, "")).toEqual({
      applied: false,
      text: "Channel history: not applied: no channel is connected, so this tool has no history to use",
      detail: "",
    });
    expect(channelScopeNote({}, "Kind of Lost")).toBeNull();
    expect(channelScopeNote(undefined, "Kind of Lost")).toBeNull();
  });
});

describe("the channel a package is asked for", () => {
  it("blocks only another channel that has no name", () => {
    expect(targetChannelBlocker({ target_channel_mode: "other", target_channel: "  " })).toBe(
      "Name the channel this video is for, or choose your connected channel.",
    );
    expect(targetChannelBlocker({ target_channel_mode: "other", target_channel: "Therla Bro Facts" })).toBeNull();
    expect(targetChannelBlocker({ target_channel_mode: "connected", target_channel: "" })).toBeNull();
    expect(targetChannelBlocker({})).toBeNull();
  });

  it("reads the choice a saved package was written with", () => {
    expect(targetChannelOfBrief({ channel_scope: "other", target_channel: " Therla Bro Facts " })).toEqual({
      target_channel_mode: "other",
      target_channel: "Therla Bro Facts",
    });
    // Anything but a named other channel is the connected one.
    expect(targetChannelOfBrief({ channel_scope: "connected", target_channel: "Kind of Lost" })).toEqual(DEFAULT_TARGET_CHANNEL);
    expect(targetChannelOfBrief({ channel_scope: "other", target_channel: "" })).toEqual(DEFAULT_TARGET_CHANNEL);
    expect(targetChannelOfBrief(undefined)).toEqual(DEFAULT_TARGET_CHANNEL);
  });
});

describe("runChannelChip", () => {
  it("names another channel, and the connected one only when the row names it", () => {
    expect(runChannelChip({ channel_scope: "other", target_channel: "Therla Bro Facts" })).toEqual({
      label: "For Therla Bro Facts",
      title: "Written for another channel: the connected channel's history was not applied.",
      other: true,
    });
    expect(runChannelChip({ channel_scope: "connected", target_channel: "", channel_title: "Kind of Lost" })).toEqual({
      label: "For Kind of Lost",
      title: "Written for the connected channel.",
      other: false,
    });
    // A row that carries only a named target is another channel: "" is how the connected one is sent.
    expect(runChannelChip({ target_channel: "Therla Bro Facts" })?.other).toBe(true);
    expect(runChannelChip({ channel_scope: "other" })?.label).toBe("For another channel");
  });

  it("shows nothing when the row does not say", () => {
    expect(runChannelChip({})).toBeNull();
    expect(runChannelChip({ target_channel: "", channel_scope: "connected" })).toBeNull();
    expect(runChannelChip({ channel_scope: "none_connected" })).toBeNull();
    expect(runChannelChip({ channel_scope: "shared", channel_title: "X" })).toBeNull();
    expect(runChannelChip({ target_channel: null, channel_scope: null })).toBeNull();
    expect(runChannelChip(undefined)).toBeNull();
  });
});
