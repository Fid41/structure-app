import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Button } from "./Button";
import { Drawer } from "./Drawer";

function Harness() {
  const [open, setOpen] = useState(true);
  return (
    <>
      <Button>Canvas tool</Button>
      <Drawer title="Errors" open={open} onClose={() => setOpen(false)}>
        <Button>Error 1</Button>
      </Drawer>
    </>
  );
}

describe("Drawer", () => {
  it("renders a labelled region when open", () => {
    render(<Harness />);
    expect(screen.getByRole("region", { name: "Errors" })).toBeInTheDocument();
  });

  it("closes from its close button", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Close Errors" }));
    expect(screen.queryByRole("region", { name: "Errors" })).not.toBeInTheDocument();
  });

  it("closes on Escape pressed inside it", () => {
    render(<Harness />);
    fireEvent.keyDown(screen.getByRole("button", { name: "Error 1" }), { key: "Escape" });
    expect(screen.queryByRole("region", { name: "Errors" })).not.toBeInTheDocument();
  });

  it("is non-modal: the page behind stays focusable and is not hidden", () => {
    render(<Harness />);
    const outside = screen.getByRole("button", { name: "Canvas tool" });

    outside.focus();

    expect(outside).toHaveFocus();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
