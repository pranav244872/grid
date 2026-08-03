/** Lightweight Markdown renderer supporting tables, headings, lists, bold, italics & inline code. */

export function inline(text) {
  if (!text) return null;
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    const b = part.match(/^\*\*([^*]+)\*\*$/);
    if (b) return <strong key={i}>{b[1]}</strong>;
    const em = part.match(/^\*([^*]+)\*$/);
    if (em) return <em key={i}>{em[1]}</em>;
    const code = part.match(/^`([^`]+)`$/);
    if (code) return <code key={i} className="md-code">{code[1]}</code>;
    return <span key={i}>{part}</span>;
  });
}

export function md(text) {
  if (!text) return [];
  const lines = text.split("\n");
  const blocks = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Markdown Table parsing
    if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
      const tableRows = [];
      while (i < lines.length && lines[i].trim().startsWith("|") && lines[i].trim().endsWith("|")) {
        tableRows.push(lines[i].trim());
        i++;
      }

      if (tableRows.length >= 2) {
        const headerCells = tableRows[0]
          .split("|")
          .slice(1, -1)
          .map((c) => c.trim());
        const isSeparator = tableRows[1].includes("---") || tableRows[1].includes(":---");
        const bodyStart = isSeparator ? 2 : 1;

        const bodyRows = tableRows.slice(bodyStart).map((row) =>
          row
            .split("|")
            .slice(1, -1)
            .map((c) => c.trim())
        );

        blocks.push(
          <div key={`table-${blocks.length}`} className="md-table-wrap">
            <table className="md-table">
              <thead>
                <tr>
                  {headerCells.map((h, idx) => (
                    <th key={idx}>{inline(h)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {bodyRows.map((row, rIdx) => (
                  <tr key={rIdx}>
                    {row.map((cell, cIdx) => (
                      <td key={cIdx}>{inline(cell)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
        continue;
      }
    }

    // Headings
    const h4 = trimmed.match(/^####\s+(.*)/);
    if (h4) {
      blocks.push(<h4 key={blocks.length} className="md-h4">{inline(h4[1])}</h4>);
      i++;
      continue;
    }

    const h3 = trimmed.match(/^###\s+(.*)/);
    if (h3) {
      blocks.push(<h3 key={blocks.length} className="md-h3">{inline(h3[1])}</h3>);
      i++;
      continue;
    }

    const h2 = trimmed.match(/^##\s+(.*)/);
    if (h2) {
      blocks.push(<h2 key={blocks.length} className="md-h2">{inline(h2[1])}</h2>);
      i++;
      continue;
    }

    // Horizontal Rule
    if (trimmed === "---" || trimmed === "***" || trimmed === "___") {
      blocks.push(<hr key={blocks.length} className="md-hr" />);
      i++;
      continue;
    }

    // Bullet lists
    const li = trimmed.match(/^[-*]\s+(.*)/);
    if (li) {
      const listItems = [];
      while (i < lines.length && lines[i].trim().match(/^[-*]\s+(.*)/)) {
        const match = lines[i].trim().match(/^[-*]\s+(.*)/);
        listItems.push(match[1]);
        i++;
      }
      blocks.push(
        <ul key={`ul-${blocks.length}`} className="md-ul">
          {listItems.map((item, idx) => (
            <li key={idx}>{inline(item)}</li>
          ))}
        </ul>
      );
      continue;
    }

    // Default Paragraph
    blocks.push(<p key={blocks.length} className="md-p">{inline(trimmed)}</p>);
    i++;
  }

  return blocks;
}

export function citeNums(text) {
  const found = [];
  const re = /\[(\d+)\]/g;
  let m;
  while ((m = re.exec(text)) !== null) found.push(parseInt(m[1], 10));
  return found;
}
