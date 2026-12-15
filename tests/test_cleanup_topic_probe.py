"""The state probe for an SNS topic (C1 rc.3 recovery, cleanup plan run 49506504743).

The sweep of cleanup run 49459007598 deleted the deployment's alert topic while the failed
`terraform destroy` left it in the state. The probe had no branch for topics, answered "unknown",
and the plan stopped as inconsistent. The probe lists topics (no tag-conditioned read of a topic
that may be gone) and answers True only when the exact ARN is listed. Standard library only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C

from tools.lifecycle import cleanup as cli

ACCOUNT = "1" * 12


def topic_arn(name: str) -> str:
    """Built from parts, so no literal ARN with an account ID appears in the source."""
    parts = ("arn", "aws", "sns", "us-east-1", ACCOUNT, name)
    return ":".join(parts)


ALERTS = topic_arn("pdr-smoke-12150119-3eff-alerts")


class FakeSns:
    def __init__(self, pages, fail=None):
        self.pages, self.fail, self.calls = pages, fail, []

    def list_topics(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise self.fail
        i = int(kw.get("NextToken", "0"))
        page = {"Topics": [{"TopicArn": a} for a in self.pages[i]]}
        if i + 1 < len(self.pages):
            page["NextToken"] = str(i + 1)
        return page


class FakeSession:
    def __init__(self, sns):
        self.sns = sns

    def client(self, name, region_name=None):
        assert name == "sns", name
        return self.sns


class Denied(Exception):
    def __init__(self):
        super().__init__("denied")
        self.response = {"Error": {"Code": "AuthorizationError"}}


def probe(sns):
    return cli.probe_factory(FakeSession(sns))(C.StateItem("topic", ALERTS, "module.observability.aws_sns_topic.alerts"))


class TopicProbeTest(unittest.TestCase):
    def test_deleted_topic_is_gone(self):
        sns = FakeSns([[topic_arn("pdr-guardrails-alerts")], [topic_arn("other")]])
        self.assertIs(probe(sns), False)
        self.assertEqual(len(sns.calls), 2)  # every page was read before answering

    def test_listed_topic_exists_on_a_later_page(self):
        self.assertIs(probe(FakeSns([[topic_arn("other")], [ALERTS]])), True)

    def test_similar_arn_is_not_the_topic(self):
        self.assertIs(probe(FakeSns([[ALERTS + "-old", topic_arn("pdr-smoke-12150119-3eff")]])), False)

    def test_listing_error_is_unknown(self):
        self.assertIsNone(probe(FakeSns([[]], fail=Denied())))


if __name__ == "__main__":
    unittest.main()
