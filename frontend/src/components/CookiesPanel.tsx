import { useEffect, useState } from "react";
import { Cookie, FileText, Globe, KeyRound, Loader2, Lock, ShieldAlert, TestTube2, Trash2 } from "lucide-react";
import { clearCookiePrefs, saveCookiePrefs, testCookiePrefs } from "../api";
import { useToast } from "../ctx";
import { CookieStatus, CookieTestResult } from "../types";
import { BTN_DANGER, BTN_PRIMARY, BTN_SECONDARY, CARD, INPUT, LABEL } from "../ui";

type Mode = "none" | "file" | "browser";

/** Domain used when the pasted text is a bare `Cookie:` header. */
const SITE_DOMAINS: [string, string][] = [
  [".youtube.com", "YouTube"],
  [".instagram.com", "Instagram"],
  [".x.com", "X / Twitter"],
  [".reddit.com", "Reddit"],
  [".tiktok.com", "TikTok"],
];

function Step({ n, children }: { n: number; children: React.ReactNode }) {
  return (
    <li className="flex gap-2">
      <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-acc/10 text-[0.6875rem] font-bold text-accText">
        {n}
      </span>
      <span>{children}</span>
    </li>
  );
}

export default function CookiesPanel({
  status,
  refresh,
}: {
  status: CookieStatus | null;
  refresh: () => Promise<CookieStatus>;
}) {
  const toast = useToast();
  const [mode, setMode] = useState<Mode>("none");
  const [browser, setBrowser] = useState("chrome");
  const [text, setText] = useState("");
  const [domain, setDomain] = useState(".youtube.com");
  const [merge, setMerge] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [result, setResult] = useState<CookieTestResult | null>(null);

  // keep the selected mode in sync with the server state - but never clobber
  // a selection the user is mid-way through (a background refetch must not
  // revert "Paste cookies file" back to "Don't sign in" before they hit Save).
  const [modeTouched, setModeTouched] = useState(false);
  useEffect(() => {
    if (status && !modeTouched) setMode(status.source);
  }, [status?.source, modeTouched]); // eslint-disable-line react-hooks/exhaustive-deps
  const active = status && status.source !== "none";

  const save = async () => {
    setSaving(true);
    setResult(null);
    try {
      if (mode === "none") {
        await saveCookiePrefs({ source: "none" });
        toast.push("info", "Cookie sign-in disabled - downloads run signed out.");
      } else if (mode === "browser") {
        await saveCookiePrefs({ source: "browser", browser });
        toast.push("success", `Will use cookies from ${browser}.`);
      } else {
        await saveCookiePrefs({ source: "file", cookies_text: text, domain, merge });
        toast.push("success", "Cookies saved locally - sign-in enabled.");
        setText("");
      }
      await refresh();
      setModeTouched(false);
    } catch (e: any) {
      toast.push("error", e.message);
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    setTesting(true);
    setResult(null);
    try {
      const r = await testCookiePrefs();
      setResult(r);
      if (r.ok) toast.push("success", "Cookie sign-in works.");
    } catch (e: any) {
      toast.push("error", e.message);
    } finally {
      setTesting(false);
    }
  };

  const clear = async () => {
    if (!confirm("Delete the stored cookies file and disable sign-in?")) return;
    setClearing(true);
    try {
      await clearCookiePrefs();
      setText("");
      setResult(null);
      await refresh();
      toast.push("info", "Cookies cleared.");
    } catch (e: any) {
      toast.push("error", e.message);
    } finally {
      setClearing(false);
      setModeTouched(false);
    }
  };

  const statusText = !status
    ? "Loading..."
    : status.source === "file" && status.file_present
      ? `Active - cookie file with ${status.cookie_count} cookie${status.cookie_count === 1 ? "" : "s"} for ${(status.domains || []).join(", ") || "your sites"}`
      : status.source === "browser"
        ? `Active - reading cookies from ${status.browser} on every download (close ${status.browser} fully first)`
        : "Not configured - downloads run signed out";

  return (
    <div className="space-y-4" data-testid="cookies-panel">
      {/* current state */}
      <div className={`${CARD} p-4`}>
        <div className="flex flex-wrap items-center gap-3">
          <Cookie size={22} className={active ? "text-ok" : "text-ink3"} />
          <div className="min-w-0 flex-1">
            <h3 className="font-mono text-sm font-semibold uppercase tracking-[0.08em] text-ink">sign-in status</h3>
            <p className="mt-0.5 flex items-center gap-2 font-mono text-xs text-ink2">
              <span className={`inline-block h-1.5 w-1.5 rounded-[2px] ${active ? "bg-ok" : "bg-ink3"}`} aria-hidden />
              {statusText}
            </p>
          </div>
          {active && (
            <button onClick={clear} disabled={clearing} className={`${BTN_DANGER} py-1.5 text-xs`}>
              {clearing ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
              clear cookies
            </button>
          )}
        </div>
      </div>

      {/* explanation */}
      <div className={`${CARD} space-y-3 p-4 text-sm leading-relaxed text-ink`}>
        <h3 className="font-semibold text-ink">When do I need this?</h3>
        <p>
          YouTube&apos;s bot check, age-restricted videos, and posts on Instagram, X, Reddit or TikTok that need a login.
          Sending <strong className="text-ink">your own session cookies</strong> is ordinary sign-in: what you cannot
          open in your browser stays closed. Instagram profile pictures also come in full size when you are signed in.
        </p>
      </div>

      {/* mode selection */}
      <div className={`${CARD} space-y-4 p-4`}>
        <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Sign-in method">
          {(
            [
              ["none", "Don't sign in", Globe],
              ["browser", "Use browser cookies", KeyRound],
              ["file", "Paste cookies file", FileText],
            ] as [Mode, string, React.ElementType][]
          ).map(([m, label, Icon]) => (
            <button
              key={m}
              role="radio"
              aria-checked={mode === m}
              onClick={() => {
                setMode(m);
                setModeTouched(true);
              }}
              className={`flex items-center gap-2 rounded-sm border px-3 py-2.5 text-sm font-medium ${
                mode === m ? "border-acc bg-acc/10 text-accText" : "border-line text-ink2"
              }`}
            >
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>

        {mode === "browser" && (
          <div className="space-y-2">
            <label className={LABEL} htmlFor="cookiebrowser">
              Browser to read cookies from
            </label>
            <select id="cookiebrowser" value={browser} onChange={(e) => setBrowser(e.target.value)} className={INPUT}>
              {(status?.supported_browsers || ["chrome", "firefox", "edge"]).map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
            <ul className="list-disc space-y-1 pl-5 text-xs text-ink2">
              <li>
                Fully close the browser (all windows) before downloading, otherwise its cookie database is locked and
                yt-dlp cannot read it.
              </li>
              <li>
                Sign in to the site in that browser at least once.
              </li>
              <li>
                On Windows, Chrome/Edge cookies are encrypted per user - run the app under the same Windows user as the
                browser.
              </li>
            </ul>
          </div>
        )}

        {mode === "file" && (
          <div className="space-y-3">
            <div>
              <label className={LABEL} htmlFor="cookietext">
                cookies.txt export or Cookie header
              </label>
              <textarea
                id="cookietext"
                value={text}
                onChange={(e) => setText(e.target.value)}
                rows={7}
                spellCheck={false}
                autoComplete="off"
                placeholder={
                  "# Netscape HTTP Cookie File\n.example.com\tTRUE\t/\tTRUE\t1900000000\tNAME\t...\n\n-- or a single line: --\nNAME=...; OTHER=..."
                }
                className={`${INPUT} mt-1 font-mono text-xs`}
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className={LABEL} htmlFor="cookiedomain">
                  site (for a pasted Cookie header)
                </label>
                <select
                  id="cookiedomain"
                  value={domain}
                  onChange={(e) => setDomain(e.target.value)}
                  className={`${INPUT} mt-1`}
                >
                  {SITE_DOMAINS.map(([d, l]) => (
                    <option key={d} value={d}>
                      {l}
                    </option>
                  ))}
                </select>
              </div>
              <label className="flex items-end gap-2 pb-2 text-sm text-ink">
                <input type="checkbox" checked={merge} onChange={(e) => setMerge(e.target.checked)} className="accent-acc" />
                keep cookies already saved for other sites
              </label>
            </div>
            <details className="rounded-sm bg-elev p-3 text-xs text-ink2">
              <summary className="cursor-pointer font-medium text-ink">How do I get my cookies? (2 ways)</summary>
              <ol className="mt-2 space-y-2">
                <Step n={1}>Log in to the site in your normal browser.</Step>
                <Step n={2}>
                  Install a cookie-export extension such as &quot;Get cookies.txt LOCALLY&quot; (Chrome/Edge/Firefox
                  store).
                </Step>
                <Step n={3}>
                  On that site, click the extension and export the cookies for the current site.
                </Step>
                <Step n={4}>
                  Open the downloaded .txt file, copy <em>everything</em> and paste it into the box above.
                </Step>
                <Step n={5}>
                  Or with devtools: F12 &rarr; Network tab &rarr; refresh the page &rarr; click the first request
                  &rarr; under &quot;Request Headers&quot; copy the whole <code>Cookie:</code> value and paste it above.
                </Step>
              </ol>
            </details>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3 ">
          <button onClick={save} disabled={saving} className={BTN_PRIMARY}>
            {saving ? <Loader2 size={15} className="animate-spin" /> : <Lock size={15} />}
            Save sign-in settings
          </button>
          <button onClick={runTest} disabled={testing} className={BTN_SECONDARY}>
            {testing ? <Loader2 size={15} className="animate-spin" /> : <TestTube2 size={15} />}
            Test sign-in
          </button>
          {status?.file_present && status.source !== "file" && (
            <span className="text-xs text-ink3">
              A stored cookies file exists and will be re-used if you select file mode.
            </span>
          )}
        </div>

        {result && (
          <div
            role="status"
            className={`rounded-sm border bg-base px-3 py-2.5 font-mono text-xs ${
              result.ok ? "border-acc/40 text-accText" : "border-bad/40 text-bad"
            }`}
          >
            <span className="text-ink3" aria-hidden>
              {result.ok ? "✓ " : "✗ "}
            </span>
            <span className="whitespace-pre-wrap">
              {result.message}
              {result.elapsed_s != null && <span className="ml-1 opacity-70">({result.elapsed_s}s)</span>}
            </span>
          </div>
        )}
      </div>

      {/* privacy */}
      <div className={`${CARD} border-warn/50 p-4`}>
        <h3 className="flex items-center gap-2 text-sm font-semibold text-warn">
          <ShieldAlert size={15} /> Keep your cookies private
        </h3>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-xs leading-relaxed text-ink2">
          <li>
            Cookies are your login session - anyone holding them can use your accounts. Treat the cookies file like a
            password.
          </li>
          <li>
            Storage is local only: <code>data/cookies.txt</code> inside the app folder. Values are never displayed,
            logged, or sent anywhere except to the video site itself.
          </li>
          <li>
            Use your own account only, and only download content you have the right to save. Private, members-only and
            DRM-protected content stays inaccessible.
          </li>
          <li>
            Clear the cookies here before sharing your data folder or screen, and re-export fresh cookies if downloads
            start failing again (they expire).
          </li>
        </ul>
      </div>
    </div>
  );
}
