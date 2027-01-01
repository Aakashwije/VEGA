import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApprovalCard } from "../components/ApprovalCard";
import { BriefingView } from "../components/BriefingCard";
import { docSummary } from "../pages/Documents";
import { Markdown } from "../components/Markdown";
import { ToastProvider } from "../components/Overlays";
import { DonutRing, Sparkline } from "../components/Sparkline";
import { ToolTraceList } from "../components/ToolTrace";
import { parseApprovalDetail } from "../vega";

describe("parseApprovalDetail", () => {
  it("extracts shell command cleanly from key='value' format", () => {
    const parsed = parseApprovalDetail("run_shell", "command='git status -sb'");
    expect(parsed.label).toBe("Shell command");
    expect(parsed.command).toBe("git status -sb");
  });

  it("falls back to raw detail for arbitrary strings", () => {
    const parsed = parseApprovalDetail("custom_tool", "plain payload");
    expect(parsed.label).toBe("custom tool");
    expect(parsed.command).toBe("plain payload");
  });
});

describe("Markdown", () => {
  it("renders headings, inline formatting, tables, and fenced code blocks", () => {
    const md = [
      "## Architecture",
      "",
      "Use **local** first with `qwen3.5:4b`.",
      "",
      "```ts",
      "const ok = true;",
      "```",
      "",
      "| Layer | Engine |",
      "| --- | --- |",
      "| Local | Ollama |",
    ].join("\n");

    render(
      <ToastProvider>
        <Markdown text={md} />
      </ToastProvider>,
    );

    expect(screen.getByText("Architecture")).toBeInTheDocument();
    expect(screen.getByText("local")).toBeInTheDocument();
    expect(screen.getByText("qwen3.5:4b")).toBeInTheDocument();
    expect(screen.getByText("ts")).toBeInTheDocument();
    expect(screen.getByText("Ollama")).toBeInTheDocument();
  });

  it("handles unclosed code fences safely during streaming", () => {
    render(
      <ToastProvider>
        <Markdown text={"```python\ndef hello():\n    return 42"} streaming />
      </ToastProvider>,
    );
    expect(screen.getByText("python")).toBeInTheDocument();
  });
});

describe("ApprovalCard", () => {
  it("calls onAnswer with true/false when Allow or Deny is clicked", () => {
    const onAnswer = vi.fn();
    render(
      <ToastProvider>
        <ApprovalCard
          approval={{
            id: "req-1",
            tool: "run_shell",
            detail: "command='ls -la'",
            receivedAt: Date.now(),
            timeout: 180,
          }}
          onAnswer={onAnswer}
        />
      </ToastProvider>,
    );

    expect(screen.getByText("ls -la")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Allow/i }));
    expect(onAnswer).toHaveBeenCalledWith("req-1", true);

    fireEvent.click(screen.getByRole("button", { name: /Deny/i }));
    expect(onAnswer).toHaveBeenCalledWith("req-1", false);
  });
});

describe("ToolTraceList", () => {
  it("expands and collapses tool input/output traces", () => {
    render(
      <ToolTraceList
        tools={[
          {
            name: "system_status",
            args: {},
            result: "CPU 24%; Memory 6.2/16 GB",
            startedAt: 1000,
            finishedAt: 1120,
          },
        ]}
      />,
    );

    const toggle = screen.getByRole("button", { name: /system status/i });
    expect(screen.queryByText(/CPU 24%/)).not.toBeInTheDocument();

    fireEvent.click(toggle);
    expect(screen.getByText(/CPU 24%/)).toBeInTheDocument();
    expect(screen.getByText("120ms")).toBeInTheDocument();
  });
});

describe("Telemetry SVG components", () => {
  it("renders Sparkline and DonutRing with percentage label", () => {
    const { container } = render(
      <>
        <Sparkline data={[12, 24, 38, 29]} />
        <DonutRing localPct={84} />
      </>,
    );
    expect(container.querySelectorAll("svg").length).toBe(2);
    expect(screen.getByText("84%")).toBeInTheDocument();
  });
});

describe("BriefingView", () => {
  it("shows weather and only the events still ahead, with calendar errors in place of events", () => {
    const now = Date.now();
    const later = new Date(now + 3600_000).toISOString();
    const earlier = new Date(now - 7200_000).toISOString();
    const base = {
      greeting: "Good morning, Aakash.",
      date: "Saturday 26 December, 08:15",
      text: "",
      notes: [],
      weather: { place: "Colombo", temp: 27, feels_like: 30, conditions: "partly cloudy", high: 30, low: 24, rain_chance: 40 },
    };
    const { rerender } = render(
      <BriefingView
        now={now}
        b={{
          ...base,
          events: [
            { title: "Gym", start: earlier, end: earlier, all_day: false, calendar: "Home", location: "" },
            { title: "Standup", start: later, end: later, all_day: false, calendar: "Work", location: "" },
          ],
        }}
      />,
    );
    expect(screen.getByText(/Good morning, Aakash/)).toBeInTheDocument();
    expect(screen.getByText(/40% rain/)).toBeInTheDocument();
    expect(screen.getByText(/Standup/)).toBeInTheDocument();
    expect(screen.queryByText(/Gym/)).not.toBeInTheDocument();

    rerender(<BriefingView now={now} b={{ ...base, calendar_error: "access hasn't been granted" }} />);
    expect(screen.getByText(/Calendar: access hasn't been granted/)).toBeInTheDocument();

    rerender(<BriefingView now={now} b={{ ...base, events: [] }} />);
    expect(screen.getByText(/Calendar clear/)).toBeInTheDocument();

    // No calendar on this computer (Linux): no calendar row at all.
    rerender(<BriefingView now={now} b={{ ...base }} />);
    expect(screen.queryByText(/Calendar/)).not.toBeInTheDocument();
  });
});

describe("docSummary", () => {
  it("describes indexing, failed and ready documents", () => {
    const base = { id: 1, ts: 0, name: "lease.pdf", path: "/x", chars: 12400, chunks: 14 };
    expect(docSummary({ ...base, status: "indexing" })).toBe("Indexing…");
    expect(docSummary({ ...base, status: "failed", error: "no readable text" })).toBe("no readable text");
    expect(docSummary({ ...base, status: "ready" })).toBe("14 passages · 12k chars");
    expect(docSummary({ ...base, status: "ready", chunks: 1, chars: 300 })).toBe("1 passage · 1k chars");
  });
});
