import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApprovalCard } from "../components/ApprovalCard";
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
