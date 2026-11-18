#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright (c) 2026, Red Hat, Inc.
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
module: leapp_consolidated_report
short_description: Consolidate the leapp reports of several hosts into one JSON report
version_added: 1.9.0
author:
  - Donat Szabo (@DonatSzabo)
description:
  - "WARNING: Do not use this plugin directly! It is only for role internal use."
  - Reads the per-host C(leapp-report.json) files fetched to the controller and writes one JSON
    document with a status for every host and the findings shared between hosts.
  - Decides which findings block the upgrade with the same rules as the C(analysis) role, from
    I(known_inhibitors) and I(high_sev_as_inhibitors).
  - Reports that cannot be parsed are skipped and the result is marked incomplete.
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
  dest:
    description:
      - Path of the consolidated JSON report.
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
      - Hosts without a report get the status C(missing).
    type: list
    elements: str
    default: []
  known_inhibitors:
    description:
      - Keys of known inhibitors. They are reported with C(known=true) and do not block the upgrade.
      - A finding is C(known) when it is a known inhibitor on at least one host.
    type: list
    elements: str
    default: []
  high_sev_as_inhibitors:
    description:
      - Whether findings with the C(high) severity block the upgrade.
    type: bool
    default: false
  host_policies:
    description:
      - Policy of the hosts that differ from I(known_inhibitors) and I(high_sev_as_inhibitors).
      - Maps an inventory hostname to a dict with the optional keys C(known_inhibitors) (a list) and
        C(high_sev_as_inhibitors) (a bool). The module option is used for a missing key.
    type: dict
    default: {}
  remediation_key_map:
    description:
      - Maps a finding key to the name of the C(remediate) task that fixes it.
    type: dict
    default: {}
  remediation_title_map:
    description:
      - Maps a finding title to the name of the C(remediate) task that fixes it.
      - Used when the key is not in I(remediation_key_map).
    type: dict
    default: {}
"""

EXAMPLES = r"""
- name: Consolidate the fetched leapp reports
  infra.leapp.leapp_consolidated_report:
    src: /home/user/playbooks/ansible_leapp_analysis_logs_2026-11-11_09-00-00
    dest: /home/user/playbooks/ansible_leapp_analysis_logs_2026-11-11_09-00-00/consolidated-analysis.json
    expected_hosts: "{{ ansible_play_hosts_all }}"
    known_inhibitors: "{{ leapp_known_inhibitors }}"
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
status_counts:
  description:
    - Number of hosts per status, as in the C(summary) of the report.
    - Empty when no report was found.
  returned: always
  type: dict
  sample: {"ready": 2, "blocked_remediable": 1, "missing": 1}
severity_counts:
  description:
    - Number of distinct findings per leapp severity, as in the C(summary) of the report.
    - Empty when no report was found.
  returned: always
  type: dict
  sample: {"high": 2, "medium": 1, "low": 0, "info": 5}
dest:
  description: Path of the JSON report, or null when nothing was written.
  returned: always
  type: str
  sample: /tmp/reports/consolidated-analysis.json
"""

import contextlib
import fcntl
import hashlib
import json
import os
import tempfile
from collections import Counter

from ansible.module_utils.basic import AnsibleModule

SCHEMA_VERSION = 1

# Leapp severities, most urgent first. Others are kept as they are and rank below these.
SEVERITIES = ("high", "medium", "low", "info")

STATUSES = ("ready", "warnings", "blocked_remediable", "blocked_manual", "error", "unparsable", "missing")

COUNT_KEYS = ("blocking", "known", "inhibitor", "error") + SEVERITIES


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def severity_rank(severity):
    return len(SEVERITIES) - SEVERITIES.index(severity) if severity in SEVERITIES else 0


def find_reports(src, report_filename):
    """Return the sorted <src>/<host>/<report_filename> paths."""
    reports = []
    for entry in sorted(os.listdir(src)):
        candidate = os.path.join(src, entry, report_filename)
        if os.path.isfile(candidate):
            reports.append(candidate)
    return reports


def read_report(report_data):
    """Return (report_hostname, {key: entry}) for one leapp report, one entry per key."""
    entries = {}
    hostnames = Counter()

    for raw in report_data["entries"]:
        title = raw["title"]
        key = raw.get("key", title)
        severity = raw.get("severity", "info")
        for field, value in (("title", title), ("key", key), ("severity", severity)):
            if not isinstance(value, str):
                raise TypeError("entry {0} must be a string".format(field))
        labels = []
        for field in ("flags", "groups"):
            value = raw.get(field) or []
            if not isinstance(value, list):
                raise TypeError("entry {0} must be a list".format(field))
            labels += value
        detail = raw.get("detail") or {}
        entry = {
            "title": title,
            "severity": severity,
            "groups": set(labels),
            "variant": canonical({
                "title": title,
                "summary": raw.get("summary", ""),
                "remediations": detail.get("remediations", []),
                "external": detail.get("external", []),
                "related_resources": detail.get("related_resources", []),
                "actor": raw.get("actor", ""),
            }),
        }
        if raw.get("hostname"):
            hostnames[str(raw["hostname"])] += 1

        known = entries.get(key)
        if known:
            if severity_rank(entry["severity"]) > severity_rank(known["severity"]):
                known["severity"] = entry["severity"]
            known["groups"] |= entry["groups"]
            if entry["variant"] < known["variant"]:
                known["variant"], known["title"] = entry["variant"], entry["title"]
        else:
            entries[key] = entry

    report_hostname = min(hostnames, key=lambda name: (-hostnames[name], name)) if hostnames else None
    return report_hostname, entries


class Consolidation:
    """Collects the reports one at a time and builds the consolidated document."""

    def __init__(self, known_inhibitors=(), high_sev_as_inhibitors=False, key_map=None, title_map=None,
                 host_policies=None):
        self.known = set(known_inhibitors)
        self.high_sev_as_inhibitors = high_sev_as_inhibitors
        self.host_policies = dict(
            (host, {
                "known_inhibitors": sorted(set(policy.get("known_inhibitors", known_inhibitors))),
                "high_sev_as_inhibitors": bool(policy.get("high_sev_as_inhibitors", high_sev_as_inhibitors)),
            })
            for host, policy in (host_policies or {}).items()
        )
        self.key_map = key_map or {}
        self.title_map = title_map or {}
        self.findings = {}
        self.hosts = {}

    @staticmethod
    def would_block(severity, groups, high_sev_as_inhibitors):
        """Whether an entry blocks the upgrade unless its key is a known inhibitor."""
        return "inhibitor" in groups or "error" in groups or (high_sev_as_inhibitors and severity == "high")

    @staticmethod
    def most_common_task(tasks):
        return min(tasks, key=lambda task: (-tasks[task], task)) if tasks else None

    def remediate_task(self, key, title):
        if key in self.key_map:
            return self.key_map[key]
        return self.title_map.get(title)

    @staticmethod
    def count_variant(finding, variant):
        """Count a text variant and keep the text of the most common one, the smallest on a tie.

        Only the digest of each variant is stored, so memory does not grow with the text size.
        """
        digest = hashlib.sha256(variant.encode("utf-8")).digest()
        counts = finding["counts"]
        counts[digest] = counts.get(digest, 0) + 1
        leader = finding["leader"]
        if leader is None or counts[digest] > counts[leader[0]] or (
            counts[digest] == counts[leader[0]] and variant < leader[1]
        ):
            finding["leader"] = (digest, variant)

    def add_report(self, host, report, report_hostname, entries):
        counts = dict.fromkeys(COUNT_KEYS, 0)
        blocking = {}
        failed = False
        warned = False
        policy = self.host_policies.get(host)
        known_keys = set(policy["known_inhibitors"]) if policy else self.known
        high_sev_as_inhibitors = policy["high_sev_as_inhibitors"] if policy else self.high_sev_as_inhibitors

        for key, entry in entries.items():
            severity, groups = entry["severity"], entry["groups"]
            would_block = self.would_block(severity, groups, high_sev_as_inhibitors)
            is_known = key in known_keys and would_block
            is_blocking = would_block and not is_known

            finding = self.findings.setdefault(
                key,
                {"hosts": [], "blocking_hosts": [], "severity": severity, "groups": set(), "counts": {}, "leader": None,
                 "tasks": Counter(), "known": False},
            )
            finding["hosts"].append(host)
            finding["known"] = finding["known"] or key in known_keys
            if is_blocking:
                finding["blocking_hosts"].append(host)
            finding["groups"] |= groups
            if severity_rank(severity) > severity_rank(finding["severity"]):
                finding["severity"] = severity
            self.count_variant(finding, entry["variant"])
            task = self.remediate_task(key, entry["title"])
            if task is not None:
                finding["tasks"][task] += 1

            counts[severity] = counts.get(severity, 0) + 1
            counts["inhibitor"] += "inhibitor" in groups
            counts["error"] += "error" in groups
            counts["blocking"] += is_blocking
            counts["known"] += is_known
            if is_blocking:
                blocking[key] = task
            failed = failed or (key not in known_keys and "error" in groups)
            warned = warned or (severity == "high" and not is_blocking)

        self.hosts[host] = {
            "parsed": True,
            "report_hostname": report_hostname,
            "report": report,
            "counts": counts,
            "findings": sorted(entries),
            "blocking": blocking,
            "failed": failed,
            "warned": warned,
        }

    def add_unparsable(self, host, report):
        self.hosts[host] = {"parsed": False, "report": report}

    def build_findings(self):
        findings = {}
        for key in sorted(self.findings):
            raw = self.findings[key]
            text = json.loads(raw["leader"][1])
            groups = sorted(raw["groups"])
            findings[key] = {
                "title": text["title"],
                "severity": raw["severity"],
                "inhibitor": "inhibitor" in groups,
                "error": "error" in groups,
                "known": raw["known"],
                "blocking": bool(raw["blocking_hosts"]),
                "remediate_task": self.most_common_task(raw["tasks"]),
                "summary": text["summary"],
                "remediations": text["remediations"],
                "external": text["external"],
                "related_resources": text["related_resources"],
                "actor": text["actor"],
                "groups": groups,
                "hosts": sorted(raw["hosts"]),
                "blocking_hosts": sorted(raw["blocking_hosts"]),
                "variants": len(raw["counts"]),
            }
        return findings

    @staticmethod
    def host_status(host):
        if not host["parsed"]:
            return "unparsable"
        if host["failed"]:
            return "error"
        if host["blocking"]:
            manual = any(task is None for task in host["blocking"].values())
            return "blocked_manual" if manual else "blocked_remediable"
        return "warnings" if host["warned"] else "ready"

    def build(self, expected_hosts, skipped):
        findings = self.build_findings()
        missing = sorted(set(expected_hosts) - set(self.hosts))
        hosts = {}
        status_counts = dict.fromkeys(STATUSES, 0)

        for name in sorted(set(self.hosts) | set(missing)):
            host = self.hosts.get(name)
            if host is None:
                status = "missing"
                entry = {"report_hostname": None, "report": None, "counts": dict.fromkeys(COUNT_KEYS, 0),
                         "findings": [], "remediate_tasks": []}
            else:
                status = self.host_status(host)
                tasks = sorted(set(host.get("blocking", {}).values()) - {None})
                entry = {"report_hostname": host.get("report_hostname"), "report": host["report"],
                         "counts": host.get("counts", dict.fromkeys(COUNT_KEYS, 0)),
                         "findings": host.get("findings", []), "remediate_tasks": tasks}
            status_counts[status] += 1
            hosts[name] = dict(status=status, **entry)

        severity_counts = dict.fromkeys(SEVERITIES, 0)
        for finding in findings.values():
            severity_counts[finding["severity"]] = severity_counts.get(finding["severity"], 0) + 1
        blocking = sorted((key for key, finding in findings.items() if finding["blocking"]),
                          key=lambda key: (-len(findings[key]["blocking_hosts"]), key))

        return {
            "schema_version": SCHEMA_VERSION,
            "metadata": {
                "complete": not skipped and not missing,
                "reports_analyzed": sum(1 for host in self.hosts.values() if host["parsed"]),
                "reports_skipped": len(skipped),
                "skipped_reports": skipped,
                "missing_hosts": missing,
                "policy": {
                    "known_inhibitors": sorted(self.known),
                    "high_sev_as_inhibitors": self.high_sev_as_inhibitors,
                    "host_overrides": dict(sorted(self.host_policies.items())),
                },
            },
            "summary": {
                "status_counts": status_counts,
                "severity_counts": severity_counts,
                "blocking_findings": blocking,
            },
            "hosts": hosts,
            "findings": findings,
        }


def consolidate(reports, expected_hosts=(), **policy):
    """Merge the (path, inventory_hostname) reports, skipping the ones that cannot be parsed.

    The policy keyword arguments are those of Consolidation. Returns (payload, analyzed, skipped).
    """
    consolidation = Consolidation(**policy)
    analyzed = []
    skipped = []

    for path, host in reports:
        report = os.path.join(host, os.path.basename(path))
        try:
            with open(path, "r", encoding="utf-8") as handle:
                parsed = read_report(json.load(handle))
        except (IOError, OSError, ValueError, KeyError, TypeError, AttributeError) as err:
            skipped.append({"path": path, "error": "{0}: {1}".format(type(err).__name__, err)})
            consolidation.add_unparsable(host, report)
            continue
        consolidation.add_report(host, report, *parsed)
        analyzed.append(path)

    return consolidation.build(expected_hosts, skipped), analyzed, skipped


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


@contextlib.contextmanager
def locked(path):
    """Hold an exclusive lock on a directory, so concurrent consolidations run one at a time."""
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def write_consolidated(module):
    """Find the reports, consolidate them and write the result."""
    src = module.params["src"]
    dest = module.params["dest"]
    expected_hosts = module.params["expected_hosts"]

    try:
        report_paths = find_reports(src, module.params["report_filename"])
    except (IOError, OSError) as err:
        module.fail_json(msg="Could not list {0}: {1}".format(src, err))

    reports = [(path, os.path.basename(os.path.dirname(path))) for path in report_paths]
    missing = sorted(set(expected_hosts) - set(host for path, host in reports))

    result = dict(
        complete=not missing,
        reports_found=len(report_paths),
        analyzed=[],
        skipped_reports=[],
        hosts=[],
        missing_hosts=missing,
        status_counts={},
        severity_counts={},
        dest=None,
    )

    if not report_paths:
        # No empty report: it would read like a clean bill of health.
        module.warn(
            "No {0} found under {1}, no consolidated report was written".format(
                module.params["report_filename"], src
            )
        )
        module.exit_json(changed=False, **result)

    payload, analyzed, skipped = consolidate(
        reports,
        expected_hosts,
        known_inhibitors=module.params["known_inhibitors"],
        high_sev_as_inhibitors=module.params["high_sev_as_inhibitors"],
        host_policies=module.params["host_policies"],
        key_map=module.params["remediation_key_map"],
        title_map=module.params["remediation_title_map"],
    )

    result["complete"] = payload["metadata"]["complete"]
    result["analyzed"] = analyzed
    result["skipped_reports"] = skipped
    result["hosts"] = sorted(
        name for name, host in payload["hosts"].items() if host["status"] not in ("missing", "unparsable")
    )
    result["status_counts"] = payload["summary"]["status_counts"]
    result["severity_counts"] = payload["summary"]["severity_counts"]
    result["dest"] = dest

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

    content = json.dumps(payload, indent=2) + "\n"
    changed = content != read_if_exists(dest)

    if changed and not module.check_mode:
        try:
            write_atomically(module, dest, content)
        except (IOError, OSError) as err:
            module.fail_json(msg="Could not write {0}: {1}".format(dest, err), **result)

    module.exit_json(changed=changed, **result)


def run_module():
    module = AnsibleModule(
        argument_spec=dict(
            src=dict(type="path", required=True),
            dest=dict(type="path", required=True),
            report_filename=dict(type="str", default="leapp-report.json"),
            expected_hosts=dict(type="list", elements="str", default=[]),
            known_inhibitors=dict(type="list", elements="str", default=[]),
            high_sev_as_inhibitors=dict(type="bool", default=False),
            host_policies=dict(type="dict", default={}),
            remediation_key_map=dict(type="dict", default={}, no_log=False),
            remediation_title_map=dict(type="dict", default={}),
        ),
        supports_check_mode=True,
    )

    src = module.params["src"]

    if not os.path.isdir(src):
        module.fail_json(msg="The source directory {0} does not exist".format(src))

    for host, policy in module.params["host_policies"].items():
        if not isinstance(policy, dict) or not isinstance(policy.get("known_inhibitors", []), list):
            module.fail_json(msg="host_policies[{0}] must be a dict with a list known_inhibitors".format(host))

    # Under strategy free every host consolidates. Holding the lock from discovery to the
    # replacement of the file keeps an earlier, incomplete result from replacing a later one.
    try:
        with locked(src):
            write_consolidated(module)
    except (IOError, OSError) as err:
        module.fail_json(msg="Could not lock {0}: {1}".format(src, err))


def main():
    run_module()


if __name__ == "__main__":
    main()
