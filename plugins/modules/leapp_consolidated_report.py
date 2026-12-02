#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright (c) 2026, Red Hat, Inc.
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
module: leapp_consolidated_report
short_description: Consolidate the leapp reports of several hosts into one JSON and HTML report
version_added: 1.8.0
author:
  - Donat Szabo (@DonatSzabo)
description:
  - "WARNING: Do not use this plugin directly! It is only for role internal use."
  - Reads the per-host C(leapp-report.json) files fetched to the controller and writes one JSON
    and one HTML report listing which hosts are affected by which finding.
  - Findings are grouped by severity and then by report entry. Entries flagged as inhibitors are
    reported with the C(inhibitor) severity.
  - Reports that cannot be parsed are skipped and the result is marked incomplete, in the module
    result and in the generated reports.
  - Hosts listed in I(expected_hosts) that have no report are listed as missing and the result is
    marked incomplete as well.
  - Runs on the controller, normally with C(delegate_to) and C(run_once).
extends_documentation_fragment:
  - infra.leapp.attributes
attributes:
  check_mode:
    support: full
  diff_mode:
    support: none
options:
  src:
    description:
      - Directory holding the fetched reports, as C(<inventory_hostname>/leapp-report.json).
    type: path
    required: true
  dest_json:
    description:
      - Path of the consolidated JSON report.
      - Not written when no report is found under I(src).
    type: path
    required: true
  dest_html:
    description:
      - Path of the consolidated HTML report.
      - Not written when no report is found under I(src).
    type: path
    required: true
  report_filename:
    description:
      - Name of the per-host report file inside each directory under I(src).
    type: str
    default: leapp-report.json
  expected_hosts:
    description:
      - Inventory hostnames that should have a report, for example C(ansible_play_hosts_all).
      - Hosts without a report are listed as missing in the reports.
    type: list
    elements: str
    default: []
"""

EXAMPLES = r"""
- name: Consolidate the fetched leapp reports
  infra.leapp.leapp_consolidated_report:
    src: /home/user/playbooks/ansible_leapp_analysis_logs_2026-11-11_09-00-00
    dest_json: /home/user/playbooks/ansible_leapp_analysis_logs_2026-11-11_09-00-00/consolidated-analysis.json
    dest_html: /home/user/playbooks/ansible_leapp_analysis_logs_2026-11-11_09-00-00/consolidated-analysis.html
  delegate_to: localhost
  become: false
  run_once: true
"""

RETURN = r"""
complete:
  description: Whether every report found under I(src) was parsed and no expected host is missing.
  returned: always
  type: bool
  sample: true
reports_found:
  description: Number of per-host reports found under I(src).
  returned: always
  type: int
  sample: 3
analyzed:
  description: Paths of the reports that were parsed.
  returned: always
  type: list
  elements: str
  sample: ["/tmp/reports/host01/leapp-report.json"]
skipped_reports:
  description:
    - Reports that could not be parsed, with the reason.
    - Not named C(skipped), which Ansible reserves for skipped tasks.
  returned: always
  type: list
  elements: dict
  sample: [{"path": "/tmp/reports/host02/leapp-report.json", "error": "ValueError: Expecting value"}]
hosts:
  description: Sorted inventory hostnames of the parsed reports, including hosts with no findings.
  returned: always
  type: list
  elements: str
  sample: ["host01", "host02"]
missing_hosts:
  description: Sorted hosts from I(expected_hosts) that have no report.
  returned: always
  type: list
  elements: str
  sample: ["host03"]
severity_counts:
  description: Number of distinct findings per severity.
  returned: always
  type: dict
  sample: {"inhibitor": 2, "info": 5}
dest_json:
  description: Path of the JSON report, or null when nothing was written.
  returned: always
  type: str
  sample: /tmp/reports/consolidated-analysis.json
dest_html:
  description: Path of the HTML report, or null when nothing was written.
  returned: always
  type: str
  sample: /tmp/reports/consolidated-analysis.html
"""

import json
import os
import tempfile
from html import escape

from ansible.module_utils.basic import AnsibleModule

# "inhibitor" is not a leapp severity, it is taken from the inhibitor flag.
SEVERITY_ORDER = ("inhibitor", "high", "medium", "low", "info")

SEVERITY_LEGEND = (
    ("inhibitor", "#ff6666", "Blocks the upgrade. Leapp refuses to proceed until it is resolved."),
    ("high", "#ffcc66", "Very likely to leave the system in a deteriorated state after the upgrade."),
    ("medium", "#ffff66", "May affect both the system and the applications running on it."),
    ("low", "#ccff66", "Unlikely to affect the system, may affect applications running on it."),
    ("info", "#66ff66", "Informational, no expected impact on the system or its applications."),
)


def escape_html(value):
    return escape(str(value))


def find_reports(src, report_filename):
    """Return the sorted <src>/<host>/<report_filename> paths."""
    reports = []
    for entry in sorted(os.listdir(src)):
        candidate = os.path.join(src, entry, report_filename)
        if os.path.isfile(candidate):
            reports.append(candidate)
    return reports


def combine_hostname(inventory_hostname, report_hostname):
    """Return the inventory hostname, plus the report's own hostname when it differs."""
    if not report_hostname or report_hostname == inventory_hostname:
        return inventory_hostname
    return "{0} ({1})".format(inventory_hostname, report_hostname)


def parse_report(report_data, inventory_hostname):
    """Turn one leapp report into {severity: {key: finding}}."""
    findings = {}

    for entry in report_data["entries"]:
        title = entry["title"]
        severity = entry.get("severity", "info")
        hostname = combine_hostname(inventory_hostname, entry.get("hostname"))
        flags = (entry.get("flags") or []) + (entry.get("groups") or [])
        remediations = entry.get("detail", {}).get("remediations", [])
        key = entry.get("key", title)

        if "inhibitor" in flags:
            severity = "inhibitor"

        finding = findings.setdefault(severity, {}).setdefault(
            key, {"title": title, "hostnames": [], "remediations": []}
        )
        finding["title"] = title
        _add_unique(finding["hostnames"], [hostname])
        _add_unique(finding["remediations"], remediations)

    return findings


def _add_unique(target, items):
    """Append the items not yet present, keeping order (remediations are unhashable dicts)."""
    for item in items:
        if item not in target:
            target.append(item)


def merge_findings(findings_list):
    """Merge the findings of several reports."""
    merged = {}
    for findings in findings_list:
        for severity, entries in findings.items():
            for key, entry in entries.items():
                target = merged.setdefault(severity, {}).setdefault(
                    key, {"title": entry["title"], "hostnames": [], "remediations": []}
                )
                target["title"] = entry["title"]
                _add_unique(target["hostnames"], entry["hostnames"])
                _add_unique(target["remediations"], entry["remediations"])
    return merged


def order_findings(merged):
    """Order severities by urgency, entries by title, hostnames alphabetically."""
    ordered = {}
    for severity in SEVERITY_ORDER:
        if severity not in merged:
            continue
        entries = merged[severity]
        ordered[severity] = dict(
            sorted(
                (
                    (
                        key,
                        {
                            "title": entry["title"],
                            "hostnames": sorted(entry["hostnames"]),
                            "remediations": entry["remediations"],
                        },
                    )
                    for key, entry in entries.items()
                ),
                key=lambda item: (item[1]["title"], item[0]),
            )
        )
    return ordered


def build_payload(ordered, analyzed, skipped, hosts, missing=()):
    return {
        "metadata": {
            "complete": not skipped and not missing,
            "reports_analyzed": len(analyzed),
            "reports_skipped": len(skipped),
            "skipped_reports": skipped,
            "hosts": hosts,
            "missing_hosts": list(missing),
        },
        "findings": ordered,
    }


def render_remediation(remediation):
    """Render one remediation as HTML, or None for an unknown type."""
    remediation_type = remediation.get("type")
    context = remediation.get("context", "")

    if remediation_type == "hint":
        return escape_html(context)
    if remediation_type == "playbook":
        return "Ansible playbook: <code>{0}</code>".format(escape_html(context))
    if remediation_type == "command":
        if isinstance(context, (list, tuple)):
            context = " ".join(str(part) for part in context)
        return "Command: <code>{0}</code>".format(escape_html(context))
    return None


def render_html(payload):
    """Render the payload as a standalone HTML document. Report values are escaped."""
    metadata = payload["metadata"]
    parts = [
        "<!DOCTYPE html>",
        "<html lang='en'>",
        "<head>",
        "<meta charset='UTF-8'>",
        "<title>Leapp consolidated analysis report</title>",
        "<style>",
        "body {font-family: sans-serif;}",
        "table {border-collapse: collapse; margin-bottom: 1.5em;}",
        "th, td {border: 1px solid black; padding: 5px; text-align: left; vertical-align: top;}",
        ".incomplete {border: 2px solid #cc0000; background-color: #ffe6e6; padding: 1em; margin-bottom: 1.5em;}",
        "</style>",
        "</head>",
        "<body>",
        "<h1>Leapp consolidated analysis report</h1>",
    ]

    if metadata["complete"]:
        parts.append(
            "<p>Covering {0} host(s) from {1} leapp report(s).</p>".format(
                len(metadata["hosts"]), metadata["reports_analyzed"]
            )
        )
    else:
        parts.append("<div class='incomplete'>")
        parts.append(
            "<strong>This report is incomplete.</strong> The hosts below are not the full estate."
            " Do not read this report as &quot;no findings&quot;."
        )
        if metadata["skipped_reports"]:
            parts.append(
                "<p>{0} of {1} leapp report(s) could not be parsed:</p>".format(
                    metadata["reports_skipped"],
                    metadata["reports_skipped"] + metadata["reports_analyzed"],
                )
            )
            parts.append("<ul>")
            for skipped in metadata["skipped_reports"]:
                parts.append(
                    "<li><code>{0}</code>: {1}</li>".format(
                        escape_html(skipped["path"]), escape_html(skipped["error"])
                    )
                )
            parts.append("</ul>")
        if metadata["missing_hosts"]:
            parts.append(
                "<p>{0} host(s) have no leapp report, see the table below.</p>".format(
                    len(metadata["missing_hosts"])
                )
            )
        parts.append("</div>")

    if metadata["missing_hosts"]:
        parts.append("<h2>Hosts without a report</h2>")
        parts.append("<table>")
        parts.append("<tr><th>Host</th><th>Status</th></tr>")
        for hostname in metadata["missing_hosts"]:
            parts.append(
                "<tr style='background-color: #ffe6e6'><td>{0}</td>"
                "<td>Missing: the analysis failed, the host was unreachable or the run did not"
                " complete</td></tr>".format(escape_html(hostname))
            )
        parts.append("</table>")

    parts.append("<h2>Severity levels</h2>")
    parts.append("<table>")
    parts.append("<tr><th>Severity</th><th>Meaning</th></tr>")
    for severity, color, description in SEVERITY_LEGEND:
        parts.append(
            "<tr style='background-color: {0}'><td>{1}</td><td>{2}</td></tr>".format(
                color, severity.capitalize(), escape_html(description)
            )
        )
    parts.append("</table>")

    if not payload["findings"]:
        parts.append("<p>No findings were reported by the analyzed hosts.</p>")

    for severity, entries in payload["findings"].items():
        parts.append("<h2>{0}</h2>".format(escape_html(severity.capitalize())))
        parts.append("<table>")
        parts.append("<tr><th>Finding</th><th>Affected hosts</th><th>Remediations</th></tr>")
        for entry in entries.values():
            hostnames = ", ".join(escape_html(hostname) for hostname in entry["hostnames"])
            remediations = [render_remediation(item) for item in entry["remediations"]]
            parts.append(
                "<tr><td>{0}</td><td>{1}</td><td>{2}</td></tr>".format(
                    escape_html(entry["title"]),
                    hostnames,
                    "<br>".join(item for item in remediations if item),
                )
            )
        parts.append("</table>")

    parts.append("</body>")
    parts.append("</html>")
    return "\n".join(parts) + "\n"


def find_missing(expected_hosts, reports):
    """Return the sorted expected hosts that have no (path, inventory_hostname) report."""
    return sorted(set(expected_hosts) - set(report[1] for report in reports))


def consolidate(reports, expected_hosts=()):
    """Merge the (path, inventory_hostname) reports, skipping the ones that cannot be parsed."""
    findings_list = []
    analyzed = []
    skipped = []
    hosts = []

    for path, inventory_hostname in reports:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                report_data = json.load(handle)
            findings_list.append(parse_report(report_data, inventory_hostname))
        except (IOError, OSError, ValueError, KeyError, TypeError, AttributeError) as err:
            skipped.append({"path": path, "error": "{0}: {1}".format(type(err).__name__, err)})
            continue
        analyzed.append(path)
        hosts.append(inventory_hostname)

    ordered = order_findings(merge_findings(findings_list))
    missing = find_missing(expected_hosts, reports)
    return build_payload(ordered, analyzed, skipped, sorted(hosts), missing), analyzed, skipped


def read_if_exists(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except (IOError, OSError):
        return None


def write_atomically(module, path, content):
    """Write content to a temporary file next to path, then move it into place."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".leapp-consolidated-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        module.atomic_move(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def run_module():
    module = AnsibleModule(
        argument_spec=dict(
            src=dict(type="path", required=True),
            dest_json=dict(type="path", required=True),
            dest_html=dict(type="path", required=True),
            report_filename=dict(type="str", default="leapp-report.json"),
            expected_hosts=dict(type="list", elements="str", default=[]),
        ),
        supports_check_mode=True,
    )

    src = module.params["src"]
    dest_json = module.params["dest_json"]
    dest_html = module.params["dest_html"]

    if not os.path.isdir(src):
        module.fail_json(msg="The source directory {0} does not exist".format(src))

    try:
        report_paths = find_reports(src, module.params["report_filename"])
    except (IOError, OSError) as err:
        module.fail_json(msg="Could not list {0}: {1}".format(src, err))

    reports = [(path, os.path.basename(os.path.dirname(path))) for path in report_paths]
    missing = find_missing(module.params["expected_hosts"], reports)

    result = dict(
        complete=not missing,
        reports_found=len(report_paths),
        analyzed=[],
        skipped_reports=[],
        hosts=[],
        missing_hosts=missing,
        severity_counts={},
        dest_json=None,
        dest_html=None,
    )

    if not report_paths:
        # No empty report: it would read like a clean bill of health.
        module.warn(
            "No {0} found under {1}, no consolidated report was written".format(
                module.params["report_filename"], src
            )
        )
        module.exit_json(changed=False, **result)

    payload, analyzed, skipped = consolidate(reports, module.params["expected_hosts"])

    result["complete"] = payload["metadata"]["complete"]
    result["analyzed"] = analyzed
    result["skipped_reports"] = skipped
    result["hosts"] = payload["metadata"]["hosts"]
    result["severity_counts"] = dict(
        (severity, len(entries)) for severity, entries in payload["findings"].items()
    )
    result["dest_json"] = dest_json
    result["dest_html"] = dest_html

    for entry in skipped:
        module.warn("Could not parse {0}: {1}".format(entry["path"], entry["error"]))
    if skipped:
        module.warn(
            "The consolidated leapp report is INCOMPLETE, {0} of {1} reports could not be parsed."
            " Do not read it as an absence of findings.".format(len(skipped), len(report_paths))
        )

    if missing:
        module.warn(
            "The consolidated leapp report is INCOMPLETE, no report from {0} host(s): {1}".format(
                len(missing), ", ".join(missing)
            )
        )

    json_content = json.dumps(payload, indent=2, sort_keys=False) + "\n"
    html_content = render_html(payload)

    changed = json_content != read_if_exists(dest_json) or html_content != read_if_exists(dest_html)

    if changed and not module.check_mode:
        for path, content in ((dest_json, json_content), (dest_html, html_content)):
            try:
                write_atomically(module, path, content)
            except (IOError, OSError) as err:
                module.fail_json(msg="Could not write {0}: {1}".format(path, err), **result)

    module.exit_json(changed=changed, **result)


def main():
    run_module()


if __name__ == "__main__":
    main()
