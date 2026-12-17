import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app as web_app
from analyzer import _fallback_similarity, analyze_resume, find_skills


class AnalyzerTests(unittest.TestCase):
    def test_skill_detection(self):
        text = "Built dashboards using Python, SQL, Pandas and Power BI."
        found = find_skills(text)
        self.assertIn("python", found)
        self.assertIn("sql", found)
        self.assertIn("pandas", found)
        self.assertIn("power bi", found)

    def test_whole_term_matching(self):
        found = find_skills("I enjoy python programming.")
        self.assertIn("python", found)
        self.assertNotIn("java", found)

    def test_analysis_output(self):
        resume = "Python SQL Pandas Excel. Developed data analysis projects in 2025."
        job = "Python SQL Power BI Excel data analysis communication."
        result = analyze_resume(resume, job)
        self.assertGreaterEqual(result["score"], 0)
        self.assertLessEqual(result["score"], 100)
        self.assertIn("python", result["matched_skills"])
        self.assertIn("power bi", result["missing_skills"])
        self.assertIsInstance(result["suggestions"], list)

    def test_fallback_similarity(self):
        score = _fallback_similarity("Python SQL data analysis", "Python SQL machine learning")
        self.assertGreater(score, 0.0)
        self.assertLessEqual(score, 1.0)
        self.assertEqual(_fallback_similarity("", "Python"), 0.0)

    def test_below_80_improvement_points_and_ideas(self):
        resume = "Built dashboards with Python and SQL."
        job = "Looking for Python, SQL, Tableau, Power BI, Machine Learning, and AWS experience."
        result = analyze_resume(resume, job)
        self.assertLess(result["score"], 80)
        self.assertTrue(result["needs_improvement"])
        self.assertGreaterEqual(len(result["improvement_points"]), 3)
        self.assertGreaterEqual(len(result["improvement_ideas"]), 3)
        for item in result["improvement_points"] + result["improvement_ideas"]:
            self.assertIn("title", item)
            self.assertIn("detail", item)
            self.assertTrue(item["title"])
            self.assertTrue(item["detail"])

    def test_80_plus_skips_below_80_guide(self):
        text = (
            "Senior Data Analyst experienced with Python, SQL, Pandas, Power BI, and Machine Learning. "
            "Built analytics pipelines and executive dashboards in 2025 improving reporting speed by 40%."
        )
        result = analyze_resume(text, text)
        self.assertGreaterEqual(result["score"], 80)
        self.assertFalse(result["needs_improvement"])
        self.assertEqual(result["improvement_points"], [])
        self.assertEqual(result["improvement_ideas"], [])


class AppTests(unittest.TestCase):
    def test_vercel_storage_paths(self):
        with mock.patch.dict(os.environ, {"VERCEL": "1"}):
            upload_dir, db_path = web_app.get_storage_paths()
        expected_root = Path(tempfile.gettempdir()) / "ai_resume_analyzer"
        self.assertEqual(upload_dir, expected_root / "uploads")
        self.assertEqual(db_path, expected_root / "resume_analyzer.db")

    def test_routes_and_analyze_post_in_temp_storage(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            orig_upload = web_app.UPLOAD_DIR
            orig_db = web_app.DB_PATH
            try:
                web_app.UPLOAD_DIR = tmp_root / "uploads"
                web_app.DB_PATH = tmp_root / "resume_analyzer.db"
                web_app.init_db()
                client = web_app.app.test_client()

                self.assertEqual(client.get("/").status_code, 200)
                self.assertEqual(client.get("/analyze").status_code, 200)
                self.assertEqual(client.get("/health").get_json(), {"status": "ok"})

                resume_bytes = (
                    b"Vishnu Priya\nData Analyst with Python, SQL, Pandas, Excel, and Power BI.\n"
                    b"Built analytics dashboards and ML models in 2025.\n"
                )
                resp = client.post(
                    "/analyze",
                    data={
                        "resume": (io.BytesIO(resume_bytes), "test_resume.txt"),
                        "role": "Data Analyst",
                        "job_description": "Looking for a Data Analyst skilled in Python, SQL, Tableau, and Machine Learning.",
                    },
                    content_type="multipart/form-data",
                )
                self.assertEqual(resp.status_code, 200)
                self.assertIn(b"Your resume insights", resp.data)
                self.assertIn(b"test_resume.txt", resp.data)
                self.assertIn(b"Ways to improve your resume", resp.data)
                self.assertIn(b"Key points to address", resp.data)
                self.assertIn(b"Ideas to boost your score", resp.data)
                self.assertEqual(list(web_app.UPLOAD_DIR.iterdir()), [])

                # Unicode filename keeps its extension so extraction succeeds.
                resp_unicode = client.post(
                    "/analyze",
                    data={
                        "resume": (io.BytesIO(resume_bytes), "\u7b80\u5386.txt"),
                        "role": "Data Analyst",
                        "job_description": "Python and SQL required.",
                    },
                    content_type="multipart/form-data",
                )
                self.assertEqual(resp_unicode.status_code, 200)
                self.assertIn(b"Your resume insights", resp_unicode.data)

                history_resp = client.get("/history")
                self.assertEqual(history_resp.status_code, 200)
                self.assertIn(b"TXT", history_resp.data)
                self.assertIn(b"Delete", history_resp.data)
                self.assertIn(b"Clear all", history_resp.data)

                export_resp = client.get("/history/export")
                self.assertEqual(export_resp.status_code, 200)
                self.assertIn("text/csv", export_resp.content_type)

                # Delete one entry by ID and verify it is removed while the others remain.
                with web_app.db() as conn:
                    row = conn.execute(
                        "SELECT id FROM analyses WHERE filename = ?", ("test_resume.txt",)
                    ).fetchone()
                delete_resp = client.post(f"/history/{row['id']}/delete", follow_redirects=True)
                self.assertEqual(delete_resp.status_code, 200)
                self.assertIn(b"Analysis entry deleted.", delete_resp.data)
                self.assertNotIn(b"test_resume.txt", delete_resp.data)
                self.assertIn(b"resume.txt", delete_resp.data)

                missing_delete = client.post("/history/999/delete", follow_redirects=True)
                self.assertEqual(missing_delete.status_code, 200)
                self.assertIn(b"Analysis entry was not found.", missing_delete.data)

                clear_resp = client.post("/history/clear", follow_redirects=True)
                self.assertEqual(clear_resp.status_code, 200)
                self.assertIn(b"Analysis history cleared.", clear_resp.data)
                self.assertIn(b"Your history is empty", clear_resp.data)
            finally:
                web_app.UPLOAD_DIR = orig_upload
                web_app.DB_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
