import unittest
from security_controls import https_origin,supabase_origin,operational_error

class SecurityControlsTests(unittest.TestCase):
    def test_allowed_origin(self):
        self.assertEqual(https_origin("https://api.twelvedata.com:443/",allowed_hosts={"api.twelvedata.com"}),"https://api.twelvedata.com")
    def test_untrusted_origins(self):
        for value in ("http://example.com","https://example.com:81","https://user@example.com","https://example.com/path","https://example.com?q=1","https://example.com#fragment","https://example.com\n"," https://example.com","https://localhost","https://example..com","https://-example.com"):
            with self.subTest(value=value),self.assertRaises(ValueError):
                https_origin(value)
    def test_exact_allowlist(self):
        with self.assertRaises(ValueError):
            https_origin("https://api.twelvedata.com.example.org",allowed_hosts={"api.twelvedata.com"})
    def test_hosted_database_only(self):
        self.assertEqual(supabase_origin("https://abcdefghijklmnopqrst.supabase.co/"),"https://abcdefghijklmnopqrst.supabase.co")
        for value in ("https://fake.supabase.co","https://abcdefghijklmnopqrst.supabase.co.other.org","https://custom.example.org","http://abcdefghijklmnopqrst.supabase.co"):
            with self.assertRaises(ValueError):
                supabase_origin(value)
    def test_errors_never_echo_raw_content(self):
        self.assertEqual(operational_error("DATABASE_STATE_UNAVAILABLE"),"DATABASE_STATE_UNAVAILABLE")
        self.assertEqual(operational_error("password=private"),"OPERATION_UNAVAILABLE")
        self.assertEqual(operational_error(Exception("private")),"OPERATION_UNAVAILABLE")
