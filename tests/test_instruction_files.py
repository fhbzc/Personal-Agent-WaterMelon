"""THE INSTRUCTION TAB TAKES FILES AS THE CHAT DOES (the user, 2026-12-03: "就和chat什么的一样"): what is attached is
read as the Chat reads it and handed to the model with the question - its words, and a picture as a picture - kept
with the question, named in what is given later; and the tab's own send takes the panel's files with it."""
import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class _Models:
    def __init__(self) -> None:
        self.asked = []

    def invoke(self, request, role="primary"):
        self.asked.append(request.messages)
        return SimpleNamespace(text="It is the Calendar button.", tool_calls=[], raw_content=None)


class TheInstructionTakesFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        from personalized_agent.agent.chat_files import ChatFiles
        from personalized_agent.agent.instruction.chat import InstructionChat
        self.folder = Path(tempfile.mkdtemp())
        self.files = ChatFiles(self.folder / "files")
        self.shot = self.files.save("shot.png", PNG)
        self.note = self.files.save("notes.txt", "the second line says hello".encode())
        self.models = _Models()
        self.chat = InstructionChat(self.models, {}, SimpleNamespace(md=lambda: ""), self.folder / "instr")

    def test_words_and_picture_go_to_the_model_and_are_kept(self) -> None:
        self.chat.ask("What is this button?", None, attached=self.files.for_the_model([self.shot["id"], self.note["id"]]))
        content = self.models.asked[-1][-1]["content"]
        self.assertEqual([one["type"] for one in content], ["text", "image"])
        self.assertIn("What is this button?", content[0]["text"])
        self.assertIn("the second line says hello", content[0]["text"])
        self.assertEqual([one["name"] for one in self.chat.history(5)[0]["files"]], ["shot.png", "notes.txt"])
        self.chat.ask("And the other one?", None)
        self.assertIn("(attached then: shot.png, notes.txt)", self.models.asked[-1][0]["content"])

    def test_files_alone_are_a_question(self) -> None:
        said = self.chat.ask("", None, attached=self.files.for_the_model([self.shot["id"]]))
        self.assertIsNone(said.get("error"))
        self.assertEqual(self.chat.ask("", None).get("error"), "say what you want to know")

    def test_the_route_reads_the_attachments(self) -> None:
        routes = (ROOT / "api" / "routes.py").read_text(encoding="utf-8")
        start = routes.index('@route("POST", "/api/instruction/ask")')
        body = routes[start:start + 1500]
        self.assertIn('request.get("attachments")', body)
        self.assertIn("for_the_model(ids)", body)
        self.assertIn("attached=attached", body)

    def test_no_tab_of_its_own_in_the_panel_any_more(self) -> None:
        """The user, 2026-12-06: "去掉面板，保留 ? 按钮和链接" - the route stays; the side panel no longer asks it."""
        page = (ROOT / "api" / "web" / "instruction.js").read_text(encoding="utf-8")
        self.assertNotIn("/api/instruction/ask", page)
        self.assertNotIn("Chat about this", page)
        self.assertIn("function instrHelpHtml", page)
        self.assertIn("data-instr-open", page)
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertNotIn("instrSend", notes)


if __name__ == "__main__":
    unittest.main()
