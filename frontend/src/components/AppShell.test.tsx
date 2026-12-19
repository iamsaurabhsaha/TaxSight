import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "./AppShell";

describe("AppShell", () => {
  it("keeps what-if and privacy controls available in mobile navigation", () => {
    const onView = vi.fn();

    render(
      <AppShell
        view="dashboard"
        mode="local"
        sessions={[{
          id: "session-1",
          name: "Test return",
          tax_year: 2025,
          status: "in_progress",
          current_step: null,
          created_at: null,
          updated_at: null,
        }]}
        selectedSessionId="session-1"
        onView={onView}
        onSelectSession={vi.fn()}
        onNewReturn={vi.fn()}
      >
        <p>Workspace</p>
      </AppShell>,
    );

    const mobileNavigation = screen.getAllByRole("navigation", { name: "Return sections" })[1];
    fireEvent.click(within(mobileNavigation).getByRole("button", { name: "What-if" }));
    expect(onView).toHaveBeenCalledWith("whatif");

    fireEvent.click(screen.getByRole("button", { name: "Data" }));
    expect(onView).toHaveBeenCalledWith("settings");
  });
});
