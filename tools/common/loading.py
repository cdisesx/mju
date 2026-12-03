"""Minimal runtime read planner. Only the active skill card and selected config sections are returned."""
from pathlib import Path


def plan_reads(*, skill_id, skill_version, config_sections=(), active_loads=(), context_changed=False,
               focus_tool=False, style_profile_ref=None, style_change=False):
    reads = []
    key = f"{skill_id}@{skill_version}"
    if context_changed or key not in active_loads:
        reads.append(f"skills/{skill_id}/SKILL.md")
    reads.extend(f"project-config#{section}" for section in dict.fromkeys(config_sections))
    if style_profile_ref and not style_change:
        reads.append(str(style_profile_ref))
    # Calling a shared tool never adds its owner SKILL.md.
    return list(dict.fromkeys(reads))
