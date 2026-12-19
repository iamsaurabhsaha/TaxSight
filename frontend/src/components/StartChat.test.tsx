import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { answerTopic, topicNames } from "../lib/general";
import { StartChat } from "./StartChat";

function ask(text: string) {
  fireEvent.change(screen.getByRole("textbox"), {target: {value: text}});
  fireEvent.click(screen.getByRole("button", {name: "Send message"}));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Choosing a purpose", () => {
  it("offers general guidance without fetching even a previously opened return", async () => {
    const fetch = vi.fn().mockResolvedValue({ok: true, json: async () => ({provider: "ollama", status: "offline", local: true})});
    vi.stubGlobal("fetch", fetch);
    vi.stubGlobal("scrollTo", vi.fn());
    const stored = new Map([["taxsight.current-session", "example"], ["taxsight.privacy-acknowledged", "true"]]);
    vi.stubGlobal("localStorage", { getItem: (key: string) => stored.get(key) ?? null });
    render(<App />);
    expect(screen.getByRole("heading", {name: "What would you like help with?"})).toBeVisible();
    fireEvent.click(screen.getByRole("button", {name:/Ask a general tax question/}));
    await screen.findAllByText("Offline");
    ask("How do federal tax brackets work?");
    expect(screen.getByText(/Federal income tax works in layers/)).toBeVisible();
    expect(screen.getByRole("link")).toHaveAttribute("href", "https://www.irs.gov/filing/federal-income-tax-rates-and-brackets");
    expect(fetch.mock.calls.map(call => call[0])).toEqual(["/api/model"]);
  });

  it("keeps a filing status question separate from opening a return", () => {
    const open = vi.fn();
    render(<StartChat onOpen={open} />);
    ask("Filing status");
    expect(screen.getByText(/Start with your marital status/)).toBeVisible();
    expect(open).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("← Start here"));
    fireEvent.click(screen.getByText("Prepare a tax return"));
    expect(open).toHaveBeenCalledWith("chat");
  });

  it("supports all five task shortcuts", () => {
    const open = vi.fn();
    render(<StartChat onOpen={open} />);
    fireEvent.click(screen.getByText("Complete a specific task"));
    expect(open).not.toHaveBeenCalled();
    for (const title of ["Upload or review documents","Update my profile or income","Find tax savings","Estimate my taxes","Compare a what-if scenario"])
      fireEvent.click(screen.getByText(title));
    expect(open.mock.calls.flat()).toEqual(["documents","profile","savings","estimate","whatif"]);
  });

  it("routes a clear typed request directly to the right tool", () => {
    const open = vi.fn();
    render(<StartChat onOpen={open} />);
    ask("I want to upload my W-2");
    expect(open).toHaveBeenCalledWith("documents");
  });

  it("has a specific link for every suggested topic and a fallback outside the guide", () => {
    for (const name of topicNames) {
      expect(answerTopic(name).title).toBe(name);
      expect(answerTopic(name).path).not.toEqual("/help/ita");
    }
    expect(answerTopic("International treaty question").path).toBe("/help/ita");
  });
});

describe("Local answers", () => {
  function openChat(local: boolean) {
    const fetch = vi.fn().mockImplementation(async (url: string) => ({
      ok: true,
      json: async () => url === "/api/model" ? {
        model: "test-model", local, provider: local ? "ollama" : "openai", status: local ? "ready" : "configured",
      } : { answer: "Is the business operating?", model: "test-model", business: true },
    }));
    vi.stubGlobal("fetch", fetch);
    vi.stubGlobal("scrollTo", vi.fn());
    vi.stubGlobal("localStorage", { getItem: () => null });
    render(<App />);
    return fetch;
  }

  it("uses the local model for free text and includes only recent general chat on follow-up", async () => {
    const fetch = openChat(true);
    await screen.findAllByText("Connected");
    ask("What about an LLC?");
    expect(await screen.findByText("Local AI · test-model")).toBeVisible();
    ask("What if I have no revenue?");
    await waitFor(() => expect(screen.getAllByText("Local AI · test-model")).toHaveLength(2));
    expect(fetch.mock.calls[2][0]).toBe("/api/general-chat");
    expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({
      question: "What if I have no revenue?",
      history: [{ question: "What about an LLC?", answer: "Is the business operating?" }],
    });
    fireEvent.click(screen.getByText("Clear chat"));
    expect(screen.queryByText("Is the business operating?")).toBeNull();
  });

  it("never silently uses a cloud provider for a general question", async () => {
    const fetch = openChat(false);
    await screen.findAllByText("Not tested");
    ask("How does an LLC affect my tax?");
    expect(await screen.findByText(/Forming an LLC alone/)).toBeVisible();
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("falls back to a labeled guide if the model fails", async () => {
    const fetch = openChat(true);
    await screen.findAllByText("Connected");
    fetch.mockRejectedValueOnce(new Error("timeout"));
    ask("How does an LLC affect my taxes?");
    expect(await screen.findByText(/Local AI couldn’t finish/)).toBeVisible();
    expect(screen.getByText("Built-in guide")).toBeVisible();
  });
});
