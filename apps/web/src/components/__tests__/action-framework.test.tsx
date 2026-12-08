import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ActionButton from "../ActionButton";
import ActionPreview from "../ActionPreview";
import ActionReceipt, { getReceiptHistory } from "../ActionReceipt";
import type { ActionPreviewPayload } from "../../lib/api";

const SAMPLE_PREVIEW: ActionPreviewPayload = {
  dry_run: true,
  action_key: "collection.run",
  title: "Run 25 prompts on 3 engines",
  kind: "DO",
  summary: "Queues 75 live answer runs across chatgpt, gemini, google_aio.",
  what_will_happen: [
    "Target 25 active prompts across 3 engines.",
    "Enqueue 75 live runs for today.",
  ],
  what_will_not_change: [
    "Will NOT overwrite earlier runs.",
    "Will NOT publish anything externally.",
  ],
  counts: { prompts_targeted: 25, runs_to_queue: 75 },
  estimated_api_calls: 75,
  estimated_cost_usd: 0.6,
  estimated_seconds: 21,
  publishes_externally: false,
  reversible: false,
  reversibility_note: "Collected answers are stored in audit history.",
  warnings: ["Live LLM API credits will be used."],
};

describe("ActionButton + ActionPreview", () => {
  it("renders kind badge, toggles 'What this does' popover, and closes on Escape", () => {
    render(
      <ActionButton
        label="Run 25 prompts on 3 engines"
        kind="DO"
        whatThisDoes="Collects fresh AI engine answers for every active prompt."
        onRun={vi.fn()}
      />,
    );

    expect(screen.getByText("DO")).toBeInTheDocument();
    const helpBtn = screen.getByRole("button", { name: /what "run 25 prompts on 3 engines" does/i });
    fireEvent.click(helpBtn);
    expect(screen.getByRole("tooltip")).toHaveTextContent("Collects fresh AI engine answers");

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("opens ActionPreview before running onPreview actions and executes only on Confirm", async () => {
    const onRun = vi.fn().mockResolvedValue(undefined);
    const onPreview = vi.fn().mockResolvedValue(SAMPLE_PREVIEW);

    render(
      <ActionButton
        label="Run Live Collection"
        kind="DO"
        onPreview={onPreview}
        onRun={onRun}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /run live collection/i }));

    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("What will happen")).toBeInTheDocument();
    expect(screen.getByText("What will NOT change")).toBeInTheDocument();
    expect(screen.getByText("$0.600")).toBeInTheDocument();
    expect(onRun).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /confirm & run/i }));
    await waitFor(() => expect(onRun).toHaveBeenCalledTimes(1));
  });

  it("closes ActionPreview on Cancel without running and supports Escape key", () => {
    const onRun = vi.fn();
    const onCancel = vi.fn();
    render(
      <ActionPreview
        open={true}
        preview={SAMPLE_PREVIEW}
        onConfirm={onRun}
        onCancel={onCancel}
      />,
    );

    expect(screen.getByText("Live LLM API credits will be used.")).toBeInTheDocument();
    expect(onRun).not.toHaveBeenCalled();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});

describe("ActionReceipt", () => {
  it("renders before/after changes, cost, notChanged, persists to history, and executes Undo", async () => {
    const onUndo = vi.fn().mockResolvedValue(undefined);
    window.localStorage.clear();

    render(
      <ActionReceipt
        receipt={{
          clientId: "client-123",
          kind: "MARK",
          title: "Prompt Soft-Retired",
          summary: "Retired prompt from daily tracking.",
          tone: "info",
          costUsd: 0.012,
          tokensUsed: 420,
          changes: [{ label: "Status", before: "Active", after: "Retired" }],
          notChanged: ["Historical collected answers remain intact."],
          undo: { label: "Undo (Reactivate)", onUndo },
        }}
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByText("Prompt Soft-Retired")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByText("Retired")).toBeInTheDocument();
    expect(screen.getByText(/\$0\.0120/)).toBeInTheDocument();
    expect(screen.getByText(/What did not change/)).toBeInTheDocument();

    const history = getReceiptHistory("client-123");
    expect(history.length).toBeGreaterThanOrEqual(1);
    expect(history[0].title).toBe("Prompt Soft-Retired");

    fireEvent.click(screen.getByRole("button", { name: /undo \(reactivate\)/i }));
    await waitFor(() => expect(onUndo).toHaveBeenCalledTimes(1));
  });
});
