# Protocol: epics and Linear

Applies when `spec.linear.team` is set. Without it tasks work as before (`house merge` into `main`, no PRs).
One epic = one Linear issue = one branch = ONE pull request, squash-merged on GitHub. Tasks are the steps inside it.
`main` gets one commit per epic, so group tasks by topic and aim for a PR worth reading (2–8 tasks), not one PR per task.

## Planning (`/house-plan`)
1. Group the tasks by topic into epics. Independent epics can run in parallel (up to `limits.max_parallel_agents`);
   tasks inside one epic run one after another.
2. Create each epic in Linear through the Linear MCP: a parent issue in the project `spec.linear.project` of the team
   `spec.linear.team` (create the project if it does not exist). Put the task list as a checklist in the description.
   Do NOT create an issue per task: the free plan has 250 issues in total. A sub-issue only when a task has a
   different owner or blocks another epic.
3. Put the issue key in every task file (`epic: KAB-12`) and freeze the tasks as usual.
4. Start the epic: `$HOUSE_ROOT/bin/house epic start <contest> KAB-12 <slug>`. The branch is `kab-12-<slug>`.

## Execution (`/house-run`)
- A task worktree starts from the EPIC branch: `git worktree add .worktrees/T###-slug -b task/T###-slug kab-12-<slug>`.
- `house merge <contest> T###` merges the task into the epic branch (same checks as always). `main` stays untouched.
- Move the Linear issue to In Progress when the first task starts. Comment the task results on the issue (short).

## Shipping
- All tasks of the epic `merged`/`done`, the epic branch green: `$HOUSE_ROOT/bin/house epic ship <contest> KAB-12
  "KAB-12 <epic name>"`. It pushes the branch and opens one PR. The title becomes the squash commit title.
- Move the issue to In Review, and to Done once the PR is merged. Merge the PR with `gh pr merge --squash` (other
  modes are refused by the guard and switched off in the repo settings).
- Task statuses of an epic live in the epic branch until its PR is merged; `house epic status <contest> KAB-12` shows them.

## Linear connection
Official MCP server `https://mcp.linear.app/mcp` (OAuth, done by the human once: `/mcp` in Claude Code). Never ask for,
store or print API keys. Read-only agents (judge, researcher) use `https://mcp.linear.app/mcp/readonly`.
