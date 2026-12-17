# Smart Home IoT Platform

When the user requests a pull request or invokes `/create-pr`, follow
[the pull request workflow](.agents/workflows/create-pr.md).
Record dated changes and applicable Learning and Error IDs only in
`CHANGELOGS.MD` at the repository root. Keep the changelog out of `README.md`.

Use English for all repository content. Track README.md, CHANGELOGS.MD, AGENTS.md, .agents and .learnings. Exclude only docs/, PDF, Word, PowerPoint and implementation plans from project documentation. Store plans in .agents/plans/. Never commit or push without an explicit request. Work on a feature branch and limit changes to the agreed scope. Read .learnings before implementation. Validate YAML, run pytest and check HA in isolation. Keep device tests separate from simulation. Never log secrets or household identifiers.
