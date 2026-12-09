import unittest
from digital_publication_guard import digital_publication_enabled,digital_publication_state

class PublicationGuardTests(unittest.TestCase):
    def test_default_is_research_only(self):
        self.assertFalse(digital_publication_enabled({}))
        for val in ("","true","yes","invalid"):
            self.assertFalse(digital_publication_enabled({"DIGITAL_RESEARCH_ONLY":val}))
    def test_preview_is_never_broker_verified(self):
        for env in ({},{"DIGITAL_RESEARCH_ONLY":"false"}):
            state=digital_publication_state(env)
            self.assertFalse(state["broker_verified"])
            self.assertEqual(state["research_only"],not state["publication_enabled"])
