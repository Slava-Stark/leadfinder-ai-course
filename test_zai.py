import os
import tempfile
import unittest
from unittest.mock import patch
import httpx
from fastapi import HTTPException
from assistant_ai import Question


def reply(status=200):
    return httpx.Response(status, request=httpx.Request("POST", "https://api.z.ai"),
                          json={"choices":[{"message":{"content":"OK"}}]})


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Isolate tests from the running app's database and credentials.
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        old = os.getcwd()
        os.chdir(cls.temp.name)
        cls.addClassCleanup(os.chdir, old)
        with patch.dict(os.environ, DATABASE_URL="", DEMO_CODE="", RENDER=""):
            import app
            cls.app = app

    def setUp(self):
        env = patch.dict(os.environ, ZAI_API_KEY="test", AI_MAX_REQUESTS_PER_DAY="30",
                         RENDER="", DEMO_CODE="", AI_TEXT_MODEL="paid")
        env.start()
        self.addCleanup(env.stop)
        mock = patch("assistant_ai.httpx.post", return_value=reply())
        self.post = mock.start()
        self.addCleanup(mock.stop)
        self.q = Question(messages=[{"role":"user","content":"Вопрос"}])
        self.assertFalse(self.app.DB)
        self.assertTrue(os.path.samefile(os.getcwd(), self.temp.name))
        with self.app.db() as sql:
            sql("DELETE FROM lf_quota")

    def test_chat(self):
        self.assertEqual(self.app.chat(self.q)["model"], "glm-4.7-flash")
        args, kwargs = self.post.call_args
        self.assertEqual(args[0], "https://api.z.ai/api/paas/v4/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test")
        self.assertNotIn("provider", kwargs["json"])

    def test_image(self):
        self.q.image = "data:image/png;base64,iVBORw0KGgo="
        self.assertEqual(self.app.chat(self.q)["model"], "glm-4.6v-flash")
        parts = self.post.call_args.kwargs["json"]["messages"][-1]["content"]
        self.assertEqual(parts[0]["image_url"]["url"], self.q.image)
        self.post.return_value = reply(503)
        with self.assertRaises(HTTPException):
            self.app.chat(self.q)
        self.assertEqual(self.post.call_count, 2)

    def test_fallback(self):
        self.post.side_effect = [reply(503), reply()]
        self.assertEqual(self.app.chat(self.q)["model"], "glm-4.5-flash")
        with self.app.db() as sql:
            self.assertEqual(sql("SELECT used FROM lf_quota").fetchone()[0], 2)

    def test_overload(self):
        overloaded = httpx.Response(429, json={"error":{"code":"1305"}})
        self.post.side_effect = [overloaded, reply()]
        with patch("assistant_ai.time.sleep") as pause:
            self.assertEqual(self.app.chat(self.q)["model"], "glm-4.5-flash")
            pause.assert_called_once_with(3)

    def test_exhausted(self):
        os.environ["AI_MAX_REQUESTS_PER_DAY"] = "1"
        self.post.return_value = reply(502)
        with self.assertRaises(HTTPException) as e:
            self.app.chat(self.q)
        self.assertEqual(e.exception.status_code, 429)
        self.post.assert_called_once()

    def test_no_retry(self):
        for code in (401,403,429):
            self.post.return_value = reply(code)
            with self.assertRaises(HTTPException):
                self.app.chat(self.q)
        self.assertEqual(self.post.call_count,3)

    def test_busy(self):
        with self.app.chatlock, self.assertRaises(HTTPException) as e:
            self.app.chat(self.q)
        self.assertEqual(e.exception.status_code,429)
        self.post.assert_not_called()

    def test_local(self):
        os.environ["ZAI_API_KEY"] = ""
        self.assertEqual(self.app.config()[0], "Ollama")
        os.environ["DEMO_CODE"] = "demo"
        self.assertEqual(self.app.config()[0], "Отключён")
