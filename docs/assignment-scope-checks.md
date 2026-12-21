# TASK 10F-5 — saved scope regression checks

Use an isolated build with synthetic engagements A and B, a lead and an active
assessor. Record build, case ID, observed IDs and outcome. Leave AI calls off.
Use a test catalogue containing the ordering examples for S2.

| Case | Action | Expected result |
| --- | --- | --- |
| S1 · FR-07 | In A save only 1.2.1, 1.1.2 and 1.1.1. Open Assignments before assigning anyone. Reload and reopen. | Exactly three rows in order 1.1.1, 1.1.2, 1.2.1 both times. Scope still offers the full catalogue. |
| S2 · FR-07 | Select 10.1.1, 2.1.1, 1.2.10, 1.2.9 and 1.2.2. Save. Inspect both tabs. | Principal groups 1, 2, 10 appear in that relative order. In both tabs 1.2.2 precedes 1.2.9, then 1.2.10. |
| S3 · FR-26 | Restore S1. Select one more criterion without saving. Visit Assignments, Workpapers and the AI draft selector. Then save the addition. | All three use the original scope until save. The new row appears immediately afterwards without refreshing. Use the all-workpapers view. |
| S4 · FR-26 | Assign two items and save a workpaper on one. Remove that criterion from scope and save. Save the remaining assignment. Restore scope. | Removed row disappears from active lists. Remaining assignment saves without a scope error. Original workpaper and prior versions still exist after restoration. |
| S5 · FR-07 | Clear all selections, save and reopen Assignments. | Explicit empty message, no assignment rows or save button. Scope still lists the catalogue. |
| S6 · FR-03 | Save disjoint selections in A and B. Switch between them and return to A. | Each view shows only that engagement's saved selection and assignments. |
| S7 · FR-07 | With a test browser delay the scope read, then simulate a failed read. Restore connectivity and retry. | Loading, error with retry, then saved rows. Neither delay nor failure displays the catalogue or a false empty state. |
| S8 · FR-05, FR-23 | Remove an approved criterion while keeping another unfinished one. Check progress and both report formats. Restore the criterion. | Active counts and reports exclude the removed item, retain outstanding work and show the original approval after restoration. |
| S9 · FR-28 | Link approved evidence for another in-scope requirement in A to a workpaper in A. Save and reopen. | The reference persists. Evidence from B is unavailable. |
