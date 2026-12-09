import type { EngagementProgress, ProgressStep } from "../api/engagements";

const labels: Record<string, string> = {
  created: "Created",
  consent: "AI consent",
  scope: "Scope",
  team: "Team and assignments",
  evidence: "Evidence",
  workpapers: "Workpapers",
  review: "Review",
  report: "Report",
};

export function EngagementProgress({
  progress,
  onStep,
}: {
  progress: EngagementProgress;
  onStep: (key: string) => void;
}) {
  const current = progress.steps.find((step) => step.state === "current");
  return (
    <section className="progress-panel">
      <ol className="engagement-stepper">
        {progress.steps.map((step) => (
          <li key={step.key} className={`step-${step.state}`}>
            <button type="button" onClick={() => onStep(step.key)}>
              <span>{labels[step.key] ?? step.key}</span>
              <small>
                {step.detail}
                {reason(step, progress) && <> · {reason(step, progress)}</>}
              </small>
            </button>
          </li>
        ))}
      </ol>
      {current && (
        <p className="form-hint">
          <strong>What's next:</strong> {hint(current, progress)}
        </p>
      )}
    </section>
  );
}

function reason(step: ProgressStep, progress: EngagementProgress) {
  if (step.state !== "upcoming") return "";
  const done = (key: string) => progress.steps.find((item) => item.key === key)?.state === "done";
  if (["team", "evidence"].includes(step.key) && !done("scope")) return "Define scope first";
  if (step.key === "workpapers" && !done("team")) return "Complete assignments first";
  if (step.key === "review" && !done("workpapers")) return "Submit workpapers first";
  if (step.key === "report" && !done("review")) return "Complete review first";
  return "";
}

function hint(step: ProgressStep, progress: EngagementProgress) {
  if (step.key === "consent") return "Record AI consent to continue guided setup.";
  if (step.key === "scope") return "Define the criteria included in this assessment.";
  if (step.key === "team") return "Add assessors and assign every scoped criterion.";
  if (step.key === "evidence") return "Upload evidence and complete sanitisation review.";
  if (step.key === "workpapers") return "Complete and submit each scoped workpaper.";
  if (step.key === "review") return "Review submitted workpapers and resolve pending reviews.";
  if (step.key === "report") return "Finish open requirements before generating the report.";
  return progress.current_step === "created"
    ? "Open the engagement to begin setup."
    : "Continue with the engagement workflow.";
}
