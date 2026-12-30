import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/Overlays";
import { Kiosk } from "../pages/Kiosk";
import { SystemCard } from "../pages/Home";
import { hostLabel, isKiosk, type SystemInfo, type Vega } from "../vega";

const JETSON: SystemInfo = {
  cpu: 23,
  memory: { used: 4 * 2 ** 30, total: 8 * 2 ** 30 },
  disk: { free: 80 * 2 ** 30, total: 120 * 2 ** 30 },
  battery: null,
  gpu: 41.5,
  temps: { cpu: 52.3, gpu: 49.8 },
  power_mode: "MAXN_SUPER",
  host: { kind: "jetson", os: "Ubuntu 22.04", device: "Jetson", model: "Jetson Orin Nano Super", capabilities: ["audio"] },
};

function fakeVega(over: Partial<Vega> = {}): Vega {
  return {
    connected: true,
    status: { local_model: "qwen3.5:4b", cloud_model: null, user_name: "sir" },
    orb: "idle",
    rawOrb: "idle",
    messages: [],
    approvals: [],
    voice: { state: "ready", wake: false, wake_word: "vega", tts: "Kokoro", stt: "base.en" },
    routeMode: "auto",
    setRouteMode: vi.fn(),
    draft: "",
    setDraft: vi.fn(),
    focusSeq: 0,
    seedPrompt: vi.fn(),
    send: vi.fn(),
    answer: vi.fn(),
    clear: vi.fn(),
    listen: vi.fn(),
    stopSpeaking: vi.fn(),
    setWake: vi.fn(),
    ...over,
  } as unknown as Vega;
}

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => ({ ok: true, json: async () => JETSON }));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("host helpers", () => {
  it("names the computer for headings", () => {
    expect(hostLabel({ kind: "mac", os: "macOS", device: "Mac", capabilities: [] })).toBe("This Mac");
    expect(hostLabel(JETSON.host)).toBe("Jetson Orin Nano Super");
    expect(hostLabel({ kind: "linux", os: "Ubuntu", device: "computer", capabilities: [] })).toBe("This computer");
    expect(hostLabel(undefined)).toBe("This computer");
  });

  it("detects kiosk mode from the query or the hash", () => {
    expect(isKiosk({ search: "?kiosk=1", hash: "" })).toBe(true);
    expect(isKiosk({ search: "", hash: "#/kiosk" })).toBe(true);
    expect(isKiosk({ search: "", hash: "#/home" })).toBe(false);
  });
});

describe("SystemCard", () => {
  it("shows the Jetson's GPU, temperatures and power mode", async () => {
    await act(async () => {
      render(<SystemCard />);
    });
    expect(screen.getByRole("heading", { name: /Jetson Orin Nano Super/ })).toBeInTheDocument();
    expect(screen.getByText("MAXN SUPER")).toBeInTheDocument();
    expect(screen.getByText("GPU")).toBeInTheDocument();
    expect(screen.getByText("CPU 52°C")).toBeInTheDocument();
    expect(screen.getByText("GPU 50°C")).toBeInTheDocument();
    expect(screen.queryByText("Battery")).not.toBeInTheDocument();
  });
});

describe("Kiosk", () => {
  const renderKiosk = async (vega: Vega) => {
    await act(async () => {
      render(
        <ToastProvider>
          <Kiosk vega={vega} />
        </ToastProvider>,
      );
    });
  };

  it("talks when the orb is tapped and shows live stats", async () => {
    const vega = fakeVega();
    await renderKiosk(vega);
    expect(screen.getByText("Tap to talk")).toBeInTheDocument();
    expect(screen.getByText("GPU 42%")).toBeInTheDocument();
    expect(screen.getByText("52°C")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Tap to talk" }));
    expect(vega.listen).toHaveBeenCalledTimes(1);
  });

  it("interrupts when tapped while speaking, and shows the last exchange", async () => {
    const vega = fakeVega({
      orb: "speaking",
      voice: { state: "speaking", wake: true, wake_word: "vega", tts: "Kokoro", stt: "base.en" },
      messages: [
        { id: "1", role: "user", text: "What's the weather?", tools: [], errors: [], ts: 1 },
        { id: "2", role: "assistant", text: "Clear skies, sir.", tools: [], errors: [], ts: 2 },
      ],
    });
    await renderKiosk(vega);
    expect(screen.getByText("“What's the weather?”")).toBeInTheDocument();
    expect(screen.getByText("Clear skies, sir.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stop speaking" }));
    expect(vega.stopSpeaking).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: /Hey Vega/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("puts approvals front and centre and sends quick actions", async () => {
    const vega = fakeVega({
      approvals: [{ id: "a1", tool: "run_shell", detail: "command='uptime'", receivedAt: Date.now(), timeout: 180 }],
    });
    await renderKiosk(vega);
    fireEvent.click(screen.getByRole("button", { name: /Allow/ }));
    expect(vega.answer).toHaveBeenCalledWith("a1", true);

    fireEvent.click(screen.getByRole("button", { name: /Briefing/ }));
    expect(vega.send).toHaveBeenCalledWith("Brief me on my day.", "local");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Volume up" }));
    });
    const [path, init] = fetchMock.mock.calls.at(-1)!;
    expect(path).toBe("/api/media/audio");
    expect(JSON.parse(init.body)).toEqual({ delta: 10 });
  });

  it("can't talk while Core is offline", async () => {
    await renderKiosk(fakeVega({ connected: false, orb: "offline" }));
    expect(screen.getByText("VEGA Core is offline")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tap to talk" })).toBeDisabled();
  });
});
