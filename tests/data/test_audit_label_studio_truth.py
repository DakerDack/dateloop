import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.audit_label_studio_truth import audit


class AuditLabelStudioTruthTest(unittest.TestCase):
    def make_db(self, path: Path) -> None:
        connection = sqlite3.connect(path)
        try:
            connection.executescript(
                """
                create table task (project_id integer, is_labeled integer);
                create table prediction (project_id integer, model_version text);
                create table task_completion (project_id integer, prediction text);
                """
            )
            connection.executemany("insert into task values (?, ?)", [(1, 1), (1, 1), (2, 0)])
            connection.executemany("insert into prediction values (?, ?)", [(1, 'source-unreviewed'), (2, 'g2')])
            connection.executemany("insert into task_completion values (?, ?)", [(1, '{}'), (1, None)])
            connection.commit()
        finally:
            connection.close()

    def test_distinguishes_prediction_completion_from_human_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "label_studio.sqlite3"
            self.make_db(database)
            report = audit(database)
            self.assertEqual(report["database"], database.name)
            self.assertEqual(report["project_1"]["tasks"], 2)
            self.assertEqual(report["project_1"]["completions_with_prediction"], 1)
            self.assertEqual(report["project_1"]["human_annotation_rows"], 1)
            self.assertTrue(report["source_predictions_are_not_human_truth"])


if __name__ == "__main__":
    unittest.main()
