import React from "react";

function normalizeSummaryLineFromProps() {
  const value = props.summary_line;
  return typeof value === "string" ? value.trim() : "";
}

function normalizeItemsFromProps() {
  if (!Array.isArray(props.items)) {
    return [];
  }
  return props.items.filter((item) => item && typeof item === "object");
}

function extractSqlBody(markdown) {
  const text = typeof markdown === "string" ? markdown.trim() : "";
  if (!text) {
    return "";
  }
  const fencePattern = /^```sql\s*([\s\S]*?)\s*```$/i;
  const match = text.match(fencePattern);
  if (match && typeof match[1] === "string") {
    return match[1].trim();
  }
  return text;
}

function QuerySQL() {
  const summaryLine = normalizeSummaryLineFromProps();
  const items = normalizeItemsFromProps();

  return /* @__PURE__ */ React.createElement(
    "div",
    {
      style: {
        display: "flex",
        flexDirection: "column",
        gap: "10px",
        padding: "8px 0",
      },
    },
    summaryLine
      ? /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              fontSize: "0.9rem",
              color: "var(--cl-text-color, inherit)",
              opacity: 0.9,
              whiteSpace: "pre-wrap",
            },
          },
          summaryLine
        )
      : null,
    items.map((item, index) => {
      const header =
        typeof item.query_header === "string" && item.query_header.trim()
          ? item.query_header.trim()
          : `source=rag | index=${index + 1}`;
      const sqlBody = extractSqlBody(item.query_sql_markdown);
      if (!sqlBody) {
        return null;
      }
      return /* @__PURE__ */ React.createElement(
        "div",
        {
          key: `${header}-${index}`,
          style: {
            display: "flex",
            flexDirection: "column",
            gap: "6px",
          },
        },
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              fontSize: "0.82rem",
              fontWeight: 600,
              opacity: 0.8,
            },
          },
          `${index + 1}. ${header}`
        ),
        /* @__PURE__ */ React.createElement(
          "pre",
          {
            style: {
              margin: 0,
              padding: "10px 12px",
              borderRadius: "8px",
              border: "1px solid var(--cl-border-color, rgba(127, 127, 127, 0.25))",
              background: "var(--cl-background-color-light, rgba(127, 127, 127, 0.08))",
              overflowX: "auto",
              fontSize: "0.82rem",
              lineHeight: 1.45,
            },
          },
          /* @__PURE__ */ React.createElement("code", null, sqlBody)
        )
      );
    })
  );
}

export {
  QuerySQL as default,
};
