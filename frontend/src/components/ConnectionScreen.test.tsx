import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ConnectionScreen } from "./ConnectionScreen";

describe("ConnectionScreen", () => {
  it("explains a data problem without claiming the service is down", () => {
    const onStart = vi.fn();
    render(<ConnectionScreen reachable message="TaxSight can't open its local data folder." onRetry={vi.fn()} onStart={onStart} />);

    expect(screen.getByRole("heading", { name: "TaxSight couldn’t open your returns." })).toBeInTheDocument();
    expect(screen.getByText("TaxSight can't open its local data folder.")).toBeInTheDocument();
    expect(screen.queryByText(/isn’t responding/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start here" }));
    expect(onStart).toHaveBeenCalled();
  });

  it("tells the user how to start the service when nothing answers", () => {
    const onRetry = vi.fn();
    render(<ConnectionScreen reachable={false} message="TaxSight’s local service didn’t respond." onRetry={onRetry} onStart={vi.fn()} />);

    expect(screen.getByRole("heading", { name: "The private TaxSight service isn’t responding." })).toBeInTheDocument();
    expect(screen.getByText("taxsight ui")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });
});
