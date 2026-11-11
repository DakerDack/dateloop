import tempfile
import unittest
from pathlib import Path

from scripts.plan_group_splits import SPLITS, make_plan, reviewed_rows


def sample(rid, group):
    return {"review_id": rid, "group_id": group, "archive_path": f"source/{rid}.jpg", "image_sha256": rid}


class PlanGroupSplitsTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            sample(f"sample_{n}", f"group_{n // 2}") for n in range(18)
        ]
        self.plan = make_plan(self.rows, (7, 2, 1))

    def test_initial_plan_is_stable_and_keeps_groups_whole(self):
        self.assertEqual(self.plan, make_plan(list(reversed(self.rows)), (7, 2, 1)))
        self.assertEqual(set(self.plan["counts"]), set(SPLITS))
        self.assertEqual(sum(self.plan["counts"].values()), len(self.rows))
        groups = {}
        for row in self.plan["rows"]:
            self.assertEqual(groups.setdefault(row["group_id"], row["split"]), row["split"])

    def test_extension_preserves_locked_test_and_reserves_held_out_groups(self):
        plan = make_plan([*self.rows, sample("new", "new_group")], previous=self.plan)
        self.assertEqual(plan["locked_test_membership_sha256"], self.plan["locked_test_membership_sha256"])
        self.assertEqual(next(r for r in plan["rows"] if r["review_id"] == "new")["split"], "train")
        locked = next(row for row in self.plan["rows"] if row["split"] == "locked_test")
        with self.assertRaisesRegex(ValueError, "reserved group"):
            make_plan([*self.rows, sample("new", locked["group_id"])], previous=self.plan)
        with self.assertRaisesRegex(ValueError, "locked test member missing"):
            make_plan([row for row in self.rows if row["review_id"] != locked["review_id"]], previous=self.plan)
        changed = [dict(row, image_sha256="changed") if row["review_id"] == locked["review_id"] else row
                   for row in self.rows]
        with self.assertRaisesRegex(ValueError, "identity or group changed"):
            make_plan(changed, previous=self.plan)

    def test_unreviewed_groups_and_duplicate_images_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            groups = root / "groups.csv"
            header = "review_id,archive_path,group_id,group_review_status\n"
            (root / "image_index.csv").write_text(
                "review_id,archive_path,image_file\na,source/a.jpg,a.jpg\nb,source/b.jpg,b.jpg\n",
                encoding="utf-8",
            )
            groups.write_text(header + "a,source/a.jpg,first,accepted\nb,source/b.jpg,second,provisional\n",
                              encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "1/2 images lack a confirmed group_id"):
                reviewed_rows(groups, root)
            groups.write_text(header + "a,source/a.jpg,first,accepted\nb,source/b.jpg,second,accepted\n",
                              encoding="utf-8")
            (root / "images").mkdir()
            for name in ("a.jpg", "b.jpg"):
                (root / "images" / name).write_bytes(b"identical")
            with self.assertRaisesRegex(ValueError, "byte-identical images"):
                reviewed_rows(groups, root)


if __name__ == "__main__":
    unittest.main()
