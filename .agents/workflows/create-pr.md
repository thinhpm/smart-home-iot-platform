# Create a pull request

Run only on explicit request. Check the current branch, working tree and target repository first.

1. Record relevant discoveries in `.learnings/LEARNINGS.md` with unique `LRN-YYYYMMDD-XXX` IDs, context and recommended actions.
2. For resolved errors, record the symptom, cause and fix in `.learnings/ERRORS.md` with unique `ERR-YYYYMMDD-XXX` IDs. Redact secrets and household data.
3. Update [CHANGELOGS.MD](../../CHANGELOGS.MD). Append bullets under today's `## YYYY-MM-DD` heading or insert it above older dates. Start each bullet with a bold title, explain the change, include relevant paths and end with applicable Learning and Error IDs. Only reference existing entries.
4. Reuse the current feature branch or create `feat/<descriptive-name>` from the base branch.
5. Verify the changes and stage relevant changes including the README, changelog, agent rules, workflows and sanitized learning logs. Follow AGENTS.md for documentation exclusions. Commit using `<type>(<scope>): <summary>`. Describe changed files and reference applicable IDs in the body.
6. Push the branch to the verified project remote. Create the requested PR and share its URL. If creation is unavailable, provide the comparison link and state that the PR is pending.
