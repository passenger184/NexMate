/** Escape-first markdown-lite.
 *
 * This is the only producer of HTML for untrusted chat content. Callers must
 * pass the result to MarkdownBody.vue (the single audited v-html boundary);
 * no other component may render raw HTML. The input is escaped before any
 * formatting is applied, so every tag seen in the output is one this module
 * emitted itself.
 */

const HTML_ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
};

export function escapeHtml(value: unknown): string {
  return String(value == null ? "" : value).replace(/[&<>"]/g, (c) => HTML_ESCAPES[c]);
}

interface ListItem {
  indent: number;
  ordered: boolean;
  content: string;
}

function itemAt(lines: string[], idx: number): ListItem | null {
  const m = lines[idx].match(/^([ \t]*)([-*]|\d+[.)])\s+(.*)$/);
  if (!m) return null;
  return {
    indent: m[1].replace(/\t/g, "    ").length,
    ordered: /^\d/.test(m[2]),
    content: m[3],
  };
}

function renderLists(text: string): string {
  const lines = text.split("\n");
  const out: string[] = [];
  let i = 0;

  function parseList(base: number): string {
    let html = "";
    let open: string | null = null;
    while (i < lines.length) {
      const it = itemAt(lines, i);
      if (!it || it.indent < base) break;
      if (it.indent > base && open) {
        html += parseList(it.indent);
        while (i < lines.length && lines[i].trim() === "") i++;
        continue;
      }
      if (it.indent > base && !open) base = it.indent;
      const want = it.ordered ? "ol" : "ul";
      if (open && open !== want) {
        html += "</li></" + open + ">";
        open = null;
      }
      if (!open) {
        html += "<" + want + ">";
        open = want;
      } else {
        html += "</li>";
      }
      html += "<li>" + it.content;
      i++;
      while (i < lines.length) {
        const ln = lines[i];
        if (ln.trim() === "") {
          let j = i + 1;
          while (j < lines.length && lines[j].trim() === "") j++;
          const nx = j < lines.length ? itemAt(lines, j) : null;
          if (nx && nx.indent >= base) {
            i = j;
            break;
          }
          break;
        }
        if (itemAt(lines, i)) break;
        const lead = lines[i].replace(/\t/g, "    ").match(/^ */)![0].length;
        if (lead > base && lines[i].trim() !== "") {
          html += "<br>" + lines[i].trim();
          i++;
        } else break;
      }
    }
    if (open) html += "</li></" + open + ">";
    return html;
  }

  while (i < lines.length) {
    const first = itemAt(lines, i);
    if (first) out.push("\n" + parseList(first.indent) + "\n");
    else {
      out.push(lines[i]);
      i++;
    }
  }
  return out.join("\n");
}

const MAX_TABLE_ROWS = 50;
const MAX_TABLE_COLS = 12;

function splitTableRow(line: string): string[] {
  return line
    .replace(/^\s*\|/, "")
    .replace(/\|\s*$/, "")
    .split("|")
    .map((c) => c.trim());
}

function isTableDelimiter(line: string): boolean {
  if (line.indexOf("|") === -1 || line.indexOf("-") === -1) return false;
  const inner = line.replace(/^\s*\|/, "").replace(/\|\s*$/, "");
  return /^\s*:?-{2,}/.test(inner) && /^[\s:|\-]+$/.test(inner);
}

function renderTables(text: string): string {
  const lines = text.split("\n");
  const out: string[] = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (
      line.indexOf("|") !== -1 &&
      line.trim() !== "" &&
      i + 1 < lines.length &&
      isTableDelimiter(lines[i + 1])
    ) {
      const head = splitTableRow(line);
      if (head.length < 2 || head.length > MAX_TABLE_COLS) {
        out.push(line);
        continue;
      }
      const rows: string[][] = [];
      let j = i + 2;
      while (
        j < lines.length &&
        rows.length < MAX_TABLE_ROWS &&
        lines[j].indexOf("|") !== -1 &&
        lines[j].trim() !== ""
      ) {
        rows.push(splitTableRow(lines[j]));
        j++;
      }
      const html = ['<table class="cp-table">', "<thead>", "<tr>"];
      head.forEach((c) => html.push("<th>" + c + "</th>"));
      html.push("</tr></thead>");
      if (rows.length) {
        html.push("<tbody>");
        rows.forEach((r) => {
          html.push("<tr>");
          for (let k = 0; k < head.length; k++)
            html.push("<td>" + (r[k] !== undefined ? r[k] : "") + "</td>");
          html.push("</tr>");
        });
        html.push("</tbody>");
      }
      html.push("</table>");
      out.push("\n" + html.join("") + "\n");
      i = j - 1;
    } else {
      out.push(line);
    }
  }
  return out.join("\n");
}

let codeBlockSeq = 0;

export function renderMarkdown(src: unknown): string {
  // Neutralize NUL bytes before any sentinel is introduced. Chat content is
  // untrusted and may literally contain U+0000BLOCK<n>U+0000; that must
  // remain display text instead of colliding with our internal placeholders.
  let out = escapeHtml(src).replace(/\u0000/g, "\uFFFD");
  const blocks: { lang: string; code: string }[] = [];
  out = out.replace(/```(\w*)\n([\s\S]*?)```/g, (_m, lang: string, code: string) => {
    const i = blocks.length;
    blocks.push({ lang: lang || "text", code: code.replace(/\n$/, "") });
    return "\u0000BLOCK" + i + "\u0000";
  });
  out = out
    .replace(/^### (.*)$/gm, "<h4>$1</h4>")
    .replace(/^## (.*)$/gm, "<h3>$1</h3>")
    .replace(/^# (.*)$/gm, "<h3>$1</h3>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|\W)\*([^*\n]+)\*(?=\W|$)/g, "$1<em>$2</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(
      /\[([^\]]+)\]\((https?:[^)]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>',
    );
  out = renderLists(out);
  out = renderTables(out);
  // Code-block sentinels are block-level: blank-line isolate them so the
  // paragraph pass cannot wrap them (and leave empty <p> artifacts).
  out = out.replace(/\u0000BLOCK(\d+)\u0000/g, "\n\n\u0000BLOCK$1\u0000\n\n");
  out = out
    .split(/\n{2,}/)
    .map((p) => {
      p = p.trim();
      if (!p) return "";
      if (
        /^<(h3|h4|ul|ol|pre|table)/.test(p) ||
        /^\u0000BLOCK\d+\u0000$/.test(p)
      ) {
        return p;
      }
      return "<p>" + p.replace(/\n/g, "<br>") + "</p>";
    })
    .join("");
  out = out.replace(/\u0000BLOCK(\d+)\u0000/g, (_m, i: string) => {
    const b = blocks[Number(i)];
    if (!b) return "";
    const id = "cb" + (++codeBlockSeq).toString(36);
    return (
      '<div class="cp-code"><div class="cp-code-head">' +
      escapeHtml(b.lang) +
      '<button class="cp-copy" data-target="' +
      id +
      '">Copy</button></div>' +
      '<pre id="' +
      id +
      '"><code>' +
      b.code +
      "</code></pre></div>"
    );
  });
  return out;
}
