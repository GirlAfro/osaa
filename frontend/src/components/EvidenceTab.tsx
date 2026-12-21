import { useEffect, useState } from "react";

import {
  getEvidence,
  getEvidenceDetail,
  getSanitisation,
  type Evidence,
  type Sanitisation,
} from "../api/evidence";
import type { Criterion, Member } from "../api/engagements";
import { EvidenceDetail } from "./EvidenceDetail";
import { EvidenceList } from "./EvidenceList";
import { EvidenceUpload } from "./EvidenceUpload";

type Props = {
  engagementId: number;
  criteria: Criterion[];
  members: Member[];
  currentUserId: number;
  canDecide: boolean;
  initialEvidenceId?: number | null;
  onProgressRefresh?: () => Promise<void>;
};

export function EvidenceTab({
  engagementId,
  criteria,
  members,
  currentUserId,
  initialEvidenceId,
  onProgressRefresh,
}: Props) {
  const [items, setItems] = useState<Evidence[]>([]);
  const [sanitisation, setSanitisation] = useState<Record<number, Sanitisation>>({});
  const [selected, setSelected] = useState<Evidence | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  async function load() {
    setError("");
    try {
      const rows = await getEvidence(engagementId);
      const results = await Promise.all(
        rows.map(async (item) => [item.id, await getSanitisation(engagementId, item.id)] as const),
      );
      setItems(rows);
      setSanitisation(Object.fromEntries(results));
      if (selected) setSelected(await getEvidenceDetail(engagementId, selected.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to load evidence.");
    } finally {
      setLoading(false);
    }
  }
  async function changed() {
    await load();
    await onProgressRefresh?.();
  }
  useEffect(() => {
    void load();
  }, [engagementId]);
  useEffect(() => {
    if (initialEvidenceId != null) void selectEvidence(initialEvidenceId);
  }, [initialEvidenceId, engagementId]);
  async function selectEvidence(id: number) {
    try {
      setSelected(await getEvidenceDetail(engagementId, id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to load evidence detail.");
    }
  }
  return (
    <>
      <EvidenceUpload engagementId={engagementId} criteria={criteria} onUploaded={changed} />
      {error && <div className="alert alert-danger">{error}</div>}
      {loading ? (
        <p>Loading evidence...</p>
      ) : (
        <EvidenceList
          engagementId={engagementId}
          items={items}
          sanitisation={sanitisation}
          criteria={criteria}
          members={members}
          currentUserId={currentUserId}
          selectedId={selected?.id ?? null}
          onSelect={(id) => void selectEvidence(id)}
        />
      )}
      {selected && (
        <EvidenceDetail
          engagementId={engagementId}
          evidence={selected}
          result={sanitisation[selected.id]}
          rejectedByName={
            sanitisation[selected.id]?.sanitisation_decided_by_name ??
            selected.sanitisation_decided_by_name
          }
          canDecide={selected.collected_by === currentUserId}
          onChanged={changed}
        />
      )}
    </>
  );
}
