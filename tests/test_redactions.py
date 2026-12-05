from __future__ import annotations

import base64
import string
import unittest

from nsit.secrets import CHECK_PATTERNS, REDACTED, Redactor
from tests.support import ALNUM, fake

REDACTOR = Redactor()
BASE64, HEX, UPPER = ALNUM + "+/", "0123456789abcdef", string.ascii_uppercase + string.digits
URL_SAFE = ALNUM + "_-"


def basic(seed: int) -> str:
    return "Basic " + base64.b64encode(("ci:" + fake(10, seed)).encode("ascii")).decode("ascii")


def discord(seed: int, digits: int = 18) -> str:
    user_id = base64.b64encode(fake(digits, seed, string.digits).encode("ascii")).decode("ascii").rstrip("=")
    return user_id + "." + fake(6, seed + 1, URL_SAFE) + "." + fake(27, seed + 2, URL_SAFE)


TOKEN_SAMPLES = {
    "GitLab token": "gl" + "pat-" + fake(20, 30, URL_SAFE),
    "Azure AD client secret": fake(3, 31) + "8Q" + "~" + fake(34, 32, URL_SAFE + ".~"),
    "Discord bot token": discord(33),
    "AWS temporary key": "AS" + "IA" + fake(16, 36, UPPER),
    "Basic credential": basic(37),
}


class RedactionTestCase(unittest.TestCase):
    def assertRedactsEach(self, templates, value):
        for template in templates:
            with self.subTest(template=template):
                self.assertEqual(template.format(REDACTED), REDACTOR.redact(template.format(value)))

    def assertKeepsEach(self, texts):
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(text, REDACTOR.redact(text))
                self.assertIsNone(REDACTOR.find_secret(text))


class TokenFormatTest(RedactionTestCase):
    def test_tokens_that_check_does_not_know_are_redacted_whole(self):
        gitlab = ("rt", "dt", "ptt", "ft", "cbt", "soat")
        tokens = [TOKEN_SAMPLES[name] for name in ("GitLab token", "Azure AD client secret", "Discord bot token")]
        tokens += ["gl" + prefix + "-" + fake(24, 40 + seed, URL_SAFE) for seed, prefix in enumerate(gitlab)]
        tokens += [prefix + "A" + fake(16, 50 + seed, UPPER) for seed, prefix in enumerate(("ASI", "ABI", "ACC"))]
        tokens += [discord(60, digits=17), discord(63, digits=19)]
        for token in tokens:
            self.assertRedactsEach(("use {} in CI", "{} was used from a laptop once", "rotate {}, it leaked"), token)

    def test_a_bare_basic_credential_keeps_only_the_word(self):
        for sample in (basic(70), "b" + basic(71)[1:]):
            redacted = REDACTOR.redact("send " + sample + " to the proxy")
            self.assertEqual("send " + sample[:6] + REDACTED + " to the proxy", redacted)
        self.assertKeepsEach((
            "Basic authentication is not allowed for the public API.", "Use Basic Authentication for the health check.",
            "basic troubleshooting steps live in docs/runbook.md", "Basic auth only over TLS.",
        ))

    def test_the_new_formats_are_not_seen_in_ordinary_names(self):
        self.assertKeepsEach((
            "NotificationHandlerService.config.someVeryLongPropertyNameForTesting", "glossary-of-terms-for-new-engineers",
            "EURASIA-2026-ROADMAP", "Q~ is not a valid shell glob", "src/Module/Notification/Handlers.kt",
        ))


class CheckPatternTest(RedactionTestCase):
    def test_kebab_case_names_with_sk_inside_are_redacted_as_check_would_flag_them(self):
        names = ("until branch task" + "-1234-checkout-validation is merged", "Run the risk" + "-assessment-checklist-v2.",
                 "src/reports/disk" + "-usage-report-generator.ts", "x" + "sk-" + "ant-" + fake(40, 3))
        for text in names:
            with self.subTest(text=text):
                self.assertEqual("API key", REDACTOR.find_secret(text))
                self.assertIn(REDACTED, REDACTOR.redact(text))
                self.assertIsNone(REDACTOR.find_secret(REDACTOR.redact(text)))
        self.assertEqual("until branch ta" + REDACTED + " is merged", REDACTOR.redact(names[0]))

    def test_redacted_text_never_matches_a_check_pattern(self):
        password, key = fake(12, 80), "sk-" + fake(30, 81)
        texts = (
            "clone https" + "://$GIT_USER:$GIT_TOKEN@git.example.com/app.git", "db at " + "mysql" + "://root:" + key + "@db/x",
            "send bearer " + "authentication-for-the-public-api", "Bearer " + key, "A" + "KIA" + fake(16, 82, UPPER) + "X",
            "see " + "https" + "://bob:" + password + "@host and gh" + "p_" + fake(36, 83) + "." + "np" + "m_" + fake(36, 84),
            "xox" + "b-" + fake(12, 85, string.digits) + " in -----BEGIN " + "PRIVATE KEY----- " + fake(40, 86),
        )
        for text in texts:
            with self.subTest(text=text):
                redacted = REDACTOR.redact(text)
                self.assertTrue(any(pattern.search(text) for pattern in CHECK_PATTERNS.values()))
                self.assertEqual([], [name for name, pattern in CHECK_PATTERNS.items() if pattern.search(redacted)])


class LongTokenTest(RedactionTestCase):
    def test_no_piece_of_a_base64_key_with_slashes_survives(self):
        for seed in range(300):
            key = fake(40, seed, BASE64) if seed % 2 else fake(86, seed, BASE64) + "=="
            redacted = REDACTOR.redact("the aws secret key is " + key)
            self.assertEqual([], [part for part in key.split("/") if len(part) >= 8 and part in redacted], key)

    def test_only_the_random_part_of_a_path_is_redacted(self):
        sha = fake(40, 7, HEX)
        self.assertEqual("github.com/acme/shop/blob/" + REDACTED + "/src/app.ts",
                         REDACTOR.redact("github.com/acme/shop/blob/" + sha + "/src/app.ts"))

    def test_paths_made_of_words_are_kept(self):
        self.assertKeepsEach((
            "src/components/CheckoutForm/PaymentButton/index", "app/Http/Controllers/Api/V2/OrderController",
            "packages/ui-kit/src/v2Components/buttonGroup", "src/main/java/com/example/demo/DemoApplication",
            "features/onboarding/steps/StepThreeWizardV2", "github.com/acme-corp/web-frontend-monorepo/pulls",
        ))

    def test_hex_right_after_a_digest_name_is_kept(self):
        self.assertKeepsEach((
            "python:3.12-slim@sha256:" + fake(64, 8, HEX), "sha1:" + fake(40, 9, HEX), "image sha512:" + fake(128, 10, HEX),
        ))
        self.assertRedactsEach(("sha256:{}", "digest {}"), fake(43, 11))
        self.assertRedactsEach(("commit {} broke it",), fake(40, 12, HEX))


if __name__ == "__main__":
    unittest.main()
