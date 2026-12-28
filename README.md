# AI-based PCI DSS Audit Process Management Information System

This bachelor's thesis project lets assessors collect evidence, prepare workpapers
with optional AI assistance, and submit findings for independent review. A lead
assessor reviews the work and generates a report. An administrator can inspect
the audit trail.

##  Quick start

Use an isolated local instance with synthetic evidence. Start with Lead assessor to explore
an engagement. The administrator manages users and cannot create engagements.

### 1. Prepare a local installation

Install Git and Docker Desktop with Docker Compose. Start Docker Desktop.
On the repository page, copy the HTTPS clone URL from **Code**. Clone the
repository and open PowerShell in the cloned folder.

For a fresh clone, copy the configuration template once. Keep any existing
local configuration.

```powershell
Copy-Item -LiteralPath .env.example -Destination .env -NoClobber
```

Edit the local file privately. Keep it out of Git, screenshots and review notes.

| Setting | Local demo value |
| --- | --- |
| `POSTGRES_PASSWORD` | Choose a new password for the local database. |
| `JWT_SECRET` | Generate a separate long random secret using a password manager. |
| `OSAA_DEMO_PASSWORD` | Choose a separate password for the initial demo accounts. |
| `APP_ENV` | Use `development` for local demo seeding. |
| `CORS_ORIGINS` | Match the frontend origin, including its scheme and port. |

Use the mock AI provider for the walkthrough. Mock responses demonstrate the
workflow and cannot establish the quality of a live model's assessment.

### 2. Start the local application

From the repository root, use the local Compose configuration on a fresh,
isolated development database. The documented startup process runs database
migrations and creates demo data. Never point it at an existing live database.

```powershell
docker compose up --build
```

Keep the terminal open. Once startup finishes, try the [frontend](http://localhost:5173)
and [backend health check](http://localhost:8001/api/health). These are the
documented development ports. If they differ, use the host ports shown by
your local Compose configuration. The health endpoint confirms that the API
responds. A successful sign-in also checks access to the user database.

### 3. Sign in

After demo seeding succeeds, use the password you chose for
`OSAA_DEMO_PASSWORD`. No registration is needed.

| Email | Role | What to try |
| --- | --- | --- |
| `lead@osaa.local` | Lead assessor | Create an engagement, assign work, review findings and generate a report. |
| `assessor@osaa.local` | Assessor | Upload evidence and submit assigned workpapers. |
| `admin@osaa.local` | Administrator | Manage accounts and inspect the system audit log. |
| `outsider@osaa.local` | Assessor outside the seeded engagement | Verify that the seeded engagement is inaccessible. |

The seeder creates missing accounts. Changing the demo password setting later
does not reset existing passwords. Keep these shared demo accounts local.

## Walk through an assessment

1. **Lead assessor** — Create a demonstration engagement, add the assessor,
   select a requirement in scope and assign it to that assessor. Record AI
   consent for the demonstration if you want to test AI assistance.
2. **Assessor** — Open the assigned workpaper. Upload a synthetic document,
   inspect the sanitised version and approve it as the uploader. Use only
   fictional material without payment card details or personal information.
3. **Assessor** — Select the approved evidence explicitly and request an AI
   draft. Review the suggestion, complete the result and narrative, link
   supporting evidence and submit the workpaper.
4. **Lead assessor** — Review the submitted work. Return it with a comment
   for revision or approve it. Use a separate reviewer because authors and
   editors cannot approve their own findings.
5. **Lead assessor** — Generate a report. Check that approved findings appear
   and outstanding work remains visible.
6. **Administrator** — Open **System audit** and inspect the events for the
   engagement. Compare the user identities with the actions you performed.

Sign out between roles or use separate browser profiles.

## Create an additional account

Sign in as administrator. Open **Users → New user**, enter a full name and
email, select the role and choose **Create user**. Copy the one-time password
while it is displayed. Give it to the intended user privately. The user must
change it on first sign-in. A lead assessor must add a new assessor to the
engagement before they can access it.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Demo login fails | Confirm that development seeding completed and use the password from initial account creation. |
| No option to create an engagement | Sign in as the lead assessor. |
| An assessor sees no assigned work | Check membership, scope and assignment in the same engagement. |
| AI drafting is unavailable | Check current consent, scope and explicit selection of approved evidence. |
| You are reviewing an already hosted instance | Ask the operator for an individual account. The separate deployment uses an interactive first administrator setup and skips demo seeding. |
Refresh pages 

Press Ctrl+C in the attached Compose terminal to stop the local session.

  Running the automated suite is optional for the walkthrough.

