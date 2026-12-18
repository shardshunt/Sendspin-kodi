#!/usr/bin/env python3
"""Write Renovate's local update lookup to a GitHub Actions job summary."""

import json
import sys
from pathlib import Path


def main() -> None:
    log_file, summary_file, report_file = map(Path, sys.argv[1:])
    report = None

    for line in log_file.read_text().splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("msg") == "packageFiles with updates":
            report = event.get("config", {})

    if report is None:
        raise SystemExit("Renovate did not emit its update report; see the job log.")

    updates = []
    for package_files in report.values():
        for package_file in package_files:
            for dependency in package_file.get("deps", []):
                for update in dependency.get("updates", []):
                    updates.append(
                        (
                            dependency.get("depName", dependency.get("packageName", "unknown")),
                            dependency.get("currentValue", dependency.get("currentVersion", "unknown")),
                            update.get("newValue", update.get("newVersion", "unknown")),
                            package_file.get("packageFile", "unknown"),
                            update.get("updateType", "update"),
                        )
                    )

    lines = ["## Renovate recommendations", ""]
    if updates:
        lines.extend(
            [
                f"Found **{len(updates)} available update(s)** (advisory; this check does not block the PR).",
                "",
                "| Dependency | Current | Suggested | Type | File |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        lines.extend(
            "| "
            + " | ".join(
                str(value).replace("|", "\\|").replace("\n", " ")
                for value in (name, current, suggested, kind, package_file)
            )
            + " |"
            for name, current, suggested, package_file, kind in updates
        )
        print(
            f"::warning title=Renovate updates::Found {len(updates)} available dependency update(s); "
            "see the workflow summary."
        )
    else:
        lines.append("No available dependency updates found.")

    report_text = "\n".join(lines) + "\n"
    with summary_file.open("a") as summary:
        summary.write(report_text)
    report_file.write_text(report_text)


if __name__ == "__main__":
    main()
