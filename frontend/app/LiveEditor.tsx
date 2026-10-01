"use client";

import React, { useEffect, useRef, useCallback, useState } from "react";
import type { CorrectionResult } from "../lib/api";

export const EDITOR_FONTS = [
  { value: "inter", label: "Inter · Sans" },
  { value: "roboto", label: "Roboto · Sans" },
  { value: "lora", label: "Lora · Serif" },
  { value: "jetbrains-mono", label: "JetBrains Mono" },
] as const;

export type EditorFont = (typeof EDITOR_FONTS)[number]["value"];

export function isEditorFont(value: string): value is EditorFont {
  return EDITOR_FONTS.some((font) => font.value === value);
}

interface Props {
  text: string;
  result: CorrectionResult | null;
  selectedIssueStart: number | null;
  onSelectIssue: (start: number | null) => void;
  fontFamily: EditorFont;
  onFontFamilyChange: (font: EditorFont) => void;
  autoCorrectSpelling: boolean;
  autoCorrectPunctuation: boolean;
  confidenceThreshold: number;
  autoCorrectionArmed: boolean;
  onAutoCorrectSpellingChange: (enabled: boolean) => void;
  onChange: (val: string) => void;
  onApplyFix: (original: string, corrected: string, start?: number | null, end?: number | null) => void;
}

type ErrorEntry = CorrectionResult["errors"][number];

const CATEGORY_CLASS: Record<string, string> = {
  spelling: "underline-spelling",
  grammar: "underline-grammar",
  word_choice: "underline-word-choice",
  punctuation: "underline-punctuation",
};

const CATEGORY_LABEL: Record<string, string> = {
  spelling: "Spelling",
  grammar: "Grammar",
  word_choice: "Word Choice",
  punctuation: "Punctuation",
};

function escapeHtml(str: string): string {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/\n/g, "<br/>");
}

function buildHighlightedHtml(text: string, errors: ErrorEntry[]): string {
  if (!errors.length) return escapeHtml(text);

  // Sort errors by start position; filter to those with positions
  const positioned = errors
    .filter((e) => e.start != null && e.end != null && e.start >= 0 && e.end! > e.start!)
    .sort((a, b) => (a.start ?? 0) - (b.start ?? 0));

  let result = "";
  let cursor = 0;

  for (const err of positioned) {
    const start = err.start!;
    const end = err.end!;
    if (start < cursor) continue; // skip overlapping
    if (start > cursor) {
      result += escapeHtml(text.slice(cursor, start));
    }
    const cls = CATEGORY_CLASS[err.category] ?? "underline-spelling";
    const safeOriginal = encodeURIComponent(err.original);
    const safeCorrected = encodeURIComponent(err.corrected);
    const safeReason = encodeURIComponent(err.reason);
    const safeCategory = encodeURIComponent(err.category);
    result += `<mark class="err-mark ${cls}" data-original="${safeOriginal}" data-corrected="${safeCorrected}" data-reason="${safeReason}" data-category="${safeCategory}" data-start="${start}" data-end="${end}">${escapeHtml(text.slice(start, end))}</mark>`;
    cursor = end;
  }

  if (cursor < text.length) {
    result += escapeHtml(text.slice(cursor));
  }

  return result;
}

export default function LiveEditor({
  text,
  result,
  selectedIssueStart,
  onSelectIssue,
  fontFamily,
  onFontFamilyChange,
  autoCorrectSpelling,
  autoCorrectPunctuation,
  confidenceThreshold,
  autoCorrectionArmed,
  onAutoCorrectSpellingChange,
  onChange,
  onApplyFix,
}: Props) {
  const editorRef = useRef<HTMLDivElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const isInternalUpdate = useRef(false);
  const lastText = useRef(text);
  const lastInputAtEnd = useRef(false);

  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;
    const frame = window.requestAnimationFrame(() => {
      const marks = editor.querySelectorAll<HTMLElement>(".err-mark");
      marks.forEach((mark) => {
        const isSelected = Number(mark.dataset.start) === selectedIssueStart;
        mark.classList.toggle("err-mark-selected", isSelected);
        if (isSelected) mark.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [selectedIssueStart, result]);

  useEffect(() => {
    const el = editorRef.current;
    if (!el) return;
    if (lastText.current === text && !result) return;

    const selection = window.getSelection();
    const hasEditorFocus = Boolean(
      selection?.isCollapsed &&
      selection.anchorNode &&
      el.contains(selection.anchorNode) &&
      document.activeElement === el
    );
    let caretOffset: number | null = null;
    if (hasEditorFocus && selection?.anchorNode) {
      const range = document.createRange();
      range.selectNodeContents(el);
      range.setEnd(selection.anchorNode, selection.anchorOffset);
      caretOffset = range.toString().length;
    }

    lastText.current = text;
    isInternalUpdate.current = true;

    const html = buildHighlightedHtml(text, result?.errors ?? []);
    el.innerHTML = html;
    if (hasEditorFocus && caretOffset !== null) {
      const textNodes = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let remaining = caretOffset;
      let node = textNodes.nextNode();
      let targetNode: Node | null = null;
      let targetOffset = 0;

      while (node) {
        const length = node.textContent?.length ?? 0;
        if (remaining <= length) {
          targetNode = node;
          targetOffset = remaining;
          break;
        }
        remaining -= length;
        node = textNodes.nextNode();
      }

      const range = document.createRange();
      if (targetNode) {
        range.setStart(targetNode, targetOffset);
      } else {
        range.selectNodeContents(el);
        range.collapse(false);
      }
      selection?.removeAllRanges();
      selection?.addRange(range);
    }

    isInternalUpdate.current = false;

    if (!autoCorrectionArmed || (!autoCorrectSpelling && !autoCorrectPunctuation) || !result || result.original !== text ||
        !lastInputAtEnd.current) return;

    const spellingError = result.errors.find((error) =>
      ((autoCorrectSpelling && error.category === "spelling") ||
        (autoCorrectPunctuation && error.category === "punctuation")) &&
      error.confidence >= confidenceThreshold &&
      error.start != null &&
      error.end != null &&
      error.start >= 0 &&
      error.end > error.start &&
      error.end <= text.length &&
      text.slice(error.start, error.end) === error.original &&
      /^[\s.,!?;:]/.test(text.slice(error.end))
    );

    if (spellingError) {
      onApplyFix(
        spellingError.original,
        spellingError.corrected,
        spellingError.start,
        spellingError.end
      );
    }
  }, [text, result, autoCorrectSpelling, autoCorrectPunctuation, confidenceThreshold, autoCorrectionArmed, onApplyFix]);

  const handleInput = useCallback(() => {
    if (isInternalUpdate.current) return;
    const el = editorRef.current;
    if (!el) return;
    const plain = el.innerText ?? el.textContent ?? "";
    const selection = window.getSelection();
    lastInputAtEnd.current = false;
    if (selection?.isCollapsed && selection.anchorNode && el.contains(selection.anchorNode)) {
      const range = document.createRange();
      range.selectNodeContents(el);
      range.setEnd(selection.anchorNode, selection.anchorOffset);
      const caretOffset = range.toString().length;
      lastInputAtEnd.current =
        caretOffset >= plain.length - 1 &&
        /[\s.,!?;:]$/.test(plain);
    }
    lastText.current = plain;
    onChange(plain);
  }, [onChange]);

  // Tooltip show/hide on mark hover
  const handleMouseOver = useCallback((e: React.MouseEvent) => {
    const target = (e.target as HTMLElement).closest(".err-mark") as HTMLElement | null;
    const tip = tooltipRef.current;
    if (!target || !tip) return;

    const corrected = decodeURIComponent(target.dataset.corrected ?? "");
    const reason = decodeURIComponent(target.dataset.reason ?? "");
    const category = decodeURIComponent(target.dataset.category ?? "");

    tip.innerHTML = `
      <div class="tip-header">
        <span class="tip-cat tip-cat-${category}">${CATEGORY_LABEL[category] ?? category}</span>
        <span class="tip-fix">${escapeHtml(corrected)}</span>
      </div>
      <p class="tip-reason">${escapeHtml(reason)}</p>
      <button class="tip-btn">Click to fix →</button>
    `;
    tip.style.display = "block";

    const rect = target.getBoundingClientRect();
    const editorRect = editorRef.current!.closest(".live-editor-wrap")!.getBoundingClientRect();
    tip.style.left = `${rect.left - editorRect.left}px`;
    tip.style.top = `${rect.bottom - editorRect.top + 6}px`;

    const btn = tip.querySelector(".tip-btn") as HTMLButtonElement;
    btn?.addEventListener("click", () => {
      const original = decodeURIComponent(target.dataset.original ?? "");
      const start = target.dataset.start ? parseInt(target.dataset.start) : null;
      const end = target.dataset.end ? parseInt(target.dataset.end) : null;
      onApplyFix(original, corrected, start, end);
      tip.style.display = "none";
    }, { once: true });
  }, [onApplyFix]);

  const handleMouseOut = useCallback((e: React.MouseEvent) => {
    const tip = tooltipRef.current;
    if (!tip) return;
    const related = e.relatedTarget as HTMLElement | null;
    if (tip.contains(related)) return;
    // small delay so user can click the button
    setTimeout(() => {
      const inside = tip.matches(":hover");
      if (!inside) tip.style.display = "none";
    }, 200);
  }, []);

  const handleTooltipMouseLeave = useCallback(() => {
    if (tooltipRef.current) tooltipRef.current.style.display = "none";
  }, []);

  // Also handle direct click on a mark
  const handleClick = useCallback((e: React.MouseEvent) => {
    const target = (e.target as HTMLElement).closest(".err-mark") as HTMLElement | null;
    if (!target) return;
    const original = decodeURIComponent(target.dataset.original ?? "");
    const corrected = decodeURIComponent(target.dataset.corrected ?? "");
    const start = target.dataset.start ? parseInt(target.dataset.start) : null;
    const end = target.dataset.end ? parseInt(target.dataset.end) : null;
    onApplyFix(original, corrected, start, end);
    if (tooltipRef.current) tooltipRef.current.style.display = "none";
  }, [onApplyFix]);

  // Prevent paste from inserting HTML
  const handlePaste = useCallback((e: React.ClipboardEvent) => {
    e.preventDefault();
    const plain = e.clipboardData.getData("text/plain");
    document.execCommand("insertText", false, plain);
  }, []);

  const errorCount = result?.errors?.length ?? 0;

  return (
    <div className="live-editor-wrap">
      {/* Header bar */}
      <div className="live-editor-topbar">
        <div className="live-editor-title">
          <span className="live-dot" />
          Live AI Editor
        </div>
        <label className="auto-correct-toggle" title="Automatically fix high-confidence spelling errors after a word is completed">
          <input
            type="checkbox"
            checked={autoCorrectSpelling}
            onChange={(event) => onAutoCorrectSpellingChange(event.target.checked)}
          />
          <span>Auto-fix spelling</span>
        </label>
        <label className="font-picker">
          <span>Font</span>
          <select
            aria-label="Editor font"
            value={fontFamily}
            onChange={(event) => {
              if (isEditorFont(event.target.value)) onFontFamilyChange(event.target.value);
            }}
          >
            {EDITOR_FONTS.map((font) => (
              <option value={font.value} key={font.value}>{font.label}</option>
            ))}
          </select>
        </label>
        <div className="live-editor-legend">
          <span className="legend-item"><span className="legend-dot spelling" />Spelling</span>
          <span className="legend-item"><span className="legend-dot grammar" />Grammar</span>
          <span className="legend-item"><span className="legend-dot word-choice" />Word choice</span>
          <span className="legend-item"><span className="legend-dot punctuation" />Punctuation</span>
        </div>
        {errorCount > 0 && (
          <span className="live-error-badge">{errorCount} issue{errorCount !== 1 ? "s" : ""}</span>
        )}
        {result && errorCount === 0 && (
          <span className="live-ok-badge">✓ All clear</span>
        )}
      </div>

      {/* Editor + tooltip wrapper */}
      <div className="live-editor-body" style={{ position: "relative" }}>
        <div
          ref={editorRef}
          className="live-editor-canvas"
          data-font={fontFamily}
          contentEditable
          suppressContentEditableWarning
          onInput={handleInput}
          onMouseOver={handleMouseOver}
          onMouseOut={handleMouseOut}
          onClick={handleClick}
          onPaste={handlePaste}
          onKeyDown={(event) => {
            if (event.key === "Escape" && selectedIssueStart !== null) onSelectIssue(null);
          }}
          data-placeholder="Start typing here… errors will be underlined automatically as you type."
          aria-label="Writing editor with interactive spelling and grammar suggestions"
          aria-describedby="editor-error-navigation"
          spellCheck={false}
        />
        <div
          ref={tooltipRef}
          className="err-tooltip"
          style={{ display: "none" }}
          onMouseLeave={handleTooltipMouseLeave}
        />
      </div>

      {/* Status footer */}
      <div className="live-editor-footer">
        <span className="live-char-count">{text.length} chars</span>
        <span id="editor-error-navigation" className="live-hint">
          Click an underline or an issue in the review panel to jump to it. Click the underline to apply its fix.
        </span>
        {result && (
          <span className="live-engine-label">
            Analyzed by <strong>{result.engine ?? "engine"}</strong>
          </span>
        )}
      </div>
    </div>
  );
}
