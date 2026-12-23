# One-workflow pilot

**Status** · No organization has tested or endorsed this project. The following invitation is a draft.

> Hi, I’m Mouli Sagi, a Texas A&M computer science student. I’m testing a tool that catches duplicate rows and missing fields in recurring spreadsheets. Would you be open to a 20-minute walkthrough of one export your group checks regularly? I can work from made-up rows with the same column names. You can keep using your current process, and I’ll share a short reconciliation report. I’ll ask separately before using your group’s name or sharing any results.

## What to measure

1. Ask the operator to describe one recurring handoff, its owner, frequency, and the decision that depends on it. Agree on the unit of work and a stable ID.
2. Use invented or approved, de-identified rows in an isolated environment. Agree on retention and deletion. Exclude names, student IDs, credentials, confidential research, and production access.
3. Have the operator verify the baseline count, identify known exceptions, and time their current process. Include one duplicate and one missing value. Log the onboarding start before discovery begins.
4. Import the file, reconcile every outcome, repair the exception, and replay the same file. Compare canonical counts and operator time with the baseline. Document failures and operator assistance.
5. Ask the operator to repeat the workflow on another export and confirm that the output supports their decision. Hand over the mapping, recovery procedure, open issues, and agreed deletion date.

Record the operator's exact approval separately for the organization name, each metric, any quote, and any screenshot. Keep private approvals outside the repository. A walkthrough alone does not establish adoption.
