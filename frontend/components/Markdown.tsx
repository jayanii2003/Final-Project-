import React from "react";

/**
 * Minimal Markdown renderer for generated lesson content.
 *
 * Handles the small subset the lesson generators actually emit — paragraphs,
 * `**bold**`, `*italic*`, `` `code` ``, bullet lists and `##` headings — with no
 * external dependency and, critically, **no `dangerouslySetInnerHTML`**. Lesson
 * text can originate from an LLM or from instructor-uploaded documents, so it is
 * untrusted input; everything here is rendered as React elements, which makes
 * script injection structurally impossible rather than filtered.
 */

const INLINE = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g;

function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  return text.split(INLINE).filter(Boolean).map((token, index) => {
    const key = `${keyPrefix}-${index}`;
    if (token.startsWith("**") && token.endsWith("**")) {
      return (
        <strong key={key} className="font-semibold text-white">
          {token.slice(2, -2)}
        </strong>
      );
    }
    if (token.startsWith("`") && token.endsWith("`")) {
      return (
        <code
          key={key}
          className="px-1.5 py-0.5 rounded bg-surface-hover border border-border/60 text-primary-300 font-mono text-[0.85em]"
        >
          {token.slice(1, -1)}
        </code>
      );
    }
    if (token.startsWith("*") && token.endsWith("*") && token.length > 2) {
      return (
        <em key={key} className="italic text-gray-200">
          {token.slice(1, -1)}
        </em>
      );
    }
    return <React.Fragment key={key}>{token}</React.Fragment>;
  });
}

export const Markdown: React.FC<{ content: string; className?: string }> = ({
  content,
  className = "",
}) => {
  const blocks = (content || "").replace(/\r\n/g, "\n").split(/\n{2,}/);

  return (
    <div className={`space-y-3 ${className}`}>
      {blocks.map((rawBlock, blockIndex) => {
        const block = rawBlock.trim();
        if (!block) return null;

        // Heading
        const heading = /^(#{1,4})\s+(.*)$/.exec(block);
        if (heading) {
          const level = heading[1].length;
          const Tag = (level <= 2 ? "h3" : "h4") as "h3" | "h4";
          return (
            <Tag
              key={blockIndex}
              className={`font-semibold text-white ${
                level <= 2 ? "text-base mt-4" : "text-sm mt-3"
              }`}
            >
              {renderInline(heading[2], `h-${blockIndex}`)}
            </Tag>
          );
        }

        // Bullet list — every line begins with a marker.
        const lines = block.split("\n");
        if (lines.every((line) => /^\s*([-*•]|\d+[.)])\s+/.test(line))) {
          const ordered = /^\s*\d+[.)]\s+/.test(lines[0]);
          const ListTag = ordered ? "ol" : "ul";
          return (
            <ListTag
              key={blockIndex}
              className={`space-y-1.5 pl-5 text-sm text-gray-300 ${
                ordered ? "list-decimal" : "list-disc"
              } marker:text-primary-500`}
            >
              {lines.map((line, lineIndex) => (
                <li key={lineIndex} className="leading-relaxed">
                  {renderInline(
                    line.replace(/^\s*([-*•]|\d+[.)])\s+/, ""),
                    `li-${blockIndex}-${lineIndex}`,
                  )}
                </li>
              ))}
            </ListTag>
          );
        }

        return (
          <p key={blockIndex} className="text-sm text-gray-300 leading-relaxed">
            {renderInline(block.replace(/\n/g, " "), `p-${blockIndex}`)}
          </p>
        );
      })}
    </div>
  );
};
