import { useCallback, useRef, useState } from "react";
import { useFocusTrap } from "../hooks";
import { X } from "lucide-react";
import { BTN_GHOST, BTN_PRIMARY, CARD } from "../ui";

interface Props {
  open: boolean;
  onClose: () => void;
}

const STEPS: { cmd: string; text: string }[] = [
  {
    cmd: "local",
    text: "Everything runs on this machine. No accounts, no cloud, no telemetry.",
  },
  {
    cmd: "pdf tools",
    text: "Drop files into any tool. Originals are never modified.",
  },
  {
    cmd: "media",
    text: "Paste a link from YouTube, Reddit, X, Instagram or TikTok. Sites that want a login use the cookies / sign-in tab.",
  },
  {
    cmd: "shortcuts",
    text: "Ctrl+K opens the command palette.",
  },
];

/** One-time first-launch intro. Terminal-styled, four short steps, skippable. */
export default function Onboarding({ open, onClose }: Props) {
  const [step, setStep] = useState(0);
  const dialogRef = useRef<HTMLDivElement>(null);
  useFocusTrap(dialogRef, open);
  const close = useCallback(() => {
    setStep(0);
    onClose();
  }, [onClose]);

  if (!open) return null;
  const s = STEPS[step];
  const last = step === STEPS.length - 1;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 px-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Welcome to phosphor"
        className={`w-full max-w-md ${CARD} p-5 shadow-lg`}
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-mono text-sm font-semibold tracking-tight text-ink">$ phosphor --intro</h2>
          <button
            onClick={close}
            aria-label="Skip intro"
            className="rounded-sm p-1 text-ink3 hover:bg-elev hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-acc"
          >
            <X size={15} aria-hidden />
          </button>
        </div>

        <p className="mt-4 font-mono text-xs uppercase tracking-widest text-accText">{s.cmd}</p>
        <p className="mt-2 text-sm leading-relaxed text-ink2">{s.text}</p>

        <div className="mt-5 flex items-center gap-2">
          <div className="flex flex-1 gap-1.5" aria-hidden>
            {STEPS.map((_, i) => (
              <span key={i} className={`h-1 flex-1 rounded-none ${i <= step ? "bg-acc" : "bg-elev"}`} />
            ))}
          </div>
          <div className="flex gap-2">
            <button onClick={close} className={BTN_GHOST}>
              skip
            </button>
            <button onClick={() => (last ? close() : setStep((s) => s + 1))} autoFocus className={BTN_PRIMARY}>
              {last ? "got it" : "next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
