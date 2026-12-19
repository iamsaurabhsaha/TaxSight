import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { PrivacyInfo } from "../types";
import { Onboarding } from "./Onboarding";

const localPrivacy: PrivacyInfo = {
  storage: "Local SQLite database",
  telemetry: false,
  llm_provider: "ollama",
  llm_is_local: true,
  external_services_allowed: false,
  configured_calculation_mode: "disabled",
  external_calculation_available: false,
  calculation_status: "limited_fallback_available",
  max_document_size_mb: 20,
  raw_document_retention: false,
};

describe("privacy onboarding", () => {
  it("keeps unavailable external calculation disabled", () => {
    render(
      <Onboarding
        busy={false}
        existingSessionCount={0}
        privacy={localPrivacy}
        onBegin={vi.fn()}
      />,
    );

    expect(screen.getByRole("radio", { name: /use external calculation/i })).toBeDisabled();
    expect(screen.getByText(/limited fallback available/i)).toBeInTheDocument();
  });

  it("creates a synthetic demo without collecting personal data", async () => {
    const onBegin = vi.fn().mockResolvedValue(undefined);
    render(
      <Onboarding
        busy={false}
        existingSessionCount={0}
        privacy={localPrivacy}
        onBegin={onBegin}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /explore with synthetic demo data/i }));

    await waitFor(() => expect(onBegin).toHaveBeenCalledWith({
      name: "TaxSight demo",
      taxYear: 2025,
      demo: true,
      mode: "local",
    }));
  });
});
