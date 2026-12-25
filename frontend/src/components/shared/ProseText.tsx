import React from 'react';

interface ProseTextProps {
  text: string;
  children?: React.ReactNode;
}

const BOLD_SEGMENT_RE = /(\*\*[^*\n]+?\*\*)/g;

/**
 * Offline inline Markdown bold renderer for AI narrative text.
 * Converts **bold** segments to <strong> without external libs or italic tags.
 */
export function ProseText({ text, children }: ProseTextProps) {
  const parts = text.split(BOLD_SEGMENT_RE);
  return (
    <>
      {parts.map((part, idx) =>
        part.length >= 4 && part.startsWith('**') && part.endsWith('**') ? (
          <strong key={idx} className="prose-bold">
            {part.slice(2, -2)}
          </strong>
        ) : (
          <React.Fragment key={idx}>{part}</React.Fragment>
        ),
      )}
      {children}
    </>
  );
}
