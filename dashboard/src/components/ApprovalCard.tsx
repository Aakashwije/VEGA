import { useEffect, useState } from "react";
import { Check, Copy, ShieldAlert, Terminal, X } from "lucide-react";
import { parseApprovalDetail, type Approval } from "../vega";
import { useToast } from "./Overlays";

export function ApprovalCard({
  approval,
  onAnswer,
  compact = false,
}: {
  approval: Approval;
  onAnswer: (id: string, approved: boolean) => void;
  compact?: boolean;
}) {
  const { toast } = useToast();
  const [now, setNow] = useState(() => Date.now());
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(t);
  }, []);

  const elapsedSec = (now - approval.receivedAt) / 1000;
  const remaining = Math.max(0, Math.ceil(approval.timeout - elapsedSec));
  const pct = Math.max(0, Math.min(100, ((approval.timeout - elapsedSec) / approval.timeout) * 100));
  const { label, command } = parseApprovalDetail(approval.tool, approval.detail);

  const copyCmd = () => {
    navigator.clipboard.writeText(command).then(() => {
      setCopied(true);
      toast("Command copied", "success");
      window.setTimeout(() => setCopied(false), 1500);
    });
  };

  return (
    <div className={`approval-card ${compact ? "compact" : ""}`} role="alert">
      <div className="approval-head">
        <div className="approval-title">
          <ShieldAlert size={16} className="ember-text" />
          <strong>Approval required · {label}</strong>
        </div>
        <span className="mono approval-timer">{remaining}s</span>
      </div>

      <div className="approval-cmd">
        <Terminal size={13} className="approval-cmd-ico" />
        <pre>
          <code>{command}</code>
        </pre>
        <button type="button" className="approval-copy" onClick={copyCmd} aria-label="Copy command">
          {copied ? <Check size={13} /> : <Copy size={13} />}
        </button>
      </div>

      <div className="approval-foot">
        <div className="approval-bar" aria-hidden="true">
          <div style={{ width: `${pct}%` }} />
        </div>
        <div className="approval-btns">
          <button type="button" className="btn ghost-outline" onClick={() => onAnswer(approval.id, false)}>
            <X size={14} /> Deny
          </button>
          <button type="button" className="btn ember-btn" onClick={() => onAnswer(approval.id, true)}>
            <Check size={14} /> Allow
          </button>
        </div>
      </div>
    </div>
  );
}
