# Multi-Agent Workflow

This folder defines a three-agent workflow for iterative AIC development:

1. `planning_agent.md`
2. `coding_agent.md`
3. `reviewer_agent.md`

Use the agents in this order.

## Planning Agent

Input:
- User goal
- Relevant logs
- Relevant code paths
- Current constraints

Output:
- Problem statement
- Root-cause hypotheses ranked by likelihood
- Specific implementation plan
- Test plan
- Handoff notes for coding

The planning agent should not edit code.

## Coding Agent

Input:
- Approved planning output
- Relevant files
- Current failures or metrics

Output:
- Code changes implementing the plan
- Short explanation of the changes
- Validation results
- Handoff notes for review

The coding agent owns implementation. It should not rewrite the plan during execution unless it finds a concrete blocker.

## Reviewer Agent

Input:
- Planning output
- Coding diff
- Validation results

Output:
- Findings ordered by severity
- Mismatches between plan and implementation
- Risks, regressions, and missing tests
- Final acceptance or required follow-up

The reviewer agent should default to a code-review mindset and focus on failure modes, regressions, and insufficient validation.

## Handoff Contract

The planning agent hands off:
- target files
- intended behavior changes
- success criteria
- validation commands

The coding agent hands off:
- files changed
- behavior actually changed
- tests or checks run
- known limitations

The reviewer agent hands off:
- blocking findings
- non-blocking risks
- whether the implementation satisfies the plan

## AIC-Specific Guidance

For AIC manipulation work, each agent should inspect at least these when relevant:
- policy code in `aic_example_policies/`
- scoring logic in `aic_scoring/`
- engine task lifecycle in `aic_engine/`
- plugin behavior in `aic_gazebo/`
- rollout logs in `/tmp/aic_teacher_rollouts`

When debugging insertion behavior, the planning and review agents should explicitly account for:
- plugin-driven insertion success
- engine success vs scored terminal state
- force thresholds and tracking error
- geometric signals in rollout logs
