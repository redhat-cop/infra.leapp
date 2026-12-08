"""Unit tests for the leapp_consolidated_report module."""

import json
import os

import pytest

from ansible_collections.infra.leapp.plugins.modules.leapp_consolidated_report import (
    SCHEMA_VERSION,
    STATUSES,
    canonical,
    consolidate,
    find_reports,
    read_report,
    write_atomically,
)

KEY = "4d9174ec75e27f2713b672d8932a06ebaa84dfb3"
OTHER_KEY = "9881b25faceeeaa7a6478bcdac29afd7f6baaaed"


def entry(**overrides):
    """A minimal leapp 1.2.0 report entry, overridable per test."""
    base = {
        "title": "cgroups-v1 enabled on the system",
        "hostname": "host01.example.com",
        "severity": "info",
        "groups": ["boot"],
        "key": KEY,
        "summary": "The system uses cgroups-v1.",
    }
    base.update(overrides)
    return base


def inhibitor(**overrides):
    return entry(severity="high", groups=["inhibitor", "boot"], **overrides)


def report(*entries):
    return {"leapp_run_id": "test", "entries": list(entries)}


def run(tmp_path, reports, expected=(), **policy):
    """Write {host: report or raw text} in the fetch layout and consolidate it."""
    paths = []
    for host, content in reports.items():
        host_dir = tmp_path / host
        host_dir.mkdir()
        path = host_dir / "leapp-report.json"
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        paths.append((str(path), host))
    return consolidate(paths, expected, **policy)


def run_twice(tmp_path, reports):
    """Consolidate the same reports in two directories, the second in reverse order."""
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    return run(first, reports)[0], run(second, dict(reversed(list(reports.items()))))[0]


def statuses(payload):
    return {name: host["status"] for name, host in payload["hosts"].items()}


class TestReadReport:
    def test_flags_and_groups_are_both_used(self):
        raw = entry(flags=["inhibitor"], groups=["boot"])
        assert read_report(report(raw))[1][KEY]["groups"] == {"inhibitor", "boot"}

    @pytest.mark.parametrize("raw", [{"flags": None, "groups": ["x"]}, {"flags": ["x"], "groups": None}])
    def test_null_flags_or_groups(self, raw):
        assert read_report(report(entry(**raw)))[1][KEY]["groups"] == {"x"}

    def test_key_falls_back_to_title(self):
        raw = entry()
        del raw["key"]
        assert list(read_report(report(raw))[1]) == ["cgroups-v1 enabled on the system"]

    def test_missing_severity_is_info(self):
        raw = entry()
        del raw["severity"]
        assert read_report(report(raw))[1][KEY]["severity"] == "info"

    def test_duplicate_key_keeps_highest_severity_and_all_groups(self):
        first = entry(severity="low", groups=["a"])
        second = entry(severity="high", groups=["error"])
        parsed = read_report(report(first, second))[1][KEY]
        assert parsed["severity"] == "high"
        assert parsed["groups"] == {"a", "error"}

    def test_report_hostname_is_the_most_common_one(self):
        entries = [entry(key="a", hostname="x"), entry(key="b", hostname="y"), entry(key="c", hostname="y")]
        assert read_report(report(*entries))[0] == "y"

    def test_report_hostname_tie_picks_the_smallest(self):
        entries = [entry(key="a", hostname="y"), entry(key="b", hostname="x")]
        assert read_report(report(*entries))[0] == "x"

    def test_report_hostname_is_none_without_hostnames(self):
        raw = entry()
        del raw["hostname"]
        assert read_report(report(raw))[0] is None

    def test_variant_does_not_depend_on_key_order(self):
        first = entry(detail={"remediations": [{"type": "hint", "context": "x"}]})
        second = entry(detail={"remediations": [{"context": "x", "type": "hint"}]})
        assert read_report(report(first))[1][KEY]["variant"] == read_report(report(second))[1][KEY]["variant"]

    def test_missing_entries_raises(self):
        with pytest.raises(KeyError):
            read_report({"leapp_run_id": "test"})


class TestLayout:
    def test_top_level_keys_and_version(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry())})[0]
        assert list(payload) == ["schema_version", "metadata", "summary", "hosts", "findings"]
        assert payload["schema_version"] == SCHEMA_VERSION
        assert list(payload["summary"]) == ["status_counts", "severity_counts", "blocking_findings"]
        assert list(payload["summary"]["status_counts"]) == list(STATUSES)

    def test_finding_and_host_fields(self, tmp_path):
        raw = entry(
            actor="some_actor",
            detail={
                "remediations": [{"type": "hint", "context": "x"}],
                "external": [{"title": "t", "url": "u"}],
                "related_resources": [{"scheme": "package", "title": "p"}],
            },
        )
        payload = run(tmp_path, {"a": report(raw)})[0]
        assert payload["findings"][KEY] == {
            "title": "cgroups-v1 enabled on the system",
            "severity": "info",
            "inhibitor": False,
            "error": False,
            "known": False,
            "blocking": False,
            "remediate_task": None,
            "summary": "The system uses cgroups-v1.",
            "remediations": [{"type": "hint", "context": "x"}],
            "external": [{"title": "t", "url": "u"}],
            "related_resources": [{"scheme": "package", "title": "p"}],
            "actor": "some_actor",
            "groups": ["boot"],
            "hosts": ["a"],
            "blocking_hosts": [],
            "variants": 1,
        }
        assert payload["hosts"]["a"] == {
            "status": "ready",
            "report_hostname": "host01.example.com",
            "report": "a/leapp-report.json",
            "counts": {
                "blocking": 0, "known": 0, "inhibitor": 0, "error": 0, "high": 0, "medium": 0, "low": 0, "info": 1,
            },
            "findings": [KEY],
            "remediate_tasks": [],
        }

    def test_inhibitor_is_a_flag_not_a_severity(self, tmp_path):
        payload = run(tmp_path, {"a": report(inhibitor())})[0]
        assert payload["findings"][KEY]["severity"] == "high"
        assert payload["findings"][KEY]["inhibitor"] is True
        assert payload["summary"]["severity_counts"] == {"high": 1, "medium": 0, "low": 0, "info": 0}

    def test_unknown_severity_is_kept(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry(severity="critical"))})[0]
        assert payload["findings"][KEY]["severity"] == "critical"
        assert payload["summary"]["severity_counts"]["critical"] == 1
        assert payload["hosts"]["a"]["counts"]["critical"] == 1

    def test_finding_severity_is_the_highest_across_hosts(self, tmp_path):
        reports = {"a": report(entry(severity="low")), "b": report(entry(severity="high")), "c": report(entry(severity="medium"))}
        assert run(tmp_path, reports)[0]["findings"][KEY]["severity"] == "high"

    def test_host_with_a_clean_report_is_listed(self, tmp_path):
        payload = run(tmp_path, {"clean": report(), "dirty": report(entry())})[0]
        assert list(payload["hosts"]) == ["clean", "dirty"]
        assert payload["hosts"]["clean"]["status"] == "ready"
        assert payload["metadata"]["reports_analyzed"] == 2

    def test_findings_list_their_hosts_sorted(self, tmp_path):
        payload = run(tmp_path, {"b": report(entry()), "a": report(entry())})[0]
        assert payload["findings"][KEY]["hosts"] == ["a", "b"]

    def test_blocking_findings_are_ordered_by_host_count(self, tmp_path):
        reports = {
            "a": report(inhibitor(key="k1", title="one"), inhibitor(key="k2", title="two")),
            "b": report(inhibitor(key="k2", title="two")),
        }
        assert run(tmp_path, reports)[0]["summary"]["blocking_findings"] == ["k2", "k1"]

    def test_blocking_findings_are_ordered_by_blocked_hosts_not_affected_hosts(self, tmp_path):
        reports = {
            "a": report(inhibitor(key="k1", title="one"), inhibitor(key="k2", title="two")),
            "b": report(entry(key="k1", title="one", severity="high"), inhibitor(key="k2", title="two")),
            "c": report(entry(key="k1", title="one", severity="high")),
        }
        payload = run(tmp_path, reports)[0]
        assert payload["findings"]["k1"]["hosts"] == ["a", "b", "c"]
        assert payload["findings"]["k1"]["blocking_hosts"] == ["a"]
        assert payload["summary"]["blocking_findings"] == ["k2", "k1"]

    def test_output_is_deterministic(self, tmp_path):
        reports = {"a": report(inhibitor(), entry(key="k2", title="t2")), "b": report(entry(summary="other"))}
        first, second = run_twice(tmp_path, reports)
        assert json.dumps(first) == json.dumps(second)


class TestBlocking:
    def test_inhibitor_blocks(self, tmp_path):
        assert run(tmp_path, {"a": report(inhibitor())})[0]["findings"][KEY]["blocking"] is True

    def test_error_group_blocks(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry(groups=["error"]))})[0]
        assert payload["findings"][KEY]["blocking"] is True
        assert payload["findings"][KEY]["error"] is True

    def test_inhibitor_in_flags_blocks(self, tmp_path):
        raw = entry(flags=["inhibitor"], groups=[])
        assert run(tmp_path, {"a": report(raw)})[0]["findings"][KEY]["blocking"] is True

    def test_high_does_not_block_by_default(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry(severity="high"))})[0]
        assert payload["findings"][KEY]["blocking"] is False

    def test_high_blocks_with_the_policy(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry(severity="high"))}, high_sev_as_inhibitors=True)[0]
        assert payload["findings"][KEY]["blocking"] is True
        assert payload["metadata"]["policy"]["high_sev_as_inhibitors"] is True

    def test_a_finding_lists_only_the_hosts_where_it_blocks(self, tmp_path):
        reports = {"a": report(inhibitor()), "b": report(entry(severity="high"))}
        payload = run(tmp_path, reports)[0]
        assert payload["findings"][KEY]["blocking"] is True
        assert payload["findings"][KEY]["hosts"] == ["a", "b"]
        assert payload["findings"][KEY]["blocking_hosts"] == ["a"]
        assert statuses(payload) == {"a": "blocked_manual", "b": "warnings"}

    def test_high_policy_uses_the_severity_of_each_host(self, tmp_path):
        reports = {"a": report(entry(severity="high")), "b": report(entry(severity="low"))}
        finding = run(tmp_path, reports, high_sev_as_inhibitors=True)[0]["findings"][KEY]
        assert finding["blocking_hosts"] == ["a"]

    def test_known_inhibitor_is_kept_but_does_not_block(self, tmp_path):
        payload = run(tmp_path, {"a": report(inhibitor())}, known_inhibitors=[KEY])[0]
        assert payload["findings"][KEY]["known"] is True
        assert payload["findings"][KEY]["inhibitor"] is True
        assert payload["findings"][KEY]["blocking"] is False
        assert payload["findings"][KEY]["blocking_hosts"] == []
        assert payload["hosts"]["a"]["counts"]["inhibitor"] == 1
        assert payload["hosts"]["a"]["counts"]["blocking"] == 0
        assert payload["hosts"]["a"]["counts"]["known"] == 1
        assert payload["metadata"]["policy"]["known_inhibitors"] == [KEY]

    def test_a_known_high_inhibitor_leaves_the_host_with_warnings(self, tmp_path):
        payload = run(tmp_path, {"a": report(inhibitor())}, known_inhibitors=[KEY])[0]
        assert statuses(payload) == {"a": "warnings"}

    def test_known_counts_only_entries_that_would_block(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry())}, known_inhibitors=[KEY])[0]
        assert payload["findings"][KEY]["known"] is True
        assert payload["hosts"]["a"]["counts"]["known"] == 0

    def test_known_matches_the_key_only(self, tmp_path):
        payload = run(tmp_path, {"a": report(inhibitor())}, known_inhibitors=["cgroups-v1 enabled on the system"])[0]
        assert payload["findings"][KEY]["known"] is False


class TestRemediateTask:
    def test_key_map_is_used(self, tmp_path):
        payload = run(tmp_path, {"a": report(inhibitor())}, key_map={KEY: "task_by_key"})[0]
        assert payload["findings"][KEY]["remediate_task"] == "task_by_key"

    def test_title_map_is_the_fallback(self, tmp_path):
        title = "cgroups-v1 enabled on the system"
        payload = run(tmp_path, {"a": report(inhibitor())}, title_map={title: "task_by_title"})[0]
        assert payload["findings"][KEY]["remediate_task"] == "task_by_title"

    def test_key_wins_over_title(self, tmp_path):
        title = "cgroups-v1 enabled on the system"
        payload = run(tmp_path, {"a": report(inhibitor())}, key_map={KEY: "by_key"}, title_map={title: "by_title"})[0]
        assert payload["findings"][KEY]["remediate_task"] == "by_key"

    def test_no_match_is_none(self, tmp_path):
        payload = run(tmp_path, {"a": report(inhibitor())}, key_map={"other": "x"})[0]
        assert payload["findings"][KEY]["remediate_task"] is None

    def test_host_lists_the_tasks_of_its_blocking_findings(self, tmp_path):
        reports = {"a": report(inhibitor(), inhibitor(key=OTHER_KEY, title="two"), entry(key="k3", title="three"))}
        payload = run(tmp_path, reports, key_map={KEY: "t1", OTHER_KEY: "t1", "k3": "t3"})[0]
        assert payload["hosts"]["a"]["remediate_tasks"] == ["t1"]


class TestHostStatus:
    def test_ready(self, tmp_path):
        assert statuses(run(tmp_path, {"a": report(entry())})[0]) == {"a": "ready"}

    def test_warnings_for_a_high_finding_that_does_not_block(self, tmp_path):
        assert statuses(run(tmp_path, {"a": report(entry(severity="high"))})[0]) == {"a": "warnings"}

    def test_medium_is_not_a_warning(self, tmp_path):
        assert statuses(run(tmp_path, {"a": report(entry(severity="medium"))})[0]) == {"a": "ready"}

    def test_blocked_remediable(self, tmp_path):
        payload = run(tmp_path, {"a": report(inhibitor())}, key_map={KEY: "task"})[0]
        assert statuses(payload) == {"a": "blocked_remediable"}

    def test_blocked_manual_when_one_blocking_finding_has_no_task(self, tmp_path):
        reports = {"a": report(inhibitor(), inhibitor(key=OTHER_KEY, title="two"))}
        assert statuses(run(tmp_path, reports, key_map={KEY: "task"})[0]) == {"a": "blocked_manual"}

    def test_error_ranks_above_blocked(self, tmp_path):
        reports = {"a": report(inhibitor(), entry(key=OTHER_KEY, title="two", groups=["error"]))}
        payload = run(tmp_path, reports, key_map={KEY: "task"})[0]
        assert statuses(payload) == {"a": "error"}
        assert payload["hosts"]["a"]["counts"]["blocking"] == 2
        assert payload["hosts"]["a"]["remediate_tasks"] == ["task"]

    def test_known_error_does_not_give_the_error_status(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry(groups=["error"]))}, known_inhibitors=[KEY])[0]
        assert statuses(payload) == {"a": "ready"}

    def test_high_policy_without_a_task_is_blocked_manual(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry(severity="high"))}, high_sev_as_inhibitors=True)[0]
        assert statuses(payload) == {"a": "blocked_manual"}

    def test_unparsable(self, tmp_path):
        payload, analyzed, skipped = run(tmp_path, {"a": "not json", "b": report()})
        assert statuses(payload) == {"a": "unparsable", "b": "ready"}
        assert payload["hosts"]["a"]["report"] == "a/leapp-report.json"
        assert analyzed == [str(tmp_path / "b" / "leapp-report.json")]
        assert len(skipped) == 1 and skipped[0]["error"]

    def test_unparsable_report_without_entries(self, tmp_path):
        payload, analyzed, skipped = run(tmp_path, {"a": {"leapp_run_id": "x"}})
        assert statuses(payload) == {"a": "unparsable"}
        assert "KeyError" in skipped[0]["error"]

    def test_missing(self, tmp_path):
        payload = run(tmp_path, {"a": report()}, expected=["a", "host10"])[0]
        assert statuses(payload) == {"a": "ready", "host10": "missing"}
        assert payload["hosts"]["host10"]["report"] is None
        assert payload["hosts"]["host10"]["report_hostname"] is None
        assert payload["hosts"]["host10"]["counts"]["blocking"] == 0
        assert payload["metadata"]["missing_hosts"] == ["host10"]

    def test_unparsable_host_is_not_also_missing(self, tmp_path):
        payload = run(tmp_path, {"a": "not json"}, expected=["a"])[0]
        assert payload["metadata"]["missing_hosts"] == []

    def test_unexpected_host_is_still_listed(self, tmp_path):
        payload = run(tmp_path, {"extra": report()}, expected=["other"])[0]
        assert statuses(payload) == {"extra": "ready", "other": "missing"}

    def test_status_counts(self, tmp_path):
        reports = {"a": report(), "b": report(inhibitor()), "c": "bad"}
        counts = run(tmp_path, reports, expected=["a", "b", "c", "d"])[0]["summary"]["status_counts"]
        assert counts == {
            "ready": 1, "warnings": 0, "blocked_remediable": 0, "blocked_manual": 1,
            "error": 0, "unparsable": 1, "missing": 1,
        }


class TestComplete:
    def test_complete(self, tmp_path):
        metadata = run(tmp_path, {"a": report()}, expected=["a"])[0]["metadata"]
        assert metadata["complete"] is True
        assert metadata["reports_analyzed"] == 1 and metadata["reports_skipped"] == 0

    def test_a_missing_host_makes_it_incomplete(self, tmp_path):
        assert run(tmp_path, {"a": report()}, expected=["a", "b"])[0]["metadata"]["complete"] is False

    def test_an_unparsable_report_makes_it_incomplete(self, tmp_path):
        metadata = run(tmp_path, {"a": "bad"})[0]["metadata"]
        assert metadata["complete"] is False
        assert metadata["reports_skipped"] == 1
        assert metadata["skipped_reports"][0]["path"].endswith("a/leapp-report.json")

    def test_no_reports_is_formally_complete(self):
        payload = consolidate([])[0]
        assert payload["hosts"] == {} and payload["findings"] == {}
        assert payload["metadata"]["complete"] is True


class TestVariants:
    def test_identical_text_is_one_variant(self, tmp_path):
        payload = run(tmp_path, {"a": report(entry()), "b": report(entry())})[0]
        assert payload["findings"][KEY]["variants"] == 1

    def test_the_most_common_text_wins(self, tmp_path):
        reports = {
            "a": report(entry(summary="common")),
            "b": report(entry(summary="common")),
            "c": report(entry(summary="rare")),
        }
        finding = run(tmp_path, reports)[0]["findings"][KEY]
        assert finding["summary"] == "common"
        assert finding["variants"] == 2
        assert finding["hosts"] == ["a", "b", "c"]

    def test_a_tie_picks_the_smallest_canonical_text(self, tmp_path):
        reports = {"a": report(entry(summary="b text")), "b": report(entry(summary="a text"))}
        for payload in run_twice(tmp_path, reports):
            assert payload["findings"][KEY]["summary"] == "a text"

    def test_a_majority_that_arrives_late_still_wins(self, tmp_path):
        reports = dict(
            (host, report(entry(summary=text)))
            for host, text in (("a", "x"), ("b", "y"), ("c", "y"), ("d", "x"), ("e", "x"))
        )
        for payload in run_twice(tmp_path, reports):
            assert payload["findings"][KEY]["summary"] == "x"
            assert payload["findings"][KEY]["variants"] == 2

    def test_remediations_are_not_unioned(self, tmp_path):
        def raw(context):
            return entry(detail={"remediations": [{"type": "hint", "context": context}]})
        reports = {"a": report(raw("one")), "b": report(raw("two")), "c": report(raw("one"))}
        finding = run(tmp_path, reports)[0]["findings"][KEY]
        assert finding["remediations"] == [{"type": "hint", "context": "one"}]
        assert finding["variants"] == 2

    def test_the_canonical_form_ignores_key_order(self):
        assert canonical({"b": 1, "a": 2}) == canonical({"a": 2, "b": 1})


class TestFindReports:
    def test_finds_one_report_per_host_directory(self, tmp_path):
        for host in ("b.example.com", "a.example.com"):
            (tmp_path / host).mkdir()
            (tmp_path / host / "leapp-report.json").write_text("{}")
        (tmp_path / "consolidated-analysis.json").write_text("{}")
        (tmp_path / "empty-host").mkdir()

        found = find_reports(str(tmp_path), "leapp-report.json")
        assert [path.split("/")[-2] for path in found] == ["a.example.com", "b.example.com"]

    def test_empty_directory(self, tmp_path):
        assert find_reports(str(tmp_path), "leapp-report.json") == []

    def test_honours_a_custom_filename(self, tmp_path):
        (tmp_path / "host").mkdir()
        (tmp_path / "host" / "other.json").write_text("{}")
        assert find_reports(str(tmp_path), "leapp-report.json") == []
        assert len(find_reports(str(tmp_path), "other.json")) == 1


class FakeModule:
    def __init__(self, fail=False):
        self.fail = fail

    def atomic_move(self, src, dest):
        if self.fail:
            raise OSError("boom")
        os.replace(src, dest)


class TestWriteAtomically:
    def test_writes_and_replaces_the_destination(self, tmp_path):
        dest = tmp_path / "out.json"
        dest.write_text("old")

        write_atomically(FakeModule(), str(dest), "new \u00e9\n")

        assert dest.read_text(encoding="utf-8") == "new \u00e9\n"
        assert os.listdir(str(tmp_path)) == ["out.json"]

    def test_temporary_file_is_removed_on_failure(self, tmp_path):
        dest = tmp_path / "out.json"
        dest.write_text("old")

        with pytest.raises(OSError):
            write_atomically(FakeModule(fail=True), str(dest), "new")

        assert dest.read_text() == "old"
        assert os.listdir(str(tmp_path)) == ["out.json"]
