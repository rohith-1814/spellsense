"use client";

import { useEffect, useState, useRef, useCallback } from "react";
import {
  API_HEALTH_URL,
  changeAccountEmail,
  changeAccountPassword,
  clearSession,
  correctText,
  deleteAccount,
  deleteCorrectionHistory,
  deleteCustomCorrection,
  exportAccountData,
  getCurrentAccount,
  getAnalytics,
  getCustomCorrections,
  getUserSettings,
  hasStoredSession,
  loginAccount,
  logoutAccount,
  registerAccount,
  reportIncorrectSuggestion,
  saveCustomCorrection,
  saveUserSettings,
  type CorrectionResult,
  type Analytics,
  type Account,
  type CustomCorrection,
  type ErrorItem,
  type UserSettings,
} from "../lib/api";
import LiveEditor, { isEditorFont, type EditorFont } from "./LiveEditor";
import BrandMark from "./BrandMark";

const MODES = [
  { value: "english", label: "English" },
  { value: "general", label: "General" },
  { value: "academic", label: "Academic" },
  { value: "technical", label: "Technical" },
  { value: "programming", label: "Programming" },
  { value: "hinglish", label: "Hinglish" },
  { value: "tanglish", label: "Tanglish" },
];

const DEBOUNCE_MS = 700;
const MAX_DOCUMENT_BYTES = 5 * 1024 * 1024;
const MAX_DOCUMENT_CHARACTERS = 10000;

export default function Home() {
  const [text, setText] = useState("");
  const [editorFont, setEditorFont] = useState<EditorFont>("inter");
  const [documentName, setDocumentName] = useState("");
  const [documentError, setDocumentError] = useState("");
  const [readingDocument, setReadingDocument] = useState(false);
  const [mode, setMode] = useState("english");
  const [result, setResult] = useState<CorrectionResult | null>(null);
  const [selectedIssueStart, setSelectedIssueStart] = useState<number | null>(null);
  const [isDraggingFile, setIsDraggingFile] = useState(false);
  const [stats, setStats] = useState<Analytics | null>(null);
  const [customCorrections, setCustomCorrections] = useState<CustomCorrection[]>([]);
  const [customOriginal, setCustomOriginal] = useState("");
  const [customReplacement, setCustomReplacement] = useState("");
  const [customDictionaryError, setCustomDictionaryError] = useState("");
  const [savingCustomCorrection, setSavingCustomCorrection] = useState(false);
  const [account, setAccount] = useState<Account | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [accountError, setAccountError] = useState("");
  const [settingsError, setSettingsError] = useState("");
  const [settings, setSettings] = useState<UserSettings>({
    auto_correct_spelling: true,
    auto_correct_punctuation: false,
    confidence_threshold: 0.9,
    save_history: false,
    corrections_enabled: true,
  });
  const [undoText, setUndoText] = useState<string | null>(null);
  const [undoMessage, setUndoMessage] = useState("");
  const [autoCorrectionArmed, setAutoCorrectionArmed] = useState(true);
  const [feedbackMessage, setFeedbackMessage] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [useLocalModel, setUseLocalModel] = useState(true);
  const [engineStatus, setEngineStatus] = useState<"ollama" | "fallback" | "openai">("fallback");
  const debounceTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const correctionRequestId = useRef(0);
  const currentText = useRef(text);
  const documentInput = useRef<HTMLInputElement>(null);
  const settingsSaveSequence = useRef(0);

  async function loadStats() {
    try {
      setStats(await getAnalytics());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't load your correction history.");
    }
  }

  const loadAccountData = useCallback(async () => {
    const [currentAccount, currentSettings, customRules] = await Promise.all([
      getCurrentAccount(),
      getUserSettings(),
      getCustomCorrections(),
    ]);
    setAccount(currentAccount);
    setSettings(currentSettings);
    setCustomCorrections(customRules);
    setCustomDictionaryError("");
    await loadStats();
  }, []);

  async function loadEngineStatus() {
    try {
      const res = await fetch(API_HEALTH_URL);
      const data = await res.json();
      if (data.engine === "ollama" || data.engine === "fallback" || data.engine === "openai") {
        setEngineStatus(data.engine);
      }
    } catch {
      setEngineStatus("fallback");
    }
  }

  useEffect(() => {
    const savedFont = window.localStorage.getItem("spellsense-editor-font");
    if (savedFont && isEditorFont(savedFont)) setEditorFont(savedFont);
  }, []);

  const handleEditorFontChange = useCallback((font: EditorFont) => {
    setEditorFont(font);
    window.localStorage.setItem("spellsense-editor-font", font);
  }, []);

  useEffect(() => {
    loadEngineStatus();
    if (!hasStoredSession()) {
      setAuthLoading(false);
      return;
    }
    loadAccountData()
      .catch((e: unknown) => {
        clearSession();
        setAccountError(e instanceof Error ? e.message : "Your session expired. Please sign in again.");
      })
      .finally(() => setAuthLoading(false));
  }, [loadAccountData]);

  useEffect(() => {
    const expireSession = () => {
      setAccount(null);
      setAccountError("Your session expired. Please sign in again.");
    };
    window.addEventListener("spellsense:session-expired", expireSession);
    return () => window.removeEventListener("spellsense:session-expired", expireSession);
  }, []);

  const handleAuthentication = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAuthLoading(true);
    setAccountError("");
    try {
      if (authMode === "register") {
        await registerAccount(email, password);
      } else {
        await loginAccount(email, password);
      }
      await loadAccountData();
      setEmail("");
      setPassword("");
    } catch (e) {
      clearSession();
      setAccountError(e instanceof Error ? e.message : "Couldn't sign in.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogout = async () => {
    try {
      await logoutAccount();
    } catch (e) {
      setAccountError(e instanceof Error ? e.message : "Couldn't sign out cleanly.");
    } finally {
      clearSession();
      setAccount(null);
      setStats(null);
      setCustomCorrections([]);
      setText("");
      setResult(null);
    }
  };

  const persistSettings = async (nextSettings: UserSettings) => {
    const sequence = ++settingsSaveSequence.current;
    setSettings(nextSettings);
    setSettingsError("");
    try {
      const saved = await saveUserSettings(nextSettings);
      if (sequence === settingsSaveSequence.current) setSettings(saved);
    } catch (e) {
      if (sequence !== settingsSaveSequence.current) return;
      setSettingsError(e instanceof Error ? e.message : "Couldn't save your settings.");
      try {
        setSettings(await getUserSettings());
      } catch (reloadError) {
        setAccountError(reloadError instanceof Error ? reloadError.message : "Couldn't reload your settings.");
      }
    }
  };

  const updateSetting = <Key extends keyof UserSettings>(key: Key, value: UserSettings[Key]) => {
    void persistSettings({ ...settings, [key]: value });
  };

  const downloadAccountExport = async () => {
    setAccountError("");
    try {
      const data = await exportAccountData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const downloadUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = "spellsense-data-export.json";
      link.click();
      URL.revokeObjectURL(downloadUrl);
    } catch (e) {
      setAccountError(e instanceof Error ? e.message : "Couldn't export your data.");
    }
  };

  const handleDeleteHistory = async () => {
    if (!window.confirm("Delete your saved correction history? This cannot be undone.")) return;
    try {
      await deleteCorrectionHistory();
      setStats(null);
    } catch (e) {
      setAccountError(e instanceof Error ? e.message : "Couldn't delete your history.");
    }
  };

  const handleDeleteAccount = async () => {
    if (!window.confirm("Permanently delete your account, word fixes, settings, and saved data? This cannot be undone.")) return;
    setAccountError("");
    try {
      await deleteAccount();
      clearSession();
      setAccount(null);
      setStats(null);
      setCustomCorrections([]);
      setText("");
      setResult(null);
    } catch (e) {
      setAccountError(e instanceof Error ? e.message : "Couldn't delete your account.");
    }
  };

  const handleChangeEmail = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAccountError("");
    try {
      const updatedAccount = await changeAccountEmail(email, currentPassword);
      setAccount(updatedAccount);
      setEmail("");
      setCurrentPassword("");
    } catch (e) {
      setAccountError(e instanceof Error ? e.message : "Couldn't update your email.");
    }
  };

  const handleChangePassword = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAccountError("");
    try {
      await changeAccountPassword(currentPassword, newPassword);
      clearSession();
      setAccount(null);
      setAuthMode("login");
      setPassword("");
      setCurrentPassword("");
      setNewPassword("");
      setAccountError("Password updated. Sign in again with your new password.");
    } catch (e) {
      setAccountError(e instanceof Error ? e.message : "Couldn't update your password.");
    }
  };

  const handleIncorrectSuggestion = async (item: ErrorItem) => {
    setFeedbackMessage("");
    try {
      await reportIncorrectSuggestion(item.original, item.corrected, item.category);
      setFeedbackMessage("Thanks. We recorded that this suggestion was incorrect.");
    } catch (e) {
      setFeedbackMessage(e instanceof Error ? e.message : "Couldn't submit your feedback.");
    }
  };

  const undoLastCorrection = () => {
    if (undoText === null) return;
    const restoredText = undoText;
    setUndoText(null);
    setUndoMessage("");
    setAutoCorrectionArmed(false);
    currentText.current = restoredText;
    setText(restoredText);
    setResult(null);
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    if (restoredText.trim()) {
      debounceTimer.current = setTimeout(() => runCorrection(restoredText), DEBOUNCE_MS);
    }
  };

  useEffect(() => {
    currentText.current = text;
  }, [text]);

  const runCorrection = useCallback(async (inputText: string) => {
    if (!inputText.trim() || !account || !settings.corrections_enabled) {
      setResult(null);
      return;
    }
    const requestId = ++correctionRequestId.current;
    setLoading(true);
    setError("");
    try {
      const resolvedMode = mode === "english" ? "general" : mode;
      const language =
        mode === "hinglish" ? "English + Hindi"
        : mode === "tanglish" ? "English + Tamil"
        : "English";
      const data = await correctText({
        text: inputText,
        mode: resolvedMode,
        language,
        use_local_model: useLocalModel,
      });
      if (requestId !== correctionRequestId.current || currentText.current !== inputText) return;
      setResult(data);
      setSelectedIssueStart(data.errors.find((item) => item.start != null)?.start ?? null);
      setEngineStatus(data.engine || (useLocalModel ? "ollama" : "fallback"));
      if (settings.save_history) await loadStats();
    } catch (e) {
      if (requestId !== correctionRequestId.current) return;
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      if (requestId === correctionRequestId.current) setLoading(false);
    }
  }, [account, mode, settings.corrections_enabled, settings.save_history, useLocalModel]);

  const handleDocumentSelection = useCallback(async (file: File) => {
    setDocumentError("");
    setReadingDocument(true);
    try {
      if (file.size > MAX_DOCUMENT_BYTES) {
        throw new Error("This file is larger than 5 MB. Choose a smaller document.");
      }

      const extension = file.name.split(".").pop()?.toLowerCase();
      let extractedText: string;
      if (extension === "txt" || extension === "md") {
        extractedText = new TextDecoder().decode(await file.arrayBuffer());
      } else if (extension === "docx") {
        const mammoth = await import("mammoth");
        const document = await mammoth.default.extractRawText({ arrayBuffer: await file.arrayBuffer() });
        extractedText = document.value;
      } else if (extension === "pdf") {
        const pdfjs = await import("pdfjs-dist");
        pdfjs.GlobalWorkerOptions.workerSrc = new URL(
          "pdfjs-dist/build/pdf.worker.min.mjs",
          import.meta.url,
        ).toString();
        const pdf = await pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()) }).promise;
        const pages: string[] = [];
        let extractedCharacters = 0;
        try {
          for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber += 1) {
            const page = await pdf.getPage(pageNumber);
            const content = await page.getTextContent();
            const pageText = content.items
              .map((item) => ("str" in item ? item.str : ""))
              .filter(Boolean)
              .join(" ");
            pages.push(pageText);
            extractedCharacters += pageText.length + 1;
            if (extractedCharacters > MAX_DOCUMENT_CHARACTERS) {
              throw new Error("This document contains more than 10,000 characters. Split it into smaller files.");
            }
          }
        } finally {
          await pdf.destroy();
        }
        extractedText = pages.join("\n");
      } else {
        throw new Error("Choose a .txt, .md, .docx, or .pdf document.");
      }

      extractedText = extractedText.replace(/\u0000/g, "").trim();
      if (!extractedText) {
        throw new Error(extension === "pdf"
          ? "No selectable text found. Scanned-image PDFs need OCR before they can be reviewed."
          : "No text was found in this document.");
      }
      if (extractedText.length > MAX_DOCUMENT_CHARACTERS) {
        throw new Error("This document contains more than 10,000 characters. Split it into smaller files.");
      }

      currentText.current = extractedText;
      setText(extractedText);
      setDocumentName(file.name);
      setUndoText(null);
      setUndoMessage("");
      setAutoCorrectionArmed(false);
      setLoading(false);
      setResult(null);
      setSelectedIssueStart(null);
      setError("");
      correctionRequestId.current += 1;
      if (debounceTimer.current) clearTimeout(debounceTimer.current);
      if (settings.corrections_enabled) {
        debounceTimer.current = setTimeout(() => runCorrection(extractedText), DEBOUNCE_MS);
      }
    } catch (uploadError) {
      setDocumentError(uploadError instanceof Error
        ? uploadError.message
        : "Couldn't read this document. Try another file.");
    } finally {
      setReadingDocument(false);
    }
  }, [runCorrection, settings.corrections_enabled]);

  const handleFindErrors = useCallback(() => {
    if (!text.trim()) {
      setError("Add text or choose a document before finding errors.");
      return;
    }
    if (!settings.corrections_enabled) {
      setError("Enable suggestions in your correction settings to find errors.");
      return;
    }
    setError("");
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    void runCorrection(text);
  }, [runCorrection, settings.corrections_enabled, text]);

  const goToIssue = useCallback((direction: -1 | 1) => {
    if (!result?.errors.length) return;
    const positioned = result.errors.filter((item) => item.start != null);
    if (!positioned.length) return;
    const currentIndex = positioned.findIndex((item) => item.start === selectedIssueStart);
    const nextIndex = currentIndex < 0
      ? direction === 1 ? 0 : positioned.length - 1
      : (currentIndex + direction + positioned.length) % positioned.length;
    const nextStart = positioned[nextIndex].start;
    if (nextStart != null) setSelectedIssueStart(nextStart);
  }, [result, selectedIssueStart]);

  const downloadCorrectedText = () => {
    if (!result || result.original !== text) return;
    const blob = new Blob([result.corrected], { type: "text/plain;charset=utf-8" });
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const baseName = documentName.replace(/\.[^.]+$/, "").replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_");
    link.href = downloadUrl;
    link.download = `${baseName || "spellsense"}-corrected.txt`;
    link.click();
    URL.revokeObjectURL(downloadUrl);
  };

  // Debounced auto-analysis on text change
  const handleTextChange = useCallback((val: string) => {
    currentText.current = val;
    setUndoText(null);
    setUndoMessage("");
    setFeedbackMessage("");
    setResult(null);
    setSelectedIssueStart(null);
    setError("");
    setAutoCorrectionArmed(true);
    setText(val);
    correctionRequestId.current += 1;
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    if (!val.trim() || !settings.corrections_enabled) { setResult(null); return; }
    debounceTimer.current = setTimeout(() => {
      runCorrection(val);
    }, DEBOUNCE_MS);
  }, [runCorrection, settings.corrections_enabled]);

  // Apply a fix from the editor or sidebar click
  const handleApplyFix = useCallback((original: string, corrected: string, start?: number | null, end?: number | null) => {
    const previousText = currentText.current;
    const validRange = start != null && end != null && start >= 0 && end > start &&
      end <= previousText.length && previousText.slice(start, end) === original;
    const index = validRange ? start : previousText.indexOf(original);
    if (index < 0) return;
    const updated = previousText.slice(0, index) + corrected + previousText.slice(index + original.length);
    currentText.current = updated;
    setUndoText(previousText);
    setUndoMessage(`Changed “${original}” to “${corrected}”.`);
    setAutoCorrectionArmed(false);
    setText(updated);
    setFeedbackMessage("");
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    debounceTimer.current = setTimeout(() => runCorrection(updated), DEBOUNCE_MS);
  }, [runCorrection]);

  async function handleSaveCustomCorrection(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSavingCustomCorrection(true);
    setCustomDictionaryError("");
    try {
      const saved = await saveCustomCorrection(customOriginal, customReplacement);
      setCustomCorrections((current) => [
        ...current.filter((entry) => entry.id !== saved.id),
        saved,
      ].sort((a, b) => a.original.localeCompare(b.original)));
      setCustomOriginal("");
      setCustomReplacement("");
      if (text.trim()) await runCorrection(text);
    } catch (e) {
      setCustomDictionaryError(e instanceof Error ? e.message : "Couldn't save this correction.");
    } finally {
      setSavingCustomCorrection(false);
    }
  }

  async function handleDeleteCustomCorrection(id: number) {
    setCustomDictionaryError("");
    try {
      await deleteCustomCorrection(id);
      setCustomCorrections((current) => current.filter((entry) => entry.id !== id));
      if (text.trim()) await runCorrection(text);
    } catch (e) {
      setCustomDictionaryError(e instanceof Error ? e.message : "Couldn't remove this correction.");
    }
  }

  // Re-run when mode changes
  useEffect(() => {
    if (text.trim()) {
      if (debounceTimer.current) clearTimeout(debounceTimer.current);
      debounceTimer.current = setTimeout(() => runCorrection(text), 300);
    }
  }, [mode, useLocalModel, settings.corrections_enabled, account]);

  if (authLoading) {
    return <main className="auth-shell"><div className="auth-card">Loading your private workspace…</div></main>;
  }

  if (!account) {
    return (
      <main className="auth-shell">
        <section className="auth-card" aria-labelledby="auth-heading">
          <BrandMark size={48} />
          <p className="eyebrow">YOUR PRIVATE WRITING SPACE</p>
          <h1 id="auth-heading">{authMode === "login" ? "Welcome back." : "Create your account."}</h1>
          <p>Sign in to access your personal settings and word fixes. Drafts are not saved unless you opt in.</p>
          <form className="auth-form" onSubmit={handleAuthentication}>
            <label>Email address
              <input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
            </label>
            <label>Password
              <input
                type="password"
                autoComplete={authMode === "login" ? "current-password" : "new-password"}
                minLength={authMode === "register" ? 12 : 1}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </label>
            {authMode === "register" && <small>Use at least 12 characters.</small>}
            {accountError && <p className="dictionary-error" role="alert">{accountError}</p>}
            <button className="dictionary-submit" disabled={authLoading}>
              {authLoading ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"}
            </button>
          </form>
          <button
            className="auth-mode-button"
            type="button"
            onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setAccountError(""); }}
          >
            {authMode === "login" ? "New to SpellSense? Create an account" : "Already have an account? Sign in"}
          </button>
        </section>
      </main>
    );
  }

  return (
    <main className="studio-shell">
      <header className="app-header">
        <a className="brand-wrap app-brand" href="#editor" aria-label="SpellSense home">
          <BrandMark size={44} />
          <div className="brand-copy">
            <div className="brand-name">SpellSense</div>
            <div className="brand-subtitle">A better way to write</div>
          </div>
        </a>
        <nav className="app-navigation" aria-label="Main navigation">
          <a className="nav-link active" href="#editor">Writing desk</a>
          <a className="nav-link" href="#review">Your review</a>
          <a className="nav-link" href="#integrations">Use on mobile</a>
        </nav>
        <div className="header-profile">
          <span className="profile-indicator" />
          <span>{account.email}</span>
          <button type="button" className="account-action" onClick={handleLogout}>Sign out</button>
        </div>
      </header>

      <div className="workspace-layout">
        <aside className="sidebar-panel" id="review">
        <div className="sidebar-heading">
          <div className="eyebrow">YOUR WORKSPACE</div>
          <h2>Review &amp; refine</h2>
          <p>A thoughtful second look at every sentence.</p>
        </div>

        {/* Engine toggle */}
        <div className="sidebar-section compact-row">
          <label className="toggle-wrap">
            <input
              type="checkbox"
              checked={useLocalModel}
              onChange={(e) => setUseLocalModel(e.target.checked)}
            />
            <span>Use local model</span>
          </label>
          <span className={`status-pill ${engineStatus === "ollama" ? "status-ollama" : engineStatus === "openai" ? "status-openai" : "status-fallback"}`}>
            {engineStatus === "ollama" ? "● Ollama" : engineStatus === "openai" ? "● OpenAI" : "● Fallback"}
          </span>
        </div>

        <section className="sidebar-section widget-card integration-card" id="integrations" aria-labelledby="integration-title">
          <div className="section-label">SpellSense on your phone</div>
          <h3 id="integration-title">Use it while you type</h3>
          <p className="integration-intro">
            Sign into the native SpellSense app with this account, then enable the platform integration.
            Android and iOS support different kinds of text fields.
          </p>
          <details className="integration-platform">
            <summary>Android setup</summary>
            <ol>
              <li>Install the Android app and sign in with this SpellSense account.</li>
              <li>Set your HTTPS API address; use <code>10.0.2.2</code> only in the Android emulator.</li>
              <li>Choose <strong>Enable live corrections</strong>, then turn on SpellSense in Android Accessibility settings.</li>
            </ol>
            <p>It checks supported editable fields. Password fields are excluded; some apps do not expose editable text to accessibility services.</p>
          </details>
          <details className="integration-platform">
            <summary>iPhone setup</summary>
            <ol>
              <li>Install the SpellSense host app and keyboard, then sign in with this account.</li>
              <li>In iOS Settings, open <strong>General → Keyboard → Keyboards → Add New Keyboard</strong> and select SpellSense.</li>
              <li>Enable <strong>Allow Full Access</strong> if you want the keyboard to contact your correction server.</li>
            </ol>
            <p>iOS keyboards see only the text context iOS shares near the cursor. Some apps and secure fields disable third-party keyboards.</p>
          </details>
          <p className="integration-limit">
            No mobile integration can guarantee support in every app. Text is sent to your configured SpellSense server for analysis; neither client records the screen.
          </p>
        </section>

        {/* Language/mode selector */}
        <div className="sidebar-section widget-card settings-card">
          <div className="section-label">Writing style</div>
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            {MODES.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        </div>

        <section className="sidebar-section widget-card settings-card" aria-labelledby="correction-settings-title">
          <div className="section-label">Personal preferences</div>
          <h3 id="correction-settings-title">Correction settings</h3>
          <label className="toggle-wrap">
            <input type="checkbox" checked={settings.corrections_enabled}
              onChange={(event) => updateSetting("corrections_enabled", event.target.checked)} />
            <span>Enable suggestions</span>
          </label>
          <label className="toggle-wrap">
            <input type="checkbox" checked={settings.auto_correct_spelling}
              onChange={(event) => updateSetting("auto_correct_spelling", event.target.checked)} />
            <span>Auto-fix high-confidence spelling</span>
          </label>
          <label className="toggle-wrap">
            <input type="checkbox" checked={settings.auto_correct_punctuation}
              onChange={(event) => updateSetting("auto_correct_punctuation", event.target.checked)} />
            <span>Auto-fix punctuation</span>
          </label>
          <label className="setting-range">
            <span>Auto-fix confidence: {Math.round(settings.confidence_threshold * 100)}%</span>
            <input type="range" min="0.9" max="1" step="0.01" value={settings.confidence_threshold}
              onChange={(event) => updateSetting("confidence_threshold", Number(event.target.value))} />
          </label>
          <label className="toggle-wrap">
            <input type="checkbox" checked={settings.save_history}
              onChange={(event) => updateSetting("save_history", event.target.checked)} />
            <span>Save correction history (off by default)</span>
          </label>
          {settingsError && <p className="dictionary-error" role="alert">{settingsError}</p>}
          <p className="privacy-note">Text is analyzed to provide suggestions. Correction history is saved only when enabled.</p>
        </section>

        <section className="sidebar-section widget-card settings-card account-settings" aria-labelledby="account-controls-title">
          <div className="section-label">Account &amp; privacy</div>
          <h3 id="account-controls-title">Your data</h3>
          <button type="button" className="account-action" onClick={downloadAccountExport}>Export my data</button>
          <button type="button" className="account-action" onClick={handleDeleteHistory}>Delete correction history</button>
          <form className="dictionary-form" onSubmit={handleChangeEmail}>
            <label><span>New email</span><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
            <label><span>Current password</span><input type="password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label>
            <button className="dictionary-submit">Update email</button>
          </form>
          <form className="dictionary-form" onSubmit={handleChangePassword}>
            <label><span>Current password</span><input type="password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label>
            <label><span>New password (12+ characters)</span><input type="password" minLength={12} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required /></label>
            <button className="dictionary-submit">Update password</button>
          </form>
          <button type="button" className="account-action danger-action" onClick={handleDeleteAccount}>Delete account permanently</button>
          {accountError && <p className="dictionary-error" role="alert">{accountError}</p>}
        </section>

        <section className="sidebar-section widget-card personal-dictionary" aria-labelledby="personal-dictionary-title">
          <div className="section-header-row">
            <div>
              <div className="section-label">Personal dictionary</div>
              <h3 id="personal-dictionary-title">Your word fixes</h3>
            </div>
            <span className="dictionary-count">{customCorrections.length}</span>
          </div>
          <p className="dictionary-description">Teach SpellSense names, specialist terms, and your preferred spellings.</p>
          <form className="dictionary-form" onSubmit={handleSaveCustomCorrection}>
            <label>
              <span>When I write</span>
              <input
                value={customOriginal}
                onChange={(event) => setCustomOriginal(event.target.value)}
                maxLength={100}
                placeholder="e.g. teh"
                required
              />
            </label>
            <label>
              <span>Change it to</span>
              <input
                value={customReplacement}
                onChange={(event) => setCustomReplacement(event.target.value)}
                maxLength={100}
                placeholder="e.g. the"
                required
              />
            </label>
            <button className="dictionary-submit" disabled={savingCustomCorrection}>
              {savingCustomCorrection ? "Saving…" : "Add word fix"}
            </button>
          </form>
          {customDictionaryError && <p className="dictionary-error" role="alert">{customDictionaryError}</p>}
          {customCorrections.length > 0 ? (
            <ul className="dictionary-list">
              {customCorrections.map((entry) => (
                <li className="dictionary-entry" key={entry.id}>
                  <span className="dictionary-pair">
                    <del>{entry.original}</del>
                    <span aria-hidden="true">→</span>
                    <strong>{entry.corrected}</strong>
                  </span>
                  <button
                    className="dictionary-remove"
                    type="button"
                    onClick={() => handleDeleteCustomCorrection(entry.id)}
                    aria-label={`Remove correction ${entry.original} to ${entry.corrected}`}
                    title="Remove correction"
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="dictionary-empty">Your saved word fixes will appear here.</p>
          )}
        </section>

        {/* Analyzing indicator */}
        {loading && (
          <div className="analyzing-bar">
            <span className="analyzing-pulse" />
            Analyzing…
          </div>
        )}

        {error && <div className="error-box">{error}</div>}

        {/* Findings */}
        <div className="sidebar-section widget-card findings-panel">
          <div className="section-header-row">
            <div className="section-label">Suggestions</div>
            {result && <span className="count-badge">{result.total_errors} issues</span>}
          </div>
          {result?.errors.length ? (
            <div className="issue-navigation" aria-label="Navigate found errors">
              <span>
                Issue {Math.max(1, result.errors.findIndex((item) => item.start === selectedIssueStart) + 1)} of {result.errors.length}
              </span>
              <div>
                <button type="button" onClick={() => goToIssue(-1)} aria-label="Previous issue">Previous</button>
                <button type="button" onClick={() => goToIssue(1)} aria-label="Next issue">Next</button>
              </div>
            </div>
          ) : null}

          {result ? (
            <>
              <div className="result-box">
                <strong>Corrected text</strong>
                <p>{result.corrected || "No correction needed."}</p>
                {documentName && (
                  <button
                    className="corrected-download"
                    type="button"
                    onClick={downloadCorrectedText}
                    disabled={result.original !== text}
                  >
                    Download corrected text
                  </button>
                )}
              </div>

              {result.errors.length > 0 ? (
                result.errors.map((item, index) => (
                    <div className="issue-item" key={index}>
                      <button
                        className={`suggestion-apply issue-locate${item.start === selectedIssueStart ? " selected" : ""}`}
                        type="button"
                        onClick={() => item.start != null && setSelectedIssueStart(item.start)}
                        disabled={item.start == null}
                        title="Find this error in the draft"
                        aria-label={`Find ${item.original} in the draft`}
                      >
                        <div className="issue-title">
                          <del>{item.original}</del>
                          <span>→</span>
                          <strong>{item.corrected}</strong>
                          <span className={`cat-tag cat-${item.category}`}>{item.category.replace("_", " ")}</span>
                        </div>
                      </button>
                      <button
                        className="issue-apply-button"
                        type="button"
                        onClick={() => handleApplyFix(item.original, item.corrected, item.start, item.end)}
                      >
                        Apply fix
                      </button>
                      <div className="suggestion-meta">
                        <small>{Math.round(item.confidence * 100)}% confidence</small>
                        <button type="button" className="feedback-action" onClick={() => handleIncorrectSuggestion(item)}>Wrong suggestion?</button>
                      </div>
                      <p>{item.reason}</p>
                    </div>
                ))
              ) : (
                <div className="success-box">✓ No meaningful issues detected.</div>
              )}
            </>
          ) : (
            <div className="empty-state-box">
              {text.trim()
                ? "Your draft is being reviewed."
                : "Suggestions will appear here as you write."}
            </div>
          )}
        </div>

        {/* Stats */}
        <div className="sidebar-section widget-card stats-panel">
          <div className="stats-row">
            <span>Words improved</span>
            <strong>{stats?.total_corrections ?? 0}</strong>
          </div>
          <div className="mistake-list">
            {stats?.common_mistakes.length ? (
              stats.common_mistakes.slice(0, 4).map((item, index) => (
                <div key={index} className="mistake-row">
                  <span><del>{item.original}</del> → <strong>{item.corrected}</strong></span>
                  <em>{item.count}×</em>
                </div>
              ))
            ) : (
              <p className="empty-state">No personal profile yet.</p>
            )}
          </div>
        </div>
        </aside>

        <section className="screen-panel" id="editor">
          <div className="editor-column">
            <div className="editor-intro">
              <div className="eyebrow">THE WRITING DESK</div>
              <h1>Make every word <em>matter.</em></h1>
              <p>Your ideas, polished with care. Write naturally; SpellSense will catch the little things.</p>
              <div className="document-meta">
                <span className="document-meta-dot" />
                <span>{documentName || "Untitled draft"}</span>
                <span className="meta-separator">/</span>
                <span>Live review on</span>
              </div>
            </div>
            <section
              className={`document-upload${isDraggingFile ? " is-dragging" : ""}`}
              aria-label="Review a document"
              onDragEnter={(event) => {
                event.preventDefault();
                setIsDraggingFile(true);
              }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                  setIsDraggingFile(false);
                }
              }}
              onDrop={(event) => {
                event.preventDefault();
                setIsDraggingFile(false);
                const file = event.dataTransfer.files[0];
                if (file) void handleDocumentSelection(file);
              }}
            >
              <input
                ref={documentInput}
                className="document-file-input"
                type="file"
                accept=".txt,.md,.docx,.pdf,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/pdf"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) void handleDocumentSelection(file);
                }}
                aria-label="Choose a document to review"
              />
              <div className="document-upload-copy">
                <strong>Review a document</strong>
                <span>TXT, Markdown, Word, or searchable PDF · up to 5 MB</span>
              </div>
              <button
                className="document-upload-button"
                type="button"
                disabled={readingDocument}
                onClick={() => documentInput.current?.click()}
              >
                {readingDocument ? "Reading…" : "Choose file"}
              </button>
              <button
                className="find-errors-button"
                type="button"
                disabled={loading || readingDocument || !text.trim()}
                onClick={handleFindErrors}
              >
                {loading ? "Finding errors…" : "Find errors"}
              </button>
              <p className="document-upload-privacy">
                Drop a file here or browse. Files are read in your browser, not stored. Extracted text is sent to your configured SpellSense server for review.
                Scanned PDFs need OCR first; documents are limited to 10,000 characters.
              </p>
              {documentError && <p className="document-upload-error" role="alert">{documentError}</p>}
            </section>
            <LiveEditor
              text={text}
              result={result}
              selectedIssueStart={selectedIssueStart}
              onSelectIssue={setSelectedIssueStart}
              fontFamily={editorFont}
              onFontFamilyChange={handleEditorFontChange}
              autoCorrectSpelling={settings.auto_correct_spelling}
              autoCorrectPunctuation={settings.auto_correct_punctuation}
              confidenceThreshold={settings.confidence_threshold}
              autoCorrectionArmed={autoCorrectionArmed}
              onAutoCorrectSpellingChange={(enabled) => updateSetting("auto_correct_spelling", enabled)}
              onChange={handleTextChange}
              onApplyFix={handleApplyFix}
            />
            {(undoMessage || feedbackMessage) && (
              <div className="editor-feedback" role="status">
                <span>{undoMessage || feedbackMessage}</span>
                {undoText !== null && <button type="button" onClick={undoLastCorrection}>Undo</button>}
              </div>
            )}
            <footer className="workspace-footer">
              <span>Write with confidence.</span>
              <span>Your words remain yours.</span>
            </footer>
          </div>
        </section>
      </div>
    </main>
  );
}
