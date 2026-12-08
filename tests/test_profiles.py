"""Deployment profiles must match the cost scenarios they are priced by (D-23).

Each infra/terraform/profiles/<name>.tfvars.json is compared with its scenario in
cost/cost-model.json through cost/profiles.json: database class, Multi-AZ, storage, NAT, load
balancer and task sizes. A difference is allowed only when cost/profiles.json lists it with a reason.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ROOT / "infra" / "terraform" / "profiles"
CAMPAIGN = ROOT / "infra" / "terraform" / "roots" / "campaign"
MAPPING = json.loads((ROOT / "cost" / "profiles.json").read_text())["profiles"]
MODEL = json.loads((ROOT / "cost" / "cost-model.json").read_text())
SCENARIOS = {s["id"]: s for g in ("campaigns", "monthly_projections") for s in MODEL[g]}

DEPLOY_TIME = {"account_id", "deployment_id", "release", "upstream", "owner", "expires_at", "experiment_id",
               "task_images", "alb_certificate_arn", "alb_allowed_cidrs"}
EXPERIMENTS = {"local", "smoke", "standard", "benchmark"}
# family -> (vCPU param, GB param, ephemeral GB param) in the cost model
FAMILY_PARAMS = {
    "pipeline": [("task_vcpu", "task_gb", "task_ephemeral_gb")],
    "utility": [("utility_vcpu", "utility_gb", None)],
    "api": [("api_vcpu", "api_gb", None), ("hapi_vcpu", "hapi_gb", None)],
    "load": [("load_vcpu", "load_gb", None)],
}


def profile(name: str) -> dict:
    return json.loads((PROFILES / f"{name}.tfvars.json").read_text())


def declared_variables() -> set[str]:
    return {m for f in CAMPAIGN.glob("*.tf") for m in re.findall(r'^variable "(\w+)"', f.read_text(), re.MULTILINE)}


def prices(sid: str) -> set[str]:
    return {line["price"] for line in SCENARIOS[sid]["lines"]}


class ProfileFilesTest(unittest.TestCase):
    def test_mapping_and_files_agree(self):
        files = {p.name.removesuffix(".tfvars.json") for p in PROFILES.glob("*.tfvars.json")}
        self.assertEqual(files, set(MAPPING))
        self.assertEqual(files, {"local", "smoke", "standard", "benchmark", "ha"})

    def test_only_declared_variables(self):
        declared = declared_variables()
        for name in MAPPING:
            with self.subTest(profile=name):
                self.assertLessEqual(set(profile(name)), declared)

    def test_no_deploy_time_inputs(self):
        for name in MAPPING:
            with self.subTest(profile=name):
                self.assertFalse(set(profile(name)) & DEPLOY_TIME)

    def test_environment_matches_name(self):
        for name in MAPPING:
            self.assertEqual(profile(name)["environment"], name)

    def test_experiment_profiles_follow_d13(self):
        for name in EXPERIMENTS:
            p = profile(name)
            with self.subTest(profile=name):
                self.assertFalse(p.get("enable_nat", False))
                self.assertFalse(p.get("enable_alb", False))
                self.assertFalse(p.get("db_multi_az", False))
                self.assertTrue(p.get("db_ephemeral", True))
                self.assertFalse(p.get("schedules_enabled", False))


class ProfileCostTest(unittest.TestCase):
    def scenario_profiles(self):
        return [(n, m["scenario"], {d["item"] for d in m.get("known_differences", [])})
                for n, m in MAPPING.items() if m["scenario"]]

    def test_scenarios_exist(self):
        for _, sid, _ in self.scenario_profiles():
            self.assertIn(sid, SCENARIOS)

    def test_database(self):
        for name, sid, _ in self.scenario_profiles():
            p = profile(name)
            keys = [k for k in prices(sid) if k.startswith("rds.pg.db.")]
            with self.subTest(profile=name):
                self.assertEqual(len(keys), 1, keys)
                cls, az = re.match(r"rds\.pg\.(db\.[a-z0-9]+\.[a-z0-9]+)\.(single-az|multi-az)\.hour", keys[0]).groups()
                self.assertEqual(p["db_instance_class"], cls)
                self.assertEqual(p.get("db_multi_az", False), az == "multi-az")
                gb = SCENARIOS[sid]["params"].get("rds_gb_each")
                if gb is not None:
                    self.assertEqual(p["db_storage_gb"], gb)

    def test_network_and_load_balancer(self):
        for name, sid, _ in self.scenario_profiles():
            p, pr = profile(name), prices(sid)
            with self.subTest(profile=name):
                self.assertEqual(p.get("enable_nat", False), "vpc.nat_gateway.hour" in pr)
                self.assertEqual(p.get("enable_alb", False), "elb.alb.hour" in pr)

    def test_task_sizes(self):
        for name, sid, known in self.scenario_profiles():
            params, sizes = SCENARIOS[sid]["params"], profile(name).get("task_sizes", {})
            priced = set()
            for family, options in FAMILY_PARAMS.items():
                for vcpu, gb, eph in options:
                    if vcpu in params:
                        priced.add(family)
                        with self.subTest(profile=name, family=family):
                            self.assertIn(family, sizes)
                            self.assertEqual(sizes[family]["cpu"], int(params[vcpu] * 1024))
                            self.assertEqual(sizes[family]["memory"], int(params[gb] * 1024))
                            if eph:
                                self.assertEqual(sizes[family].get("ephemeral_gb", 21), params[eph])
                        break
            with self.subTest(profile=name):
                self.assertEqual(set(sizes) - priced, set(), "a family is sized but not priced")

    def test_known_differences_are_real(self):
        """A listed difference must correspond to something the scenario actually prices."""
        for name, sid, known in self.scenario_profiles():
            for item in known:
                with self.subTest(profile=name, item=item):
                    self.assertTrue(item in prices(sid) or item.split()[0] + "_tasks" in SCENARIOS[sid]["params"], item)


if __name__ == "__main__":
    unittest.main()
