from __future__ import annotations

import json
import random
import re
import string
import unittest
import uuid
from pathlib import Path

from nsit.secrets import CHECK_PATTERNS, ENV_VALUE, REDACTED, Redactor
from tests.support import ALNUM, fake
from tests.test_redactions import TOKEN_SAMPLES

ROOT = Path(__file__).resolve().parents[1]
UPPER, HEX = string.ascii_uppercase + string.digits, "0123456789abcdef"
REDACTOR = Redactor()


def session_id(seed: int) -> str:
    return str(uuid.UUID(int=random.Random(seed).getrandbits(128), version=4))


def url(user: str, password: str, scheme: str = "postgres") -> str:
    return scheme + "://" + user + ":" + password + "@" + "db.internal:5432/app"


def pem(kind: str, end: bool = True) -> str:
    body = "\n".join(fake(64, seed, ALNUM + "+/") for seed in range(3))
    tail = "\n-----END " + kind + "PRIVATE KEY-----" if end else ""
    return "-----BEGIN " + kind + "PRIVATE KEY-----\n" + body + tail


def redacts(text: str, expected: str, *secrets: str):
    return lambda self: self.assertRedacted(text, *secrets, expected=expected)


def keeps(*texts: str):
    return lambda self: self.assertUnchanged(texts)


PASSWORD, AT_PASSWORD, PEM = fake(16, 9), "p@ss" + fake(10, 26), pem("RSA ")
REDACTED_URL = "://" + REDACTED + "@" + "db.internal:5432/app"
CHECK_SAMPLES = {
    "API key": "sk-" + "ant-" + "api03-" + fake(40, 1),
    "GitHub token": "ghp" + "_" + fake(36, 2),
    "GitHub fine-grained token": "github" + "_pat_" + fake(22, 3) + "_" + fake(59, 4),
    "npm token": "npm" + "_" + fake(36, 5),
    "AWS access key": "AKIA" + fake(16, 6, UPPER),
    "Slack token": "xox" + "b-" + fake(12, 7, string.digits) + "-" + fake(24, 8),
    "private key": PEM,
    "password in a URL": url("app", PASSWORD),
    "bearer token": "Bearer " + fake(40, 10),
}
SLACK_HOOK = "https://hooks.slack.com/services/"
STRONG_SAMPLES = {
    "Stripe secret key": "sk" + "_live_" + fake(24, 11),
    "Stripe webhook secret": "whsec" + "_" + fake(32, 12),
    "Google API key": "AIza" + fake(35, 13, ALNUM + "_-"),
    "JWT": "eyJ" + fake(20, 14) + ".eyJ" + fake(40, 15) + "." + fake(43, 16, ALNUM + "_-"),
    "Slack webhook": SLACK_HOOK + "T" + fake(8, 17, UPPER) + "/B" + fake(8, 18, UPPER) + "/" + fake(24, 19),
    **TOKEN_SAMPLES,
}


class RedactTest(unittest.TestCase):
    def assertRedacted(self, text: str, *secrets: str, expected: str = None) -> None:
        out = REDACTOR.redact(text)
        for value in secrets or (text,):
            self.assertNotIn(value, out)
        self.assertIn(REDACTED, out)
        self.assertIsNone(REDACTOR.find_secret(out))
        self.assertEqual(expected or out, out)

    def assertUnchanged(self, texts) -> None:
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(text, REDACTOR.redact(text))
                self.assertIsNone(REDACTOR.find_secret(text))

    test_bearer_token_keeps_the_word_bearer = redacts("send " + CHECK_SAMPLES["bearer token"], "send Bearer " + REDACTED)
    test_url_credentials_keep_only_the_scheme = redacts(
        "DB at " + url("app", PASSWORD), "DB at postgres" + REDACTED_URL, PASSWORD)
    test_url_password_with_at_sign_is_fully_redacted = redacts(
        url("app", AT_PASSWORD), "postgres" + REDACTED_URL, AT_PASSWORD, AT_PASSWORD[2:])
    test_url_with_empty_user_is_redacted = redacts(url("", PASSWORD, "redis"), "redis" + REDACTED_URL, PASSWORD)
    test_urls_without_passwords_are_unchanged = keeps(
        "https://example.com:8080/health", "git@github.com:acme/shop.git", "ssh://git@github.com/acme/shop.git")
    test_pem_block_is_removed_whole = redacts(
        "before\n" + PEM + "\nafter", "before\n" + REDACTED + "\nafter", *PEM.splitlines()[1:])
    test_google_api_key_is_redacted = redacts("maps " + STRONG_SAMPLES["Google API key"], "maps " + REDACTED)
    test_slack_webhook_path_is_redacted = redacts("post " + STRONG_SAMPLES["Slack webhook"], "post " + SLACK_HOOK + REDACTED)
    test_jwt_is_redacted = redacts("jwt=" + STRONG_SAMPLES["JWT"] + "; path=/", "jwt=" + REDACTED + "; path=/")
    test_authorization_variables_and_prose_are_kept = keeps(
        "-H 'Authorization: Bearer $API_TOKEN'", "Authorization: required for admin routes")
    test_flags_that_only_name_a_secret_are_kept = keeps(
        "docker login --password-stdin registry.example.com", "gh auth login --with-token",
        "vault read --token-file ./ci/vault-path", "curl --auth-type oauth https://api.example.com")
    test_booleans_placeholders_and_variables_are_kept = keeps(
        "AUTH_ENABLED=true", "NPM_TOKEN=${{ secrets.NPM_TOKEN }}", "GITHUB_TOKEN=$GITHUB_TOKEN",
        'password: "<your password>"', "DB_PASSWORD=" + REDACTED)
    test_uuids_are_kept = keeps(*[session_id(seed) for seed in range(50)])
    test_names_built_from_words_are_kept = keeps(
        "test_user_can_reset_password_with_valid_token_1", "getUserAuthenticationTokenForV2Api",
        "release-2026-12-05-hotfix-for-login-redirect", "src-components-checkout-payment-form-and-cart-items-3f2a9c1e",
        "e2e-tests-should-run-against-staging-env-v2", "CheckoutPaymentFormSubmissionHandler2Test")
    test_low_variety_tokens_are_kept = keeps("a1" * 20, "0" * 40, "ab12" * 10)
    test_ordinary_rules_are_unchanged = keeps(
        "Use pnpm, not npm: npm breaks the lockfile.", "Leave src/pages/checkout/ alone until redesign is merged.",
        "Never commit secrets: keep them in the vault and load them at runtime.", "Tokens: rotate them monthly",
        "Rotate API tokens every 90 days; the token TTL is 3600 seconds.", "Authorization is checked in middleware.",
        "Password reset emails go through the mail queue, not the web request.", "Keep PRs under 400 lines.",
        "The session token lives in an httpOnly cookie; never read it from JS.", "Tag releases as v2.3.1.",
        "Use bearer auth for the public API.", "Mia (design lead) agreed on this on 2026-12-05 in the planning call.")
    test_paths_and_globs_are_unchanged = keeps(
        "src/pages/checkout/**", "apps/web/src/**/*.tsx", ".github/workflows/*.yml", "packages/*/package.json",
        "docs/adr/0007-use-postgres.md", "src/auth/token-refresh.ts", "config/secrets.example.yml", "tests/**/test_*.py")
    test_commands_are_unchanged = keeps(
        "git push --force-with-lease origin main", "pnpm install --frozen-lockfile", "npm run test -- --grep checkout",
        "curl -H 'Authorization: Bearer $API_TOKEN' https://api.example.com/v1/orders", "export NODE_ENV=production",
        "kubectl get secrets -n payments", "php artisan migrate --force", "psql -h localhost -U app -d app")
    test_branch_names_are_unchanged = keeps(
        "main", "feature/checkout-redesign", "fix/JIRA-1234-login-redirect", "release/2026.12", "hotfix/token-refresh-race",
        "dependabot/npm_and_yarn/axios-1.7.9", "renovate/major-react-monorepo")
    test_iso_dates_and_short_words_are_unchanged = keeps(
        "2026-12-05", "2026-12-05T10:15:00Z", "until 2026-12-31", "ok", "R1", "the user", "v2.0")

    def test_check_patterns_mirror_the_check_script_case_sensitively(self):
        script = (ROOT / "check").read_text(encoding="utf-8")
        ere = re.search(r"grep -IlE \\\s*'([^']*)'", script).group(1).replace("[:space:]", r"\s")
        self.assertEqual(re.split(r"\|(?![^()]*\))", ere), [pattern.pattern for pattern in CHECK_PATTERNS.values()])
        self.assertFalse(any(pattern.flags & re.IGNORECASE for pattern in CHECK_PATTERNS.values()))
        self.assertIsNone(CHECK_PATTERNS["bearer token"].search("BEARER " + fake(40, 10)))

    def test_every_check_pattern_is_redacted(self):
        for name, sample in CHECK_SAMPLES.items():
            with self.subTest(name):
                self.assertIsNotNone(CHECK_PATTERNS[name].search(sample))
                self.assertRedacted("keep this out: " + sample, sample)

    def test_key_token_and_stripe_prefixes_are_redacted_whole(self):
        prefixes = ["sk-" + "ant-", "sk-" + "proj-", "sk-"] + [name + "_" for name in ("ghp", "gho", "ghs", "ghu", "ghr")]
        prefixes += ["sk" + "_live_", "rk" + "_test_", "pk" + "_live_", "whsec" + "_"]
        for seed, prefix in enumerate(prefixes):
            self.assertRedacted("use " + prefix + fake(36, 20 + seed) + " now", expected="use " + REDACTED + " now")

    def test_other_and_unterminated_private_keys_are_removed(self):
        pgp = pem("PGP ").replace("PRIVATE KEY-----", "PRIVATE KEY BLOCK-----")
        for block in (pem("OPENSSH "), pem("EC "), pem("", end=False), pgp):
            self.assertRedacted("key:\n" + block, *block.splitlines()[1:])

    def test_authorization_headers_are_redacted(self):
        short = fake(12, 35)
        for header in ("Authorization: Basic ", "Authorization: Token ", "authorization: bearer ", "Proxy-Authorization: "):
            self.assertRedacted("-H '" + header + short + "7'", short, expected="-H '" + header + REDACTED + "'")

    def test_env_assignments_and_cli_flags_are_redacted(self):
        value = fake(20, 40)
        for line in ("export API_TOKEN=", "DB_PASSWORD=", "spring.datasource.password = ", "--client-secret="):
            self.assertRedacted(line + value, value, expected=line + REDACTED)
        self.assertRedacted('export API_TOKEN="' + value + ' x"', value, expected='export API_TOKEN="' + REDACTED + '"')
        for flag in ("--password=", "--token ", "--db-password ", "-api-key "):
            expected = "deploy " + flag + REDACTED + " --env prod"
            self.assertRedacted("deploy " + flag + value + " --env prod", value, expected=expected)
        self.assertRedacted('login --password "' + value + ' x"', value, expected='login --password "' + REDACTED + '"')

    def test_yaml_pairs_are_redacted(self):
        value = fake(14, 41)
        for line, expected in (("password: " + value, "password: " + REDACTED),
                               ("  client_secret: '" + value + "'", "  client_secret: '" + REDACTED + "'"),
                               ("- api_key: " + value + "  # staging", "- api_key: " + REDACTED + "  # staging")):
            self.assertRedacted("db:\n" + line + "\nuser: app", value, expected="db:\n" + expected + "\nuser: app")

    def test_json_pairs_are_redacted(self):
        data = {"user": "mia", "password": fake(12, 42), "accessToken": fake(30, 43), "pin_salt": 48213977}
        expected = '{"user": "mia", "password": "R", "accessToken": "R", "pin_salt": R}'.replace("R", REDACTED)
        self.assertRedacted(json.dumps(data), data["password"], data["accessToken"], "48213977", expected=expected)

    def test_password_said_in_a_sentence_is_redacted(self):
        value = "Tr0ub4dor&" + fake(4, 45)
        for said in ("the staging password is ", "API key: ", "use the token ", "the secret was "):
            self.assertRedacted(said + value + ".", value, expected=said + REDACTED + ".")

    def test_long_random_and_hex_tokens_are_redacted(self):
        lower = string.ascii_lowercase + string.digits
        for value in (fake(40, 50), fake(43, 51, ALNUM + "-_"), fake(32, 52, lower), fake(40, 53, HEX)):
            self.assertRedacted("use " + value + " for staging", value, expected="use " + REDACTED + " for staging")


class FindSecretTest(unittest.TestCase):
    def test_names_the_kind_never_the_value_and_skips_publishable_keys(self):
        for name, sample in list(CHECK_SAMPLES.items()) + list(STRONG_SAMPLES.items()):
            with self.subTest(name):
                self.assertEqual(name, REDACTOR.find_secret("x " + sample + " y"))
        self.assertIsNone(REDACTOR.find_secret("pk" + "_live_" + fake(24, 95)))

    def test_detects_env_values_also_json_escaped_but_not_inside_the_marker(self):
        value = 'Zx"' + fake(8, 96) + "\\9"
        redactor = Redactor([value, "red", "acted"])
        self.assertEqual(ENV_VALUE, redactor.find_secret("use " + value))
        self.assertEqual(ENV_VALUE, redactor.find_secret(json.dumps({"rule": "use " + value}, ensure_ascii=False)))
        self.assertIsNone(redactor.find_secret("kept: " + REDACTED))
        self.assertEqual(REDACTED + " and " + REDACTED, redactor.redact("red and " + REDACTED))
        self.assertEqual(ENV_VALUE, redactor.find_secret("red " + REDACTED))

    def test_env_values_match_in_any_letter_case_but_the_marker_never_does(self):
        word, mixed = "mari" + "gold", "Zx9" + "Qw8rT"
        redactor = Redactor([word, mixed])
        for said in (word.capitalize() + " is the staging login", "the staging login is " + word.upper(),
                     "try " + mixed.lower() + " or " + mixed.upper()):
            self.assertEqual(ENV_VALUE, redactor.find_secret(said))
            self.assertNotIn(word, redactor.redact(said).lower())
            self.assertNotIn(mixed.lower(), redactor.redact(said).lower())
        marked = "kept: " + REDACTED.upper() + " and " + REDACTED.title()
        self.assertIsNone(redactor.find_secret(marked))
        self.assertEqual(marked, redactor.redact(marked))
        self.assertIsNone(Redactor([REDACTED.upper()]).find_secret(marked))

    def test_an_all_digit_env_value_matches_only_as_a_whole_number(self):
        redactor = Redactor(["123"])
        text = "port 123, room 123-45 and id123; not 90123, 1234 or 0.1235"
        self.assertEqual("port R, room R-45 and idR; not 90123, 1234 or 0.1235".replace("R", REDACTED), redactor.redact(text))
        self.assertIsNone(redactor.find_secret("session 7c9e6679-7425-40de-944b-e07fc1f90123 on 2026-12-05T10:15:00Z"))

    def test_a_whole_word_value_next_to_the_marker_is_left_alone(self):
        redactor = Redactor(["mari" + "gold", "4831"])
        once = redactor.redact("Marigold4831 and 4831marigold")
        self.assertEqual("Marigold{0} and {0}marigold".format(REDACTED), once)
        self.assertEqual(once, redactor.redact(once))
        self.assertIsNone(redactor.find_secret(once))

    def test_find_secret_in_reads_values_not_field_names(self):
        redactor = Redactor(["session"])
        self.assertIsNone(redactor.find_secret_in({"session": "s1", "items": [{"rule": "Use pnpm"}]}))
        self.assertEqual(ENV_VALUE, redactor.find_secret_in({"rule": ["kept for the whole session"]}))
        self.assertIsNone(redactor.find_pattern("kept for the whole session"))
        self.assertEqual("GitHub token", redactor.find_secret_in(("x", {"why": CHECK_SAMPLES["GitHub token"]})))

    def test_ignores_uuids_and_generic_tokens(self):
        text = "session " + session_id(97) + " token " + fake(40, 98)
        self.assertIsNone(REDACTOR.find_secret(text))
        self.assertEqual("session " + session_id(97) + " token " + REDACTED, REDACTOR.redact(text))

    def test_accepts_redacted_output_and_redacting_twice_changes_nothing(self):
        for sample in list(CHECK_SAMPLES.values()) + list(STRONG_SAMPLES.values()):
            once = REDACTOR.redact("x " + sample)
            self.assertIsNotNone(REDACTOR.find_secret(sample))
            self.assertIsNone(REDACTOR.find_secret(once))
            self.assertEqual(once, REDACTOR.redact(once))

    def test_a_value_uncovered_by_another_redaction_is_redacted_too(self):
        first, second = "Tr0ub4dor&" + fake(4, 45), "S3cret" + "Pw9"
        text = "mysql (the token is " + first + ") -p" + second + " app"
        self.assertEqual("mysql (the token is {0}) -p{0} app".format(REDACTED), REDACTOR.redact(text))


class RedactDataTest(unittest.TestCase):
    def test_redacts_nested_dicts_lists_and_tuples(self):
        token, key, flag = CHECK_SAMPLES["GitHub token"], CHECK_SAMPLES["API key"], "deploy --token "
        data = {"rule": "Use " + token, "applies_to": {"paths": ["src/**"], "commands": [flag + fake(16, 99)]},
                "times_said": 2, "until": None, "pair": ("keep", key), "history": [{"event": "created"}]}
        result = REDACTOR.redact_data(data)
        self.assertEqual({"rule": "Use " + REDACTED, "applies_to": {"paths": ["src/**"], "commands": [flag + REDACTED]},
                          "times_said": 2, "until": None, "pair": ("keep", REDACTED), "history": [{"event": "created"}]},
                         result)
        self.assertEqual("Use " + token, data["rule"])
        self.assertIsNot(data["applies_to"], result["applies_to"])

    def test_keeps_ids_dates_and_session_ids(self):
        item = {"id": "R12", "session": session_id(100), "recorded": "2026-12-05T10:15:00Z", "when": "2026-12-05",
                "topic": "src-pages-checkout", "lives_in": ".claude/rules/never-say-it-twice/src-pages-checkout.md"}
        self.assertEqual(item, REDACTOR.redact_data(item))


if __name__ == "__main__":
    unittest.main()
