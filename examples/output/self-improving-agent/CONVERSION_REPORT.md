# Conversion Report for self-improving-agent

- Enhanced description for skill 'self-improvement' to include 'what it does' and 'when to use it'.
- Replaced OpenClaw workspace path with Manus equivalent.
- Replaced OpenClaw skills path with Manus equivalent.
- Replaced clawhub install command with Manus skill installation instructions.
- Replaced CLAUDE.md with soul.md (1 occurrence).
- Replaced AGENTS.md with subtasks.md (4 occurrences).
- Replaced OpenClaw tool 'sessions_list' with Manus instruction: Manus: Use `shell` tool with `ps aux` or similar to list processes, or `gws` to list Google Workspace sessions.
- Replaced OpenClaw tool 'sessions_history' with Manus instruction: Manus: Session history is managed by the agent. Direct access to other session's history is not supported.
- Replaced OpenClaw tool 'sessions_send' with Manus instruction: Manus: Inter-agent communication is not directly supported via a 'send' tool. Consider using shared files or a message queue.
- Replaced OpenClaw tool 'sessions_spawn' with Manus instruction: Manus: To spawn sub-agents, define a new phase in the plan or use parallel processing for homogeneous tasks.
- Noted 'OpenClaw workspace' concepts may not have direct 1:1 mapping in Manus; review for manual adaptation.
- --- Manus Validation Errors ---
- Body missing a usage-related section (e.g., '## How To Use' or '## Prerequisites').
- -------------------------------
