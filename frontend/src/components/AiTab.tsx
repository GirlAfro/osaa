import { useEffect, useState, type KeyboardEvent } from "react";
import { type ApiError } from "../api/client";
import { getEvidence, type Evidence } from "../api/evidence";
import {
  deleteConversation,
  getConversationMessages,
  getConversations,
  sendChat,
  type ChatMessage,
  type Conversation,
  type DraftWorkpaper,
} from "../api/chat";
import type { Criterion } from "../api/engagements";

type Prefill = {
  criterionId: number;
  narrative?: string;
  result?: string;
  procedures?: DraftWorkpaper["procedures"];
  justification?: string;
  sourceChatMessageId?: number;
};
type Props = {
  engagementId: number;
  criteria: Criterion[];
  consentActive: boolean;
  onEvidence: (id: number) => void;
  onWorkpaper: (prefill: Prefill) => void;
};

export function AiTab({ engagementId, criteria, consentActive, onEvidence, onWorkpaper }: Props) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [message, setMessage] = useState("");
  const [draftCriterion, setDraftCriterion] = useState("");
  const [draft, setDraft] = useState<{
    value: DraftWorkpaper;
    messageId: number;
    invalid: number[];
    criterionId: number;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null);
  async function loadConversations() {
    setConversations(await getConversations(engagementId));
  }
  async function selectConversation(id: number) {
    setError("");
    setConversationId(id);
    setMessages(await getConversationMessages(engagementId, id));
    setDraft(null);
  }
  useEffect(() => {
    void Promise.all([loadConversations(), getEvidence(engagementId).then(setEvidence)]).catch(
      (e) => setError(chatError(e)),
    );
  }, [engagementId]);
  async function submit(mode: "chat" | "draft_workpaper" = "chat") {
    const text =
      mode === "chat" ? message.trim() : `Draft a workpaper for requirement ${draftCriterion}.`;
    if (!text || (mode === "draft_workpaper" && !draftCriterion)) return;
    setBusy(true);
    setError("");
    try {
      const response = await sendChat(engagementId, {
        message: text,
        mode,
        criterion_id: draftCriterion ? Number(draftCriterion) : undefined,
        conversation_id: conversationId ?? undefined,
      });
      setConversationId(response.conversation_id);
      if (response.draft)
        setDraft({
          value: response.draft,
          messageId: response.message_id,
          invalid: response.invalid_citations,
          criterionId: Number(draftCriterion),
        });
      setMessage("");
      await loadConversations();
      setMessages(await getConversationMessages(engagementId, response.conversation_id));
    } catch (e) {
      setError(chatError(e));
    } finally {
      setBusy(false);
    }
  }
  async function removeConversation(id: number) {
    setBusy(true);
    try {
      await deleteConversation(engagementId, id);
      if (conversationId === id) {
        setConversationId(null);
        setMessages([]);
      }
      await loadConversations();
    } catch (e) {
      setError(chatError(e));
    } finally {
      setConfirmDelete(null);
      setBusy(false);
    }
  }
  const names = new Map(evidence.map((item) => [item.id, item.title]));
  const newChat = () => {
    setConversationId(null);
    setMessages([]);
    setDraft(null);
    setError("");
  };
  return (
    <section className="ai-tab">
      <div className="ai-shell">
        <aside className="ai-sidebar">
          <button className="btn btn-primary" type="button" onClick={newChat}>
            New chat
          </button>
          <h3>My conversations</h3>
          {conversations.length === 0 ? (
            <p>No conversations yet.</p>
          ) : (
            conversations.map((item) => (
              <div
                className={`conversation-item ${item.id === conversationId ? "selected" : ""}`}
                key={item.id}
              >
                <button type="button" onClick={() => void selectConversation(item.id)}>
                  <strong>{item.title || "Untitled chat"}</strong>
                  <small>{new Date(item.updated_at).toLocaleString()}</small>
                </button>
                {confirmDelete === item.id ? (
                  <span>
                    <button type="button" onClick={() => void removeConversation(item.id)}>
                      Yes
                    </button>
                    <button type="button" onClick={() => setConfirmDelete(null)}>
                      No
                    </button>
                  </span>
                ) : (
                  <button
                    className="conversation-delete"
                    type="button"
                    onClick={() => setConfirmDelete(item.id)}
                    aria-label="Delete conversation"
                  >
                    ×
                  </button>
                )}
              </div>
            ))
          )}
        </aside>
        <main className="ai-thread">
          <div className="chat-history">
            {messages.length === 0 ? (
              <p className="ai-thread-empty">
                Ask me anything about this engagement or PCI DSS. I only use evidence that has been
                approved.
              </p>
            ) : (
              messages.map((item) => (
                <ChatBubble
                  key={item.id}
                  item={item}
                  names={names}
                  criteria={criteria}
                  onEvidence={onEvidence}
                  onWorkpaper={onWorkpaper}
                />
              ))
            )}
            {draft && <DraftCard draft={draft} criteria={criteria} onApply={onWorkpaper} />}
          </div>
          {!consentActive && (
            <div className="alert alert-warning">
              AI consent has not been given for this engagement. The lead can grant it on the
              Consent tab.
            </div>
          )}
          {error && <div className="alert alert-danger">{error}</div>}
          <div className="draft-request">
            <label>
              Draft a workpaper for this requirement
              <select value={draftCriterion} onChange={(e) => setDraftCriterion(e.target.value)}>
                <option value="">Select criterion</option>
                {criteria.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.requirement_id} — {c.title}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="btn btn-small"
              type="button"
              disabled={busy || !consentActive || !draftCriterion}
              onClick={() => void submit("draft_workpaper")}
            >
              Draft workpaper
            </button>
          </div>
          <Composer
            value={message}
            setValue={setMessage}
            busy={busy}
            disabled={!consentActive}
            onSubmit={() => void submit()}
          />
        </main>
      </div>
    </section>
  );
}
function ChatBubble({
  item,
  names,
  criteria,
  onEvidence,
  onWorkpaper,
}: {
  item: ChatMessage;
  names: Map<number, string>;
  criteria: Criterion[];
  onEvidence: (id: number) => void;
  onWorkpaper: (prefill: Prefill) => void;
}) {
  const [useCriterion, setUseCriterion] = useState("");
  const cited = [...item.content.matchAll(/\[E(\d+)\]/g)].map((match) => Number(match[1]));
  return (
    <article className={`chat-message ${item.role === "user" ? "chat-user" : "chat-assistant"}`}>
      <strong>{item.role === "user" ? "You" : "AI assistant"}</strong>
      {item.status !== "OK" && <span className="status"> {item.status}</span>}
      <p>{item.content}</p>
      {item.role === "assistant" && (
        <>
          <div className="ai-label">AI-generated suggestion — requires assessor review.</div>
          <CitationChips ids={cited} names={names} onEvidence={onEvidence} />
          <label className="use-workpaper">
            Use in workpaper
            <select value={useCriterion} onChange={(e) => setUseCriterion(e.target.value)}>
              <option value="">Select criterion</option>
              {criteria.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.requirement_id}
                </option>
              ))}
            </select>
            <button
              className="btn btn-small"
              type="button"
              disabled={!useCriterion}
              onClick={() =>
                onWorkpaper({
                  criterionId: Number(useCriterion),
                  narrative: item.content,
                  sourceChatMessageId: item.id,
                })
              }
            >
              Use in workpaper
            </button>
          </label>
        </>
      )}
    </article>
  );
}
function CitationChips({
  ids,
  names,
  onEvidence,
}: {
  ids: number[];
  names: Map<number, string>;
  onEvidence: (id: number) => void;
}) {
  return (
    <div className="citation-chips">
      {ids.map((id) =>
        names.has(id) ? (
          <button className="citation-chip" type="button" key={id} onClick={() => onEvidence(id)}>
            [E{id}] {names.get(id)}
          </button>
        ) : (
          <span key={id}>[E{id}]</span>
        ),
      )}
    </div>
  );
}
function DraftCard({
  draft,
  criteria,
  onApply,
}: {
  draft: { value: DraftWorkpaper; messageId: number; invalid: number[]; criterionId: number };
  criteria: Criterion[];
  onApply: (prefill: Prefill) => void;
}) {
  const selected = criteria.find((c) => c.id === draft.criterionId);
  if (!selected) return null;
  return (
    <section className="draft-card">
      <strong>AI suggestion, not saved</strong>
      <p>Result: {draft.value.suggested_result}</p>
      <p>Justification: {draft.value.justification || "None"}</p>
      <p>Procedures: {draft.value.procedures.length}</p>
      {draft.value.gaps.length > 0 && (
        <ul>
          {draft.value.gaps.map((gap) => (
            <li key={gap}>{gap}</li>
          ))}
        </ul>
      )}
      <button
        className="btn btn-primary"
        type="button"
        onClick={() =>
          onApply({
            criterionId: selected.id,
            result: draft.value.suggested_result,
            procedures: draft.value.procedures.filter(
              (p) => !p.evidence_ids.some((id) => draft.invalid.includes(id)),
            ),
            justification: draft.value.justification,
            sourceChatMessageId: draft.messageId,
          })
        }
      >
        Apply to workpaper
      </button>
    </section>
  );
}
function Composer({
  value,
  setValue,
  busy,
  disabled,
  onSubmit,
}: {
  value: string;
  setValue: (value: string) => void;
  busy: boolean;
  disabled: boolean;
  onSubmit: () => void;
}) {
  function key(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      onSubmit();
    }
  }
  return (
    <div className="chat-composer">
      <textarea
        maxLength={4000}
        value={value}
        disabled={disabled || busy}
        placeholder="Ask a question..."
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={key}
      />
      <button
        className="btn btn-primary"
        type="button"
        disabled={disabled || busy || !value.trim()}
        onClick={onSubmit}
      >
        {busy ? "Thinking..." : "Send"}
      </button>
    </div>
  );
}
function chatError(error: unknown) {
  const typed = error as ApiError;
  if (typed.status === 422)
    return "Your message looks like it contains a card number. Remove it and try again.";
  if (typed.status === 409) return "Record AI consent for this engagement first.";
  if (typed.status === 502) return "The assistant could not answer. Try again.";
  return "The assistant is unavailable. Try again.";
}
