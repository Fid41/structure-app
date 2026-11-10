import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Table, type TableColumn } from "./Table";

interface Row {
  id: string;
  sizeMm: number;
}

const COLUMNS: TableColumn<Row>[] = [
  { key: "id", header: "Element", render: (r) => r.id },
  { key: "size", header: "Size (mm)", render: (r) => r.sizeMm, numeric: true },
];

describe("Table", () => {
  it("renders a header and one row per item, named by its caption", () => {
    render(
      <Table
        caption="Beams"
        columns={COLUMNS}
        rows={[
          { id: "B1", sizeMm: 600 },
          { id: "B2", sizeMm: 450 },
        ]}
        rowKey={(r) => r.id}
      />,
    );

    const table = screen.getByRole("table", { name: "Beams" });
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Element", "Size (mm)"]);
    expect(within(table).getAllByRole("row")).toHaveLength(3);
  });

  it("right-aligns numeric cells in the mono font", () => {
    render(
      <Table
        caption="Beams"
        columns={COLUMNS}
        rows={[{ id: "B1", sizeMm: 600 }]}
        rowKey={(r) => r.id}
      />,
    );

    expect(screen.getByRole("cell", { name: "600" })).toHaveClass("text-right", "font-mono");
    expect(screen.getByRole("cell", { name: "B1" })).toHaveClass("text-left");
  });

  it("shows the empty message spanning all columns when there are no rows", () => {
    render(
      <Table
        caption="Beams"
        columns={COLUMNS}
        rows={[]}
        rowKey={(r) => r.id}
        emptyMessage="No beams"
      />,
    );

    expect(screen.getByRole("cell", { name: "No beams" })).toHaveAttribute("colspan", "2");
  });
});
