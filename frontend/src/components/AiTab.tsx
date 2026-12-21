import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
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
  evidenceIds?: number[];
  sourceChatMessageId?: number;
};
type Props = {
  engagementId: number;
  criteria: Criterion[];
  currentUserId: number;
  consentActive: boolean;
  onEvidence: (id: number) => void;
  onWorkpaper: (prefill: Prefill) => void;
};

export function AiTab({
  engagementId,
  criteria,
  currentUserId,
  consentActive,
  onEvidence,
  onWorkpaper,
}: Props) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [message, setMessage] = useState("");
  const [draftCriterion, setDraftCriterion] = useState("");
  const [selectedEvidenceIds, setSelectedEvidenceIds] = useState<number[]>([]);
  const [showEvidencePicker, setShowEvidencePicker] = useState(false);
  const [draft, setDraft] = useState<{
    value: DraftWorkpaper;
    messageId: number;
    invalid: number[];
    criterionId: number;
    evidenceIds: number[];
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
    setSelectedEvidenceIds([]);
    setShowEvidencePicker(false);
  }
  useEffect(() => {
    setSelectedEvidenceIds([]);
    setShowEvidencePicker(false);
    void Promise.all([loadConversations(), getEvidence(engagementId).then(setEvidence)]).catch(
      (e) => setError(chatError(e)),
    );
  }, [engagementId]);
  async function submit(mode: "chat" | "draft_workpaper" = "chat") {
    const selectedCriterion = criteria.find((item) => String(item.id) === draftCriterion);
    const text =
      mode === "chat"
        ? message.trim()
        : selectedCriterion
          ? `Draft a workpaper for requirement ${selectedCriterion.requirement_id}.`
          : "";
    if (
      !text ||
      (mode === "draft_workpaper" && (!draftCriterion || selectedEvidenceIds.length === 0))
    )
      return;
    const approvedIds = new Set(
      evidence.filter((item) => item.status === "SANITISATION_APPROVED").map((item) => item.id),
    );
    if (selectedEvidenceIds.some((id) => !approvedIds.has(id))) {
      setError("One or more selected evidence items are no longer eligible.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const response = await sendChat(engagementId, {
        message: text,
        mode,
        criterion_id: draftCriterion ? Number(draftCriterion) : undefined,
        evidence_ids: [...selectedEvidenceIds],
        conversation_id: conversationId ?? undefined,
      });
      setConversationId(response.conversation_id);
      if (response.draft) {
        // Structured procedure references may have no matching inline [E...] citation.
        const references = new Set([
          ...response.cited_evidence_ids,
          ...response.draft.procedures.flatMap((procedure) => procedure.evidence_ids),
        ]);
        setDraft({
          value: response.draft,
          messageId: response.message_id,
          invalid: response.invalid_citations,
          criterionId: Number(draftCriterion),
          evidenceIds: [...references].filter(
            (id) => selectedEvidenceIds.includes(id) && approvedIds.has(id) && !response.invalid_citations.includes(id),
          ),
        });
      }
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
    setSelectedEvidenceIds([]);
    setShowEvidencePicker(false);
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
                  engagementId={engagementId}
                  draft={draft}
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
              Select requirement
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
              disabled={busy || !consentActive || !draftCriterion || selectedEvidenceIds.length === 0}
              onClick={() => void submit("draft_workpaper")}
            >
              Draft workpaper
            </button>
          </div>
          {(!draftCriterion || selectedEvidenceIds.length === 0) && (
            <p className="muted">
              Select a requirement and at least one approved evidence item to generate a workpaper
              draft.
            </p>
          )}
          <AiEvidenceSelection
            criteria={criteria}
            evidence={evidence}
            currentUserId={currentUserId}
            criterionId={draftCriterion}
            selectedIds={selectedEvidenceIds}
            open={showEvidencePicker}
            setOpen={setShowEvidencePicker}
            onChange={setSelectedEvidenceIds}
          />
          <p className="muted">
            Previous messages may influence AI responses. Start a new chat to analyze evidence
            independently.
          </p>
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

type AiEvidenceSelectionProps = {
  criteria: Criterion[];
  evidence: Evidence[];
  currentUserId: number;
  criterionId: string;
  selectedIds: number[];
  open: boolean;
  setOpen: (open: boolean) => void;
  onChange: (ids: number[]) => void;
};

function AiEvidenceSelection({
  criteria,
  evidence,
  currentUserId,
  criterionId,
  selectedIds,
  open,
  setOpen,
  onChange,
}: AiEvidenceSelectionProps) {
  const addButtonRef = useRef<HTMLButtonElement>(null);
  const selected = evidence.filter((item) => selectedIds.includes(item.id));
  const eligible = useMemo(
    () => evidence.filter((item) => item.status === "SANITISATION_APPROVED"),
    [evidence],
  );
  function closePicker() {
    setOpen(false);
    window.setTimeout(() => addButtonRef.current?.focus(), 0);
  }
  return (
    <section className="ai-evidence-selection" aria-label="AI evidence selection">
      <div className="ai-evidence-heading">
        <strong>Evidence ({selected.length} selected)</strong>
        <button
          ref={addButtonRef}
          className="btn btn-small"
          type="button"
          onClick={() => setOpen(true)}
        >
          + Add evidence
        </button>
        <button
          className="btn btn-small"
          type="button"
          disabled={selectedIds.length === 0}
          onClick={() => onChange([])}
        >
          Clear selection
        </button>
      </div>
      {open && (
        <AiEvidencePicker
          criteria={criteria}
          evidence={eligible}
          currentUserId={currentUserId}
          initialCriterionId={criterionId}
          selectedIds={new Set(selectedIds)}
          onAdd={(ids) => {
            onChange(Array.from(ids));
            closePicker();
          }}
          onCancel={closePicker}
        />
      )}
      {selected.length === 0 ? (
        <p>No evidence attached.</p>
      ) : (
        <table className="ai-selected-evidence-table">
          <thead>
            <tr>
              <th>Evidence</th>
              <th>Filename</th>
              <th>Requirement</th>
              <th>Uploader</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {selected.map((item) => {
              const criterion = criteria.find((candidate) => candidate.id === item.criterion_id);
              return (
                <tr key={item.id}>
                  <td>E{item.id}</td>
                  <td>{item.title}</td>
                  <td>{criterion?.requirement_id ?? "General"}</td>
                  <td>{item.collected_by_name ?? "Unknown"}</td>
                  <td>
                    <button
                      className="btn btn-small"
                      type="button"
                      onClick={() => onChange(selectedIds.filter((id) => id !== item.id))}
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

function AiEvidencePicker({
  criteria,
  evidence,
  currentUserId,
  initialCriterionId,
  selectedIds,
  onAdd,
  onCancel,
}: {
  criteria: Criterion[];
  evidence: Evidence[];
  currentUserId: number;
  initialCriterionId: string;
  selectedIds: Set<number>;
  onAdd: (ids: Set<number>) => void;
  onCancel: () => void;
}) {
  const searchRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [criterionFilter, setCriterionFilter] = useState(initialCriterionId);
  const [myUploads, setMyUploads] = useState(false);
  const [checked, setChecked] = useState(new Set(selectedIds));
  useEffect(() => searchRef.current?.focus(), []);
  const filtered = evidence.filter((item) => {
    const criterion = criteria.find((candidate) => candidate.id === item.criterion_id);
    const searchable = `${item.title} ${item.id} E${item.id} ${criterion?.requirement_id ?? "General"}`;
    const matchesCriterion =
      !criterionFilter ||
      (criterionFilter === "general"
        ? item.criterion_id === null
        : String(item.criterion_id) === criterionFilter);
    return (
      (!query || searchable.toLowerCase().includes(query.toLowerCase())) &&
      matchesCriterion &&
      (!myUploads || item.collected_by === currentUserId)
    );
  });
  function toggle(id: number) {
    const next = new Set(checked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setChecked(next);
  }
  return (
    <div className="ai-evidence-picker">
      <div className="ai-evidence-filters">
        <label className="ai-evidence-search">
          Search evidence
          <input
            ref={searchRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") event.preventDefault();
            }}
            placeholder="Search by filename, evidence ID or requirement"
          />
        </label>
        <label>
          Requirement
          <select
            value={criterionFilter}
            onChange={(event) => setCriterionFilter(event.target.value)}
          >
            <option value="">All requirements</option>
            {criteria.map((criterion) => (
              <option key={criterion.id} value={criterion.id}>
                {criterion.requirement_id} — {criterion.title}
              </option>
            ))}
            <option value="general">General</option>
          </select>
        </label>
        <label className="ai-evidence-my-uploads">
          <input
            type="checkbox"
            checked={myUploads}
            onChange={(event) => setMyUploads(event.target.checked)}
          />
          <span>My uploads</span>
        </label>
      </div>
      {filtered.length === 0 ? (
        <p>No approved evidence matches the selected filters.</p>
      ) : (
        <div className="ai-evidence-option-list">
          <table className="ai-evidence-option-table">
            <thead>
              <tr>
                <th>Select</th>
                <th>Evidence ID</th>
                <th>Filename</th>
                <th>Requirement</th>
                <th>Uploader</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((item) => {
                const criterion = criteria.find((candidate) => candidate.id === item.criterion_id);
                return (
                  <tr key={item.id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={checked.has(item.id)}
                        onChange={() => toggle(item.id)}
                        aria-label={`Select E${item.id}`}
                      />
                    </td>
                    <td>E{item.id}</td>
                    <td className="ai-evidence-filename">{item.title}</td>
                    <td>{criterion?.requirement_id ?? "General"}</td>
                    <td>{item.collected_by_name ?? "Unknown"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <div className="ai-evidence-actions">
        <button className="btn btn-small" type="button" onClick={() => onAdd(checked)}>
          Add selected
        </button>
        <button className="btn btn-small" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
function ChatBubble({
  item,
  names,
  criteria,
  engagementId,
  draft,
  onEvidence,
  onWorkpaper,
}: {
  item: ChatMessage;
  names: Map<number, string>;
  criteria: Criterion[];
  engagementId: number;
  draft: {
    value: DraftWorkpaper;
    messageId: number;
    invalid: number[];
    criterionId: number;
    evidenceIds: number[];
  } | null;
  onEvidence: (id: number) => void;
  onWorkpaper: (prefill: Prefill) => void;
}) {
  const cited = [...item.content.matchAll(/\[E(\d+)\]/g)].map((match) => Number(match[1]));
  const usableDraft =
    item.engagement_id === engagementId &&
    item.role === "assistant" &&
    item.mode === "draft_workpaper" &&
    item.status === "OK" &&
    draft !== null &&
    draft?.messageId === item.id &&
    draft.criterionId === item.criterion_id &&
    criteria.some((criterion) => criterion.id === draft.criterionId);
  return (
    <article className={`chat-message ${item.role === "user" ? "chat-user" : "chat-assistant"}`}>
      <strong>{item.role === "user" ? "You" : "AI assistant"}</strong>
      {item.status !== "OK" && <span className="status"> {item.status}</span>}
      <p>
        {usableDraft && draft
          ? "Structured workpaper draft available below."
          : item.mode === "draft_workpaper"
            ? "Structured workpaper draft is not available for transfer."
            : item.content}
      </p>
      {item.role === "assistant" && (
        <>
          <div className="ai-label">AI-generated suggestion — requires assessor review.</div>
          <CitationChips ids={cited} names={names} onEvidence={onEvidence} />
          {usableDraft && draft && (
            <button
              className="btn btn-small"
              type="button"
              onClick={() =>
                onWorkpaper({
                  criterionId: draft.criterionId,
                  result: draft.value.suggested_result,
                  procedures: draft.value.procedures.filter(
                    (procedure) =>
                      !draft.invalid.some((id) => procedure.evidence_ids.includes(id)),
                  ),
                  narrative: draft.value.narrative,
                  justification: draft.value.justification,
                  evidenceIds: draft.evidenceIds,
                  sourceChatMessageId: item.id,
                })
              }
            >
              Use in workpaper
            </button>
          )}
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
  draft: {
    value: DraftWorkpaper;
    messageId: number;
    invalid: number[];
    criterionId: number;
    evidenceIds: number[];
  };
  criteria: Criterion[];
  onApply: (prefill: Prefill) => void;
}) {
  const selected = criteria.find((c) => c.id === draft.criterionId);
  if (!selected) return null;
  return (
    <section className="draft-card">
      <strong>AI suggestion, not saved</strong>
      <p>Result: {draft.value.suggested_result}</p>
      <p>Narrative: {draft.value.narrative || "None"}</p>
      <p>Justification: {draft.value.justification || "None"}</p>
      <p>Procedures: {draft.value.procedures.length}</p>
      {draft.value.procedures.map((procedure) => (
        <div key={procedure.procedure_ref}>
          <strong>{procedure.procedure_ref}</strong>
          <p>{procedure.response}</p>
        </div>
      ))}
      {draft.evidenceIds.length > 0 && (
        <p>Evidence references: {draft.evidenceIds.map((id) => `E${id}`).join(", ")}</p>
      )}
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
            narrative: draft.value.narrative,
            justification: draft.value.justification,
            evidenceIds: draft.evidenceIds,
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
