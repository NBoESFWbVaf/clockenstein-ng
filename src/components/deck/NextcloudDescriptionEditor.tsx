import React, { useEffect, useRef, useState } from 'react';
import {
  Bold,
  CheckSquare,
  Code,
  Eye,
  FileCode2,
  Heading1,
  Heading2,
  Heading3,
  Italic,
  Link2,
  List,
  ListOrdered,
  Minus,
  Quote,
  SquareCode,
  Strikethrough,
  X,
} from 'lucide-react';
import type { TranslationCatalog } from '../../i18n/deckTranslations';
import {
  populateNextcloudEditorDom,
  sanitizeNextcloudUrl,
  serializeEditorDomToNextcloudMarkdown,
} from '../../utils/nextcloudMarkdown';

interface NextcloudDescriptionEditorProps {
  value: string;
  onChange: (nextMarkdown: string) => void;
  t: TranslationCatalog;
}

/**
 * Dual-mode Nextcloud Deck description editor:
 * 1. Rendered WebView (Primary / default): live WYSIWYG editor restricted strictly
 *    to Nextcloud Deck's Markdown subset (CommonMark + GFM strikethrough & checklists).
 * 2. Markdown Code (Secondary): direct monospace Nextcloud Markdown source editor.
 */
export function NextcloudDescriptionEditor({
  value,
  onChange,
  t,
}: NextcloudDescriptionEditorProps) {
  const [mode, setMode] = useState<'rendered' | 'markdown'>('rendered');
  const editorRef = useRef<HTMLDivElement | null>(null);
  const lastSyncedRef = useRef<string | null>(null);
  const savedRangeRef = useRef<Range | null>(null);

  const [linkBarOpen, setLinkBarOpen] = useState(false);
  const [linkText, setLinkText] = useState('');
  const [linkUrl, setLinkUrl] = useState('');
  const [linkError, setLinkError] = useState(false);

  // Sync external Markdown changes or mode switches into the rendered WebView DOM safely.
  useEffect(() => {
    if (mode !== 'rendered') {
      lastSyncedRef.current = null;
      return;
    }
    const el = editorRef.current;
    if (!el) return;
    if (lastSyncedRef.current !== value) {
      populateNextcloudEditorDom(el, value);
      lastSyncedRef.current = value;
    }
  }, [mode, value]);

  const syncFromEditorDom = () => {
    const el = editorRef.current;
    if (!el) return;
    const md = serializeEditorDomToNextcloudMarkdown(el);
    lastSyncedRef.current = md;
    onChange(md);
  };

  const focusEditor = () => {
    editorRef.current?.focus();
  };

  const getSelectionInEditor = (): { sel: Selection; range: Range } | null => {
    const el = editorRef.current;
    if (!el) return null;
    const sel = window.getSelection();
    if (!sel) return null;
    if (sel.rangeCount === 0 || !el.contains(sel.getRangeAt(0).commonAncestorContainer)) {
      const range = document.createRange();
      range.selectNodeContents(el);
      range.collapse(false);
      sel.removeAllRanges();
      sel.addRange(range);
      return { sel, range };
    }
    return { sel, range: sel.getRangeAt(0) };
  };

  const runExecCommand = (command: string, arg?: string) => {
    focusEditor();
    try {
      document.execCommand(command, false, arg);
    } catch {
      // Ignore unsupported browser commands gracefully.
    }
    syncFromEditorDom();
  };

  const toggleBlockTag = (tag: 'h1' | 'h2' | 'h3' | 'blockquote') => {
    focusEditor();
    const selInfo = getSelectionInEditor();
    if (!selInfo) return;
    let cur: Node | null = selInfo.range.startContainer;
    let alreadyInTag = false;
    while (cur && cur !== editorRef.current) {
      if (cur.nodeType === Node.ELEMENT_NODE && (cur as HTMLElement).tagName.toLowerCase() === tag) {
        alreadyInTag = true;
        break;
      }
      cur = cur.parentNode;
    }
    try {
      document.execCommand('formatBlock', false, alreadyInTag ? 'p' : tag);
    } catch {
      // Ignore fallback errors.
    }
    syncFromEditorDom();
  };

  const insertInlineCode = () => {
    focusEditor();
    const selInfo = getSelectionInEditor();
    if (!selInfo) return;
    const { sel, range } = selInfo;
    const selectedText = range.toString();
    const codeEl = document.createElement('code');
    codeEl.textContent = selectedText || 'code';
    range.deleteContents();
    range.insertNode(codeEl);

    const nextRange = document.createRange();
    if (selectedText) {
      nextRange.setStartAfter(codeEl);
      nextRange.collapse(true);
    } else {
      nextRange.selectNodeContents(codeEl);
    }
    sel.removeAllRanges();
    sel.addRange(nextRange);
    syncFromEditorDom();
  };

  const insertCodeBlock = () => {
    focusEditor();
    const selInfo = getSelectionInEditor();
    if (!selInfo) return;
    const { sel, range } = selInfo;
    const selectedText = range.toString();
    const pre = document.createElement('pre');
    const code = document.createElement('code');
    code.textContent = selectedText || '';
    if (!selectedText) {
      code.appendChild(document.createElement('br'));
    }
    pre.appendChild(code);

    const trailingP = document.createElement('p');
    trailingP.appendChild(document.createElement('br'));

    range.deleteContents();
    range.insertNode(trailingP);
    range.insertNode(pre);

    const nextRange = document.createRange();
    nextRange.selectNodeContents(code);
    nextRange.collapse(false);
    sel.removeAllRanges();
    sel.addRange(nextRange);
    syncFromEditorDom();
  };

  const insertChecklist = () => {
    focusEditor();
    const selInfo = getSelectionInEditor();
    if (!selInfo) return;
    const { sel, range } = selInfo;
    const selectedText = range.toString().trim();

    const ul = document.createElement('ul');
    ul.setAttribute('data-task-list', 'true');
    const li = document.createElement('li');
    li.setAttribute('data-task-item', 'true');
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.setAttribute('contenteditable', 'false');
    li.appendChild(cb);
    li.appendChild(document.createTextNode(' '));
    const span = document.createElement('span');
    span.textContent = selectedText || '';
    if (!selectedText) {
      span.appendChild(document.createElement('br'));
    }
    li.appendChild(span);
    ul.appendChild(li);

    range.deleteContents();
    range.insertNode(ul);

    const nextRange = document.createRange();
    nextRange.selectNodeContents(span);
    nextRange.collapse(false);
    sel.removeAllRanges();
    sel.addRange(nextRange);
    syncFromEditorDom();
  };

  const insertHorizontalRule = () => {
    focusEditor();
    const selInfo = getSelectionInEditor();
    if (!selInfo) return;
    const { sel, range } = selInfo;
    const hr = document.createElement('hr');
    const p = document.createElement('p');
    p.appendChild(document.createElement('br'));
    range.deleteContents();
    range.insertNode(p);
    range.insertNode(hr);

    const nextRange = document.createRange();
    nextRange.selectNodeContents(p);
    nextRange.collapse(true);
    sel.removeAllRanges();
    sel.addRange(nextRange);
    syncFromEditorDom();
  };

  const openLinkBar = () => {
    const selInfo = getSelectionInEditor();
    if (selInfo) {
      savedRangeRef.current = selInfo.range.cloneRange();
      setLinkText(selInfo.range.toString());
    } else {
      savedRangeRef.current = null;
      setLinkText('');
    }
    setLinkUrl('');
    setLinkError(false);
    setLinkBarOpen(true);
  };

  const confirmInsertLink = () => {
    const safeUrl = sanitizeNextcloudUrl(linkUrl);
    if (!safeUrl) {
      setLinkError(true);
      return;
    }
    const label = linkText.trim() || safeUrl;
    setLinkBarOpen(false);
    setLinkError(false);
    focusEditor();

    const sel = window.getSelection();
    if (!sel || !editorRef.current) return;
    let range = savedRangeRef.current;
    if (!range || !editorRef.current.contains(range.commonAncestorContainer)) {
      range = document.createRange();
      range.selectNodeContents(editorRef.current);
      range.collapse(false);
    }
    sel.removeAllRanges();
    sel.addRange(range);

    const a = document.createElement('a');
    a.setAttribute('href', safeUrl);
    a.setAttribute('rel', 'noopener noreferrer');
    a.textContent = label;
    range.deleteContents();
    range.insertNode(a);

    const space = document.createTextNode(' ');
    const after = document.createRange();
    after.setStartAfter(a);
    after.collapse(true);
    after.insertNode(space);
    after.setStartAfter(space);
    after.collapse(true);
    sel.removeAllRanges();
    sel.addRange(after);

    savedRangeRef.current = null;
    syncFromEditorDom();
  };

  const handlePastePlainText = (event: React.ClipboardEvent<HTMLDivElement>) => {
    event.preventDefault();
    const plain = event.clipboardData.getData('text/plain');
    if (!plain) return;
    const selInfo = getSelectionInEditor();
    if (!selInfo) return;
    const { sel, range } = selInfo;
    range.deleteContents();
    const node = document.createTextNode(plain);
    range.insertNode(node);
    const nextRange = document.createRange();
    nextRange.setStartAfter(node);
    nextRange.collapse(true);
    sel.removeAllRanges();
    sel.addRange(nextRange);
    syncFromEditorDom();
  };

  const handleEditorKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'Enter' || event.shiftKey) return;
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0 || !editorRef.current) return;

    let node: Node | null = sel.getRangeAt(0).startContainer;
    let taskLi: HTMLLIElement | null = null;
    while (node && node !== editorRef.current) {
      if (
        node.nodeType === Node.ELEMENT_NODE &&
        (node as HTMLElement).tagName.toLowerCase() === 'li' &&
        (node as HTMLElement).querySelector(':scope > input[type="checkbox"]')
      ) {
        taskLi = node as HTMLLIElement;
        break;
      }
      node = node.parentNode;
    }
    if (!taskLi || !taskLi.parentElement) return;

    event.preventDefault();
    const currentText = (taskLi.textContent || '').trim();
    if (!currentText) {
      // Exit checklist on Enter in an empty task item.
      const list = taskLi.parentElement;
      const p = document.createElement('p');
      p.appendChild(document.createElement('br'));
      list.parentElement?.insertBefore(p, list.nextSibling);
      taskLi.remove();
      if (!list.children.length) list.remove();
      const nextRange = document.createRange();
      nextRange.selectNodeContents(p);
      nextRange.collapse(true);
      sel.removeAllRanges();
      sel.addRange(nextRange);
      syncFromEditorDom();
      return;
    }

    const newLi = document.createElement('li');
    newLi.setAttribute('data-task-item', 'true');
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.setAttribute('contenteditable', 'false');
    newLi.appendChild(cb);
    newLi.appendChild(document.createTextNode(' '));
    const span = document.createElement('span');
    span.appendChild(document.createElement('br'));
    newLi.appendChild(span);

    taskLi.parentElement.insertBefore(newLi, taskLi.nextSibling);
    const nextRange = document.createRange();
    nextRange.selectNodeContents(span);
    nextRange.collapse(true);
    sel.removeAllRanges();
    sel.addRange(nextRange);
    syncFromEditorDom();
  };

  const handleEditorClick = (event: React.MouseEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement | null;
    if (!target) return;
    if (target.tagName.toLowerCase() === 'a') {
      event.preventDefault();
    }
    if (
      target.tagName.toLowerCase() === 'input' &&
      (target as HTMLInputElement).type === 'checkbox'
    ) {
      window.requestAnimationFrame(() => syncFromEditorDom());
    }
  };

  const toolbarBtnClass =
    'p-1.5 rounded-sm text-slate-600 dark:text-slate-300 hover:bg-slate-200/80 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-100 transition-colors cursor-pointer';

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
        <label
          htmlFor={mode === 'markdown' ? 'deck-card-desc' : undefined}
          className="block text-xs font-medium text-slate-600 dark:text-slate-400"
        >
          {t.dialog.descriptionLabel}
        </label>
        <div
          className="inline-flex items-center p-0.5 bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md"
          role="tablist"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'rendered'}
            onClick={() => setMode('rendered')}
            className={`inline-flex items-center gap-1 px-2.5 py-0.5 text-[11px] font-medium rounded-sm transition-colors cursor-pointer ${
              mode === 'rendered'
                ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-2xs'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            <Eye className="w-3 h-3" aria-hidden="true" />
            <span>{t.dialog.renderedTab}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'markdown'}
            onClick={() => {
              if (mode === 'rendered') syncFromEditorDom();
              setLinkBarOpen(false);
              setMode('markdown');
            }}
            className={`inline-flex items-center gap-1 px-2.5 py-0.5 text-[11px] font-medium rounded-sm transition-colors cursor-pointer ${
              mode === 'markdown'
                ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-2xs'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            <FileCode2 className="w-3 h-3" aria-hidden="true" />
            <span>{t.dialog.markdownTab}</span>
          </button>
        </div>
      </div>

      {mode === 'rendered' ? (
        <div className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 overflow-hidden focus-within:border-emerald-600 dark:focus-within:border-emerald-500">
          {/* Nextcloud Deck Markdown-only Formatting Toolbar */}
          <div className="flex flex-wrap items-center gap-0.5 px-2 py-1.5 bg-slate-50 dark:bg-[#17212E] border-b border-slate-200 dark:border-slate-800">
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => toggleBlockTag('h1')}
              title="# H1"
              aria-label="H1"
              className={toolbarBtnClass}
            >
              <Heading1 className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => toggleBlockTag('h2')}
              title="## H2"
              aria-label="H2"
              className={toolbarBtnClass}
            >
              <Heading2 className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => toggleBlockTag('h3')}
              title="### H3"
              aria-label="H3"
              className={toolbarBtnClass}
            >
              <Heading3 className="w-3.5 h-3.5" />
            </button>
            <span className="w-px h-4 bg-slate-200 dark:bg-slate-700 mx-1" aria-hidden="true" />
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => runExecCommand('bold')}
              title="**Bold**"
              aria-label="Bold"
              className={toolbarBtnClass}
            >
              <Bold className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => runExecCommand('italic')}
              title="*Italic*"
              aria-label="Italic"
              className={toolbarBtnClass}
            >
              <Italic className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => runExecCommand('strikeThrough')}
              title="~~Strikethrough~~"
              aria-label="Strikethrough"
              className={toolbarBtnClass}
            >
              <Strikethrough className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={insertInlineCode}
              title="`Code`"
              aria-label="Inline Code"
              className={toolbarBtnClass}
            >
              <Code className="w-3.5 h-3.5" />
            </button>
            <span className="w-px h-4 bg-slate-200 dark:bg-slate-700 mx-1" aria-hidden="true" />
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => runExecCommand('insertUnorderedList')}
              title="- List"
              aria-label="Bullet List"
              className={toolbarBtnClass}
            >
              <List className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => runExecCommand('insertOrderedList')}
              title="1. List"
              aria-label="Numbered List"
              className={toolbarBtnClass}
            >
              <ListOrdered className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={insertChecklist}
              title="- [ ] Checklist"
              aria-label="Checklist"
              className={toolbarBtnClass}
            >
              <CheckSquare className="w-3.5 h-3.5" />
            </button>
            <span className="w-px h-4 bg-slate-200 dark:bg-slate-700 mx-1" aria-hidden="true" />
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => toggleBlockTag('blockquote')}
              title="> Quote"
              aria-label="Blockquote"
              className={toolbarBtnClass}
            >
              <Quote className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={insertCodeBlock}
              title="``` Code Block"
              aria-label="Code Block"
              className={toolbarBtnClass}
            >
              <SquareCode className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={openLinkBar}
              title="[Text](https://...)"
              aria-label="Link"
              className={toolbarBtnClass}
            >
              <Link2 className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={insertHorizontalRule}
              title="---"
              aria-label="Horizontal Rule"
              className={toolbarBtnClass}
            >
              <Minus className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Inline Safe Link Input Bar (strictly http/https/mailto) */}
          {linkBarOpen && (
            <div className="flex flex-wrap items-center gap-1.5 px-2.5 py-2 bg-slate-50/70 dark:bg-[#111821] border-b border-slate-200 dark:border-slate-800">
              <input
                type="text"
                value={linkText}
                onChange={(e) => setLinkText(e.target.value)}
                placeholder={t.dialog.insertLinkTextPlaceholder}
                className="w-32 px-2 py-1 text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
              />
              <input
                type="url"
                autoFocus
                value={linkUrl}
                onChange={(e) => {
                  setLinkUrl(e.target.value);
                  if (linkError) setLinkError(false);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    confirmInsertLink();
                  } else if (e.key === 'Escape') {
                    e.preventDefault();
                    setLinkBarOpen(false);
                  }
                }}
                placeholder={t.dialog.insertLinkUrlPlaceholder}
                className={`flex-1 min-w-[160px] px-2 py-1 text-xs font-mono bg-white dark:bg-slate-900 border rounded-sm text-slate-900 dark:text-slate-100 focus:outline-none ${
                  linkError
                    ? 'border-rose-600 dark:border-rose-500'
                    : 'border-slate-200 dark:border-slate-700 focus:border-emerald-600 dark:focus:border-emerald-500'
                }`}
              />
              <button
                type="button"
                onClick={confirmInsertLink}
                className="px-2.5 py-1 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-sm cursor-pointer"
              >
                {t.dialog.insertLinkConfirm}
              </button>
              <button
                type="button"
                onClick={() => setLinkBarOpen(false)}
                aria-label={t.dialog.cancel}
                className="p-1 text-slate-500 dark:text-slate-400 hover:bg-slate-200/70 dark:hover:bg-slate-800 rounded-sm cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {/* Rendered Editable WebView Canvas */}
          <div
            ref={editorRef}
            contentEditable
            suppressContentEditableWarning
            role="textbox"
            aria-multiline="true"
            aria-label={t.dialog.descriptionLabel}
            onInput={syncFromEditorDom}
            onBlur={syncFromEditorDom}
            onPaste={handlePastePlainText}
            onKeyDown={handleEditorKeyDown}
            onClick={handleEditorClick}
            className="min-h-[155px] max-h-[260px] overflow-y-auto px-3 py-2.5 text-xs leading-relaxed text-slate-900 dark:text-slate-100 focus:outline-none [&_h1]:text-base [&_h1]:font-bold [&_h1]:my-1.5 [&_h2]:text-sm [&_h2]:font-bold [&_h2]:my-1 [&_h3]:text-xs [&_h3]:font-bold [&_h3]:my-1 [&_p]:my-1 [&_ul]:list-disc [&_ul]:pl-5 [&_ul]:my-1 [&_ul[data-task-list]]:list-none [&_ul[data-task-list]]:pl-0.5 [&_li[data-task-item]]:flex [&_li[data-task-item]]:items-start [&_li[data-task-item]]:gap-1.5 [&_li[data-task-item]>input]:mt-0.5 [&_li[data-task-item]>input]:accent-emerald-700 dark:[&_li[data-task-item]>input]:accent-emerald-500 [&_ol]:list-decimal [&_ol]:pl-5 [&_ol]:my-1 [&_blockquote]:border-l-2 [&_blockquote]:border-emerald-600 dark:[&_blockquote]:border-emerald-500 [&_blockquote]:pl-2.5 [&_blockquote]:my-1.5 [&_blockquote]:italic [&_blockquote]:opacity-85 [&_code]:font-mono [&_code]:text-[11px] [&_code]:px-1 [&_code]:py-0.5 [&_code]:rounded [&_code]:bg-slate-100 dark:[&_code]:bg-slate-800 [&_pre]:my-1.5 [&_pre]:p-2 [&_pre]:rounded [&_pre]:bg-slate-100 dark:[&_pre]:bg-[#141C26] [&_pre]:font-mono [&_pre]:text-[11px] [&_pre]:overflow-x-auto [&_pre_code]:bg-transparent [&_pre_code]:p-0 [&_a]:text-emerald-700 dark:[&_a]:text-emerald-400 [&_a]:underline [&_hr]:my-2 [&_hr]:border-slate-200 dark:[&_hr]:border-slate-700"
          />
        </div>
      ) : (
        <textarea
          id="deck-card-desc"
          rows={7}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={t.dialog.descriptionPlaceholder}
          className="w-full px-3 py-2 text-xs font-mono leading-relaxed bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
        />
      )}

      <p className="mt-1 text-[10px] text-slate-400 dark:text-slate-500">
        {t.dialog.nextcloudSyntaxHint}
      </p>
    </div>
  );
}
