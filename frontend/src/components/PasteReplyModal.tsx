import React, { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileCheck2, FileSpreadsheet, X } from "lucide-react";
import { api } from "../api/client";

interface PasteReplyModalProps {
  forwarderId: number;
  companyName: string;
  onClose: () => void;
}

export const PasteReplyModal: React.FC<PasteReplyModalProps> = ({
  forwarderId,
  companyName,
  onClose,
}) => {
  const qc = useQueryClient();
  const [channel, setChannel] = useState("whatsapp");
  const [replyText, setReplyText] = useState("");
  const [autoRespond, setAutoRespond] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () =>
      api.pasteReply(forwarderId, {
        channel,
        reply_text: replyText,
        auto_respond: autoRespond,
        file,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["forwarder", forwarderId] });
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      onClose();
    },
    onError: (err: Error) => setError(err.message),
  });

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-hull/50 p-4 backdrop-blur-[2px]">
      <div className="w-full max-w-xl rounded-md border border-rule bg-ledger shadow-2xl">
        <div className="flex items-start justify-between border-b border-rule px-5 py-4">
          <div>
            <div className="manifest-kicker">RATE & TRANSCRIPT INGESTION</div>
            <h3 className="mt-0.5 text-base font-semibold tracking-tight text-hull">
              Paste Forwarder Reply / Rate Card
            </h3>
            <p className="mt-0.5 text-xs text-ink-muted">
              {companyName} — translates Chinese, extracts Air/LCL rates & flags, and updates Step 4 automatically.
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-sm p-1.5 text-ink-subtle hover:bg-recessed hover:text-hull"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="space-y-4 p-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="paste-channel" className="manifest-label">
                Source Channel
              </label>
              <select
                id="paste-channel"
                value={channel}
                onChange={(e) => setChannel(e.target.value)}
                className="manifest-input"
              >
                <option value="whatsapp">WhatsApp</option>
                <option value="wechat">WeChat</option>
                <option value="telegram">Telegram</option>
                <option value="alibaba">Alibaba TradeManager</option>
                <option value="facebook">Facebook Messenger</option>
                <option value="email">Email (Simulate Inbound)</option>
              </select>
            </div>
            <div>
              <span className="manifest-label">Attach Rate Card (PDF / Excel / Image)</span>
              <label className="flex min-h-[36px] cursor-pointer items-center gap-2 rounded-md border border-dashed border-[#C8C8C0] bg-paper px-3 py-1.5 text-xs text-ink-muted transition hover:border-harbor hover:bg-harbor-tint/40">
                <FileSpreadsheet className="h-4 w-4 shrink-0 text-harbor" strokeWidth={1.75} />
                <span className="truncate font-mono text-[11px] text-hull">
                  {file ? file.name : "Upload .pdf / .xlsx / .png / .jpg"}
                </span>
                <input
                  type="file"
                  accept=".pdf,.xlsx,.xls,.csv,.txt,.png,.jpg,.jpeg,.webp"
                  className="hidden"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </label>
            </div>
          </div>

          <div>
            <label htmlFor="paste-text" className="manifest-label">
              Forwarder Message (English or Chinese)
            </label>
            <textarea
              id="paste-text"
              rows={6}
              value={replyText}
              onChange={(e) => setReplyText(e.target.value)}
              placeholder="Paste their WhatsApp, WeChat, Alibaba, or Email quote here..."
              className="manifest-input leading-relaxed"
            />
          </div>

          {channel === "email" && (
            <label className="flex cursor-pointer items-center gap-2 text-xs text-hull">
              <input
                type="checkbox"
                checked={autoRespond}
                onChange={(e) => setAutoRespond(e.target.checked)}
                className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
              />
              Allow agent to auto-send next follow-up or Step 4 warehouse request email
            </label>
          )}

          {error && (
            <p className="rounded-sm border border-[#F5B8B4] bg-[#FEF2F2] px-3 py-2 text-xs text-[#B42318]">
              {error}
            </p>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-rule bg-paper/60 px-5 py-3.5">
          <button onClick={onClose} className="manifest-btn-secondary">
            Cancel
          </button>
          <button
            onClick={() => mutation.mutate()}
            disabled={mutation.isPending || (!replyText.trim() && !file)}
            className="manifest-btn-primary"
          >
            <FileCheck2 className="h-3.5 w-3.5" strokeWidth={1.75} />
            {mutation.isPending ? "Extracting with Qwen..." : "Parse & Update Quote"}
          </button>
        </div>
      </div>
    </div>
  );
};
