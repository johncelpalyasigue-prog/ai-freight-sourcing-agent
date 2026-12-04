import React, { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, Sparkles, X } from "lucide-react";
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
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-xl rounded-xl border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div>
            <h3 className="text-base font-bold text-slate-900">Paste Forwarder Reply / Rate Card</h3>
            <p className="text-xs text-slate-500">
              {companyName} — Qwen 3.8 Flash will translate Chinese, extract rates & flags, and trigger Step 4 if ready.
            </p>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="space-y-4 p-5">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Source Channel</label>
              <select
                value={channel}
                onChange={(e) => setChannel(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="whatsapp">WhatsApp</option>
                <option value="wechat">WeChat (微信)</option>
                <option value="telegram">Telegram</option>
                <option value="email">Email (Simulate Inbound)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Attach Rate Card (PDF / Excel)</label>
              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-600 hover:bg-slate-100">
                <FileSpreadsheet className="h-4 w-4 text-indigo-600" />
                <span className="truncate">{file ? file.name : "Upload .pdf / .xlsx / .csv"}</span>
                <input
                  type="file"
                  accept=".pdf,.xlsx,.xls,.csv,.txt"
                  className="hidden"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </label>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Forwarder's Message (Chinese or English)
            </label>
            <textarea
              rows={6}
              value={replyText}
              onChange={(e) => setReplyText(e.target.value)}
              placeholder="Paste their WeChat / WhatsApp / Email reply here (e.g. 海运双清包税 9500 PHP/CBM，按实际比例计费，每周3条柜，15天到马尼拉，免费验货和贴易碎标签，不支持货到付款...)"
              className="w-full rounded-lg border border-slate-300 p-3 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {channel === "email" && (
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={autoRespond}
                onChange={(e) => setAutoRespond(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600"
              />
              Allow agent to auto-send next follow-up / Step 4 warehouse request email
            </label>
          )}

          {error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 px-5 py-3.5">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={() => mutation.mutate()}
            disabled={mutation.isPending || (!replyText.trim() && !file)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {mutation.isPending ? "Extracting with Qwen..." : "Parse & Update Quote"}
          </button>
        </div>
      </div>
    </div>
  );
};
