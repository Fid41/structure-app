import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Button } from "./Button";
import { INFO_TOAST_DURATION_MS, ToastProvider } from "./Toast";
import { useToast, type ToastTone } from "./toastContext";

function Trigger({ tone, message }: { tone: ToastTone; message: string }) {
  const toast = useToast();
  return <Button onClick={() => toast({ tone, message })}>Show {tone}</Button>;
}

function renderWith(tone: ToastTone, message: string) {
  render(
    <ToastProvider>
      <Trigger tone={tone} message={message} />
    </ToastProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: `Show ${tone}` }));
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("Toast", () => {
  it("shows an info toast with icon label and message, then closes itself", () => {
    renderWith("info", "Project autosaved");

    const toast = screen.getByRole("status");
    expect(toast).toHaveTextContent("Info");
    expect(toast).toHaveTextContent("Project autosaved");

    act(() => vi.advanceTimersByTime(INFO_TOAST_DURATION_MS));

    expect(screen.queryByText("Project autosaved")).not.toBeInTheDocument();
  });

  it("shows an error toast as an alert that stays until dismissed", () => {
    renderWith("error", "Engine not responding");

    const toast = screen.getByRole("alert");
    expect(toast).toHaveTextContent("Error");
    act(() => vi.advanceTimersByTime(INFO_TOAST_DURATION_MS * 3));
    expect(screen.getByRole("alert")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("toasts live in a labelled notifications region", () => {
    renderWith("info", "Hello");
    expect(screen.getByRole("region", { name: "Notifications" })).toContainElement(
      screen.getByRole("status"),
    );
  });

  it("useToast throws outside the provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(() => render(<Trigger tone="info" message="x" />)).toThrow(
      "useToast must be used inside <ToastProvider>",
    );
    vi.restoreAllMocks();
  });
});
