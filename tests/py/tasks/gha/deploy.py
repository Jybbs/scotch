"""
Exercises the deploy job's actual condition for the combinations of job
results a run can reach, including a failed build skipping publication.
"""

from minijinja import Environment
from pytest    import mark
from yaml      import safe_load

from scotch.cli.settings import root


@mark.parametrize(
    ("changes", "deploy"),
    [
        ({}, True),
        ({"publish": "failure"}, False),
        ({"build": "failure"}, False),
        ({"publish": "cancelled"}, False),
        ({"publish": "skipped"}, False),
        ({"build": "failure", "publish": "skipped"}, False),
        ({"build": "cancelled", "publish": "skipped"}, False),
        ({"build": "skipped", "publish": "skipped"}, False),
        ({"build": "skipped", "publish": "skipped", "store": "false"}, True),
        ({"build": "skipped", "publish": "skipped", "store": ""}, False),
        ({"build": "failure", "publish": "skipped", "store": "false"}, False),
        (
            {
                "build"   : "skipped",
                "order"   : "failure",
                "publish" : "skipped",
                "store"   : "false"
            },
            False
        ),
        ({"coverage": "failure"}, False),
        ({"coverage": "skipped"}, False),
        ({"press": "failure"}, False),
        ({"press": "cancelled"}, False),
        ({"cancelled": "true"}, False),
        ({"ref": "refs/heads/other"}, False)
    ]
)
def test_the_site_requires_checks_and_the_requested_publication(
    changes : dict[str, str],
    deploy  : bool
):
    """
    Asserts that the site deploys only where every check it needs passed and
    the requested store published, reading only the jobs under `needs`.
    """
    workflow = root() / ".github/workflows/deploy.yml"
    job      = safe_load(workflow.read_text())["jobs"]["deploy"]
    needs    = {name: {"result": changes.get(name, "success")} for name in job["needs"]}
    needs["order"]["outputs"] = {"store": changes.get("store", "true")}
    condition                 = (
        job["if"].removeprefix("${{")
                 .removesuffix("}}")
                 .replace("!", "not ")
                 .replace("&&", "and")
                 .replace("||", "or")
    )
    assert Environment(undefined_behavior="strict").eval_expr(
        condition,
        cancelled = lambda: changes.get("cancelled") == "true",
        github    = {"ref": changes.get("ref", "refs/heads/main")},
        needs     = needs
    ) is deploy
