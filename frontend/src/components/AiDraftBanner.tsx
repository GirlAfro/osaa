export function AiDraftBanner({ gaps, onDiscard }: { gaps: string[]; onDiscard: () => void }) {
  return (
    <div className="ai-draft-banner">
      <strong>AI draft — review and edit before saving. Nothing has been saved.</strong>
      {gaps.length > 0 && (
        <>
          <p>Gaps:</p>
          <ul>
            {gaps.map((gap, index) => (
              <li key={index}>{gap}</li>
            ))}
          </ul>
        </>
      )}
      <button className="btn btn-small" type="button" onClick={onDiscard}>
        Discard AI draft
      </button>
    </div>
  );
}
