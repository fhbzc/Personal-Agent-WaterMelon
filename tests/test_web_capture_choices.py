"""WHICH OPTION WAS CHOSEN ON A FORM, AND GOOGLE FORMS READ (the user, 2026-12-08: a form sent with "No" was read as
both its answers, "Yes No", and its "Your response has been recorded" page went unsaid - "记下单选/多选选中的是哪个选项，
只记选项文字，不记你在框里打的字"; "换页、提交之后的新页面，就算你很快切走，也补读一次"; "好的"). Run in node on made-up
pages (tests/web_capture_dom.js). Everything here is made up."""

from __future__ import annotations

import json
import unittest

import support  # noqa: F401

from test_web_capture import HAS_SOURCE, NODE, SOURCES, WEB, read, run_in_node

FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLSharbourVolunteerDayFormXyz012/viewform"
SENT_URL = "https://docs.google.com/forms/d/e/1FAIpQLSharbourVolunteerDayFormXyz012/formResponse"

FORM = """<html><head><title>Harbour Volunteer Day</title></head><body><form><div role="list">
<div role="listitem"><div role="heading">First name <span>*</span></div><input type="text" value="a name typed in"></div>
<div role="listitem"><div role="heading" id="q2">Will you help at the harbour volunteer day? <span>*</span></div>
<div role="radiogroup" aria-labelledby="q2">
<div role="radio" aria-checked="false" aria-label="Yes" data-value="Yes"><span>Yes</span></div>
<div role="radio" aria-checked="true" aria-label="No" data-value="No"><span>No</span></div></div></div>
</div><div role="button"><span>Submit</span></div></form>
<div>Never submit passwords through Google Forms.</div></body></html>"""

SENT = """<html><head><title>Harbour Volunteer Day</title></head><body><div role="main">
<div role="heading">Harbour Volunteer Day</div><div>Your response has been recorded.</div>
<a href="#">Submit another response</a></div></body></html>"""

SURVEY = """<html><head><title>Ferry survey</title></head><body><main><h1>Ferry survey</h1>
<p>The ferry office asks how the crossings could serve the island better, and reads every answer before spring.</p>
<form><fieldset><legend>How often do you take the ferry?</legend>
<label><input type="radio" name="often" value="w">Weekly</label>
<label><input type="radio" name="often" value="m" checked>Monthly</label></fieldset>
<label><input type="checkbox" checked> Send me the timetable</label>
<input type="text" value="words typed in a box"><textarea>a comment being written</textarea></form>
</main></body></html>"""

MAIL_LIST = """<html><head><title>Mail - Inbox</title></head><body><main>
<p>Your inbox, with the mails of this week and the ones you kept from before for later reading.</p>
<div role="listbox"><div role="option" aria-selected="true">Harbour survey dates - Bo Lantern</div>
<div role="option" aria-selected="false">Timetable for March - Ferry Office</div></div>
<table><tr><td><div role="checkbox" aria-checked="true"></div></td><td>Harbour survey dates</td></tr></table>
</main></body></html>"""


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(NODE, "no node here to run the extension's readers in")
class ChoicesTests(unittest.TestCase):

    def test_a_google_form_its_questions_options_and_the_one_chosen_never_a_box(self) -> None:
        said = read(FORM, FORM_URL)
        self.assertEqual((said["adapter"], said["key"]), ("google_forms", "form:1FAIpQLSharbourVolunteerDayFormXyz012"))
        texts = [one["text"] for one in said["parts"]]
        self.assertIn("Question: Will you help at the harbour volunteer day?\nOptions: Yes / No\nChosen: No", texts)
        whole = json.dumps(said)
        self.assertNotIn("a name typed in", whole, "a box is never read")
        self.assertEqual([one for one in texts if one.startswith("Chosen")], [], "said once, by its own reader")

    def test_the_page_after_submit_is_its_same_record_and_says_it_was_recorded(self) -> None:
        said = read(SENT, SENT_URL)
        self.assertEqual((said["adapter"], said["key"]), ("google_forms", "form:1FAIpQLSharbourVolunteerDayFormXyz012"))
        self.assertIn("Your response has been recorded.", [one["text"] for one in said["parts"]])

    def test_another_page_chosen_options_by_their_words_never_what_is_typed(self) -> None:
        said = read(SURVEY, "https://ferry.example.org/survey")
        texts = [one["text"] for one in said["parts"]]
        self.assertIn("Chosen - How often do you take the ferry?: Monthly", texts)
        self.assertIn("Chosen: Send me the timetable", texts)
        self.assertNotIn("Weekly", " ".join(one for one in texts if one.startswith("Chosen")), "only what was chosen")
        whole = json.dumps(said)
        for never in ("words typed in a box", "a comment being written"):
            self.assertNotIn(never, whole, never)

    def test_a_mail_lists_row_selected_is_no_choice(self) -> None:
        said = read(MAIL_LIST, "https://mail.example.org/inbox")
        self.assertEqual([one["text"] for one in said["parts"] if one["text"].startswith("Chosen")], [])

    def test_a_google_doc_is_still_the_documents_reader(self) -> None:
        what = ("[__watermelonCapture.readerFor('docs.google.com', '" + FORM_URL + "').name,"
                " __watermelonCapture.readerFor('docs.google.com',"
                " 'https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit').name]")
        self.assertEqual(run_in_node("capture.js", FORM, FORM_URL, what), ["google_forms", "gdocs"])

    def test_the_page_says_what_it_keeps(self) -> None:
        source = (WEB / "capture.js").read_text(encoding="utf-8")
        self.assertIn("ON A FORM, WHICH OPTION WAS CHOSEN", source)
        self.assertIn("readAsLeft", source)


if __name__ == "__main__":
    unittest.main()
