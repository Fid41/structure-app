import type { ReactNode } from "react";

export interface TableColumn<Row> {
  key: string;
  header: string;
  render: (row: Row) => ReactNode;
  /** Numeric columns are right-aligned in the mono font with tabular figures. */
  numeric?: boolean;
}

export interface TableProps<Row> {
  caption: string;
  columns: TableColumn<Row>[];
  rows: Row[];
  rowKey: (row: Row) => string;
  emptyMessage?: string;
}

export function Table<Row>({
  caption,
  columns,
  rows,
  rowKey,
  emptyMessage = "No rows",
}: TableProps<Row>) {
  const align = (numeric?: boolean) => (numeric ? "text-right font-mono" : "text-left");
  return (
    <table className="w-full border-collapse text-sm text-text">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr className="border-b border-border">
          {columns.map((col) => (
            <th
              key={col.key}
              scope="col"
              className={`px-2 py-1.5 text-xs font-medium text-text-muted ${col.numeric ? "text-right" : "text-left"}`}
            >
              {col.header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 ? (
          <tr>
            <td colSpan={columns.length} className="px-2 py-3 text-center text-text-muted">
              {emptyMessage}
            </td>
          </tr>
        ) : (
          rows.map((row) => (
            <tr key={rowKey(row)} className="border-b border-border last:border-0 hover:bg-bg">
              {columns.map((col) => (
                <td key={col.key} className={`px-2 py-1.5 ${align(col.numeric)}`}>
                  {col.render(row)}
                </td>
              ))}
            </tr>
          ))
        )}
      </tbody>
    </table>
  );
}
