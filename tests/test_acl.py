"""T-ACL: path rules to roles, fail closed, most specific wins, extra sources only narrow."""
import pytest

from common.acl import AclError, AclFile, combine, normalize_rel_path, visible

YAML = """
roles: [director, hr, finance, it, project, sales]
rules:
  - {path: "hr/**",       roles: [hr, director]}
  - {path: "finance/**",  roles: [finance, director]}
  - {path: "projects/**", roles: [project, sales, director]}
  - {path: "projects/acme/contract*", roles: [director]}
  - {path: "projects/*/public/**", roles: [project, sales, director, it]}
"""


@pytest.fixture
def acl(tmp_path):
    p = tmp_path / "acl.yaml"; p.write_text(YAML)
    return AclFile.load(p)


def test_basic_folder_rules(acl):
    assert acl.roles_for("hr/policy.pdf") == {"hr", "director"}
    assert acl.roles_for("hr/2026/sub/deep/x.txt") == {"hr", "director"}
    assert acl.roles_for("projects/acme/plan.docx") == {"project", "sales", "director"}


def test_most_specific_rule_wins_and_can_narrow(acl):
    assert acl.roles_for("projects/acme/contract_v2.pdf") == {"director"}
    assert acl.roles_for("projects/other/contract_v2.pdf") == {"project", "sales", "director"}




def test_tie_between_two_rules_takes_the_narrower_answer(tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text('rules:\n  - {path: "x/f*", roles: [a, b]}\n  - {path: "x/*f", roles: [b, c]}\n')
    assert AclFile.load(p).roles_for("x/ff") == {"b"}


def test_no_matching_rule_means_nobody_by_default(acl):
    assert acl.roles_for("misc/readme.txt") == frozenset()
    assert acl.roles_for("hr") == frozenset()           # a file named like a folder is not inside it


def test_default_can_be_set_explicitly(tmp_path):
    p = tmp_path / "a.yaml"; p.write_text("rules: []\ndefault: [director]\n")
    assert AclFile.load(p).roles_for("anything/x.txt") == {"director"}


def test_wildcard_segments(acl):
    assert acl.roles_for("projects/acme/public/brochure.pdf") == {"project", "sales", "director", "it"}
    assert acl.roles_for("projects/acme/private/brochure.pdf") == {"project", "sales", "director"}


@pytest.mark.parametrize("bad", ["", "/etc/passwd", "../x", "a/../b", "a//b", "a/./b"])
def test_bad_paths_are_rejected(acl, bad):
    with pytest.raises(AclError):
        acl.roles_for(bad)
    with pytest.raises(AclError):
        normalize_rel_path(bad)


@pytest.mark.parametrize("text,why", [
    ("rules: [", "not valid YAML"), ("- a", "mapping"), ("rules: {}", "must be a list"),
    ("rules: []\nextra: 1", "unknown keys"),
    ("rules:\n  - {path: a, roles: [Bad]}", "bad role name"),
    ("roles: [a]\nrules:\n  - {path: x, roles: [b]}", "not in the declared role list"),
    ("rules:\n  - {path: x, roles: [a], extra: 1}", "exactly"),
    ("rules:\n  - {path: ../x, roles: [a]}", "bad path"),
    ("rules:\n  - {path: a**b, roles: [a]}", "whole path segment"),
    ("rules:\n  - {path: x, roles: [a]}\n  - {path: x, roles: [b]}", "duplicate"),
    ("rules: []\ndefault: oops", "must be a list"),
])
def test_malformed_files_are_refused_whole(tmp_path, text, why):
    p = tmp_path / "a.yaml"; p.write_text(text)
    with pytest.raises(AclError, match=why):
        AclFile.load(p)


def test_digest_changes_with_the_file(tmp_path):
    p = tmp_path / "a.yaml"; p.write_text("rules: []\n")
    d1 = AclFile.load(p).digest
    p.write_text("rules: []\ndefault: [x]\n")
    assert AclFile.load(p).digest != d1


def test_visibility_is_an_intersection_and_empty_means_invisible():
    assert visible(frozenset({"hr", "director"}), frozenset({"intern", "hr"}))
    assert not visible(frozenset({"hr"}), frozenset({"intern"}))
    assert not visible(frozenset(), frozenset({"director"}))
    assert not visible(frozenset({"hr"}), frozenset())


def test_extra_sources_can_only_narrow(acl):
    class OnlyHr:
        def roles_for(self, rel_path): return frozenset({"hr", "intern"})
    c = combine(acl, OnlyHr())
    assert c.roles_for("hr/x.pdf") == {"hr"}                 # 'intern' is not added by the extra source
    assert c.roles_for("finance/x.pdf") == frozenset()
