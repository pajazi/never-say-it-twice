from __future__ import annotations

import unittest
from pathlib import Path

from nsit.secrets import REDACTED, Redactor, load_env_values
from tests.support import fake, secret, temp_root

WORD = "sword" + "fish"
GENERATED, OTHER = "Hq4" + "zNw8" + "rTy2" + "LmK6", "Wd5" + "pQr7" + "sVx1" + "Bn3J"
ORDINARY = """
DATABASE_URL={0}://app:app@mydb.c9akciq32.eu-west-1.rds.example.com:5432/shop?sslmode=require&schema=public_v2
MONGO_URL=mongodb+srv://cluster0.ab1cd2e.example.net/prod?retryWrites=true&authSource=admin&authMechanism=SCRAM-SHA-256
ALLOWED_HOSTS=localhost,app.example.com,api-2.example.com,db-7.internal
CORS_ORIGINS=https://app.example.com,https://admin.example.com:8443
KAFKA_BROKERS=kafka-1.internal:9092,kafka-2.internal:9092
ADMIN_EMAILS=ana+ops@example.com,marko.petrovic@example.com
FEATURES=new-checkout,dark-mode,beta_search_v2
LOCALES=en-US,de-DE,sr-Latn-RS
IMAGE=registry.example.com/shop/api:v1.2.3
AUTH_PROVIDERS=github,google,microsoft
JSON_FLAGS={{"checkout":"enabled","theme":"dark","region":"eu-west-1","token_type":"bearer"}}
PATHS=/var/lib/shop/uploads,/var/log/shop,./storage/app-data
SORT=primary_key=id;sort_key=created_at
# Rotate the keys every 90 days, see https://wiki.example.com/ops/rotation-2026 for the steps.
MAIL_FROM="Shop Support <support@example.com>"
UUID_NAMESPACE=6ba7b810-9dad-11d1-80b4-00c04fd430c8
DEPLOY=--as $K8S_USER_1A2B3C4D --id ${{RUN_ID_9Z8Y7X6W5V}} --key $(vault read kv/1a2B3c4D5e6F)
""".format("postgres")


class EnvValueTest(unittest.TestCase):
    def project(self, files: dict) -> Path:
        root = temp_root(self)
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        return root

    def test_values_come_from_env_files_up_to_three_levels_down(self):
        a, b, c, d = secret(60), secret(61), secret(62), secret(63)
        root = self.project({".env": "API_TOKEN=" + a, "a/.env.local": "STRIPE_KEY=" + b, "a/b/c/app.env": "SIGNING_KEY=" + c,
                             "a/b/c/d/.env": "D_TOKEN=" + d, "notes.txt": "OTHER_TOKEN=" + d, ".envrc": "X_TOKEN=" + d})
        self.assertEqual(sorted([a, b, c]), sorted(load_env_values(root)))

    def test_a_double_quoted_value_is_also_known_without_its_backslash_escapes(self):
        dollar, quote, slash = "pa" + "$$" + fake(6, 81), "pa" + '"' + fake(7, 82), "pa" + "\\" + fake(8, 83)
        lines = ['DB_PASSWORD="' + dollar.replace("$", "\\$") + '"', 'API_PASSWORD="' + quote.replace('"', '\\"') + '"',
                 'SMTP_PASSWORD="' + slash.replace("\\", "\\\\") + '"', "RAW_PASSWORD='" + "x\\$" + fake(6, 84) + "'"]
        known = load_env_values(self.project({".env": "\n".join(lines)}))
        for value in (dollar, quote, slash):
            self.assertIn(value, known)
        self.assertEqual(len(known), 7)
        redactor = Redactor(known)
        self.assertEqual(redactor.redact("log in with " + dollar + " or " + slash), "log in with {0} or {0}".format(REDACTED))

    def test_quotes_export_and_inline_comments(self):
        values = [secret(seed) for seed in range(65, 71)] + ["two words " + fake(6, 71)]
        lines = ["export API_TOKEN=" + values[0], 'DB_PASSWORD="' + values[1] + '"', "MAILER_DSN=" + values[3] + " # wiki",
                 "SESSION_SECRET='" + values[2] + "' # monthly", "# OLD_API_KEY=" + values[4], "JWT_SECRET=`" + values[5] + "`",
                 'GREETING="' + values[6] + '"']
        root = self.project({".env": "\n".join(lines + ["not an assignment"]) + "\n"})
        self.assertEqual(sorted(values), sorted(load_env_values(root)))

    def test_skipped_dirs_and_missing_projects_give_nothing(self):
        skipped = (".git", "node_modules", "vendor", "dist", "build", ".venv", "venv", "__pycache__", ".claude", ".next",
                   "target", "packages/web/node_modules")
        root = self.project({name + "/.env": "API_TOKEN=" + secret(80 + seed) for seed, name in enumerate(skipped)})
        self.assertEqual([], load_env_values(root))
        self.assertEqual([], load_env_values(root / "missing"))

    def test_trivial_values_are_kept_in_the_text(self):
        lines = ("NODE_ENV=development", "PORT=3000", "DEBUG=true", "DB_HOST=localhost", "APP_URL=http://localhost:3000",
                 "APP_NAME=Laravel", "LOG_LEVEL=warning", "REDIS_PASSWORD=null", 'VITE_APP_NAME="${APP_NAME}"', "EMPTY_TOKEN=")
        root = self.project({".env": "\n".join(lines)})
        self.assertEqual([], load_env_values(root))
        text = "Run Laravel in development on http://localhost:3000 with DEBUG=true."
        self.assertEqual(text, Redactor.for_project(root).redact(text))

    def test_dev_defaults_are_not_loaded(self):
        lines = ("DB_PASSWORD=password", "POSTGRES_PASSWORD=postgres", "JWT_SECRET=your-secret-key-here", "MYSQL_PASSWORD=app",
                 "MYSQL_ROOT_PASSWORD=root", "SECRET_KEY=changeme", "SHOP_DB_PASSWORD=shop", 'NEXTAUTH_SECRET="secret"',
                 "API_TOKEN=xxx-your-token", "DATABASE_URL=" + "postgres" + "://postgres:postgres@db:5432/postgres")
        root = self.project({".env.example": "\n".join(lines) + "\nADMIN_PASSWORD=password123\n"})
        self.assertEqual(["postgres" + "://postgres:postgres@db:5432/postgres", "password123"], load_env_values(root))
        text = "Never log the password field; use postgres 16 and keep the app secret out of the root user's shell."
        self.assertEqual(text, Redactor.for_project(root).redact(text))

    def test_short_values_need_a_secret_name(self):
        root = self.project({".env": "DB_PASSWORD=x9z\nAPI_KEY=ab\nCOLOR=abc12\nREGION=eu-west-1\nAUTHOR=Mia\n"})
        self.assertEqual(["eu-west-1", "x9z"], load_env_values(root))

    def test_size_and_file_limits(self):
        early, late = secret(90), secret(91)
        text = "EARLY_TOKEN=" + early + "\n" + ("# " + "x" * 98 + "\n") * 2700 + "LATE_TOKEN=" + late + "\n"
        self.assertEqual([early], load_env_values(self.project({".env": text})))
        root = self.project({"d{:02d}/.env".format(seed): "API_TOKEN=" + secret(100 + seed) for seed in range(55)})
        self.assertEqual(50, len(load_env_values(root)))

    def test_for_project_redacts_env_values_longest_first(self):
        short = secret(92)
        longer = short + fake(6, 93)
        redactor = Redactor.for_project(self.project({"config/.env.production": "HOST_ID=" + short + "\nTAG=" + longer}))
        self.assertEqual("a " + REDACTED + " b " + REDACTED, redactor.redact("a " + longer + " b " + short))

    def test_pass_pw_pin_and_a_final_key_are_secret_names(self):
        sun, sesame = "Sun" + "shine", "open" + "sesame"
        lines = ("DB_PASS=" + sun, "MASTER_KEY=" + sesame, "SMTP_PW=abc", "PIN=4831", "REDIS_KEY_PREFIX=app",
                 "BYPASS_CACHE=enabled", "MONKEY=bananas")
        root = self.project({".env": "\n".join(lines) + "\n"})
        self.assertEqual(["opensesame", "Sunshine", "4831", "abc"], load_env_values(root))

    def test_names_that_end_in_pass_passcode_or_pwd_are_secret_names(self):
        values = ["Sword" + "fish", "Mari" + "gold", "Night" + "jar", "Tanger" + "ine", "Cobble" + "stone"]
        keys = ("DBPASS", "ADMINPASS", "SMTP_PASSCODE", "KEYSTORE_STOREPASS", "ROOTPWD")
        lines = [key + "=" + value for key, value in zip(keys, values)] + ["BYPASS=Lantern", "CACHE_BYPASS=Harbour"]
        self.assertEqual(sorted(values), sorted(load_env_values(self.project({".env": "\n".join(lines) + "\n"}))))

    def test_a_setting_about_a_secret_is_not_a_secret_name(self):
        lines = ("TOKEN_TTL=3600", "AUTH_PROVIDER=github", "AUTH_DRIVER=session", "PASSWORD_MIN_LENGTH=128", "AUTH_TYPE=jwt",
                 "ACCESS_KEY_ID=Lantern", "AUTH_SALT=Harbour")
        self.assertEqual(["Harbour", "Lantern"], load_env_values(self.project({".env": "\n".join(lines) + "\n"})))

    def test_a_byte_order_mark_hides_nothing(self):
        value = secret(94)
        root = self.project({".env": "﻿API_TOKEN=" + value + "\n"})
        self.assertEqual([value], load_env_values(root))

    def test_short_plain_words_are_redacted_only_as_whole_words_in_any_case(self):
        redactor = Redactor.for_project(self.project({".env": "DB_PASSWORD=dev\nADMIN_PASSWORD=marigold\n"}))
        text = "Start the dev server for Marigold pages; development stays on the MARIGOLD laptop, not on marigolds."
        expected = "Start the {0} server for {0} pages; development stays on the {0} laptop, not on marigolds.".format(REDACTED)
        self.assertEqual(expected, redactor.redact(text))

    def test_a_password_inside_a_url_or_connection_string_is_a_value_of_its_own(self):
        url_pw, at_pw, redis_pw, ado_pw, query_pw = (fake(12, seed) for seed in range(110, 115))
        lines = ("DATABASE_URL=" + "postgres" + "://app:" + url_pw + "@db.internal:5432/app",
                 "MONGO_URL=" + "mongodb" + "://admin:p%40ss" + at_pw + "@cluster0.example.net/prod",
                 "REDIS_URL=" + "redis" + "://:" + redis_pw + "@cache.internal:6379/0",
                 'ConnectionStrings__Default="Server=db;Database=app;User Id=sa;Password=' + ado_pw + ';"',
                 "JDBC_URL=jdbc:mysql://db/app?user=app&password=" + query_pw,
                 "QUEUE_URL=" + "amqp" + "://shopqueue:shopqueue@mq/vhost", "CACHE_URL=" + "redis" + "://:secret@cache/1")
        loaded = load_env_values(self.project({".env": "\n".join(lines) + "\n"}))
        for password in (url_pw, "p%40ss" + at_pw, "p@ss" + at_pw, redis_pw, ado_pw, query_pw):
            self.assertIn(password, loaded)
        self.assertNotIn("shopqueue", loaded)
        self.assertNotIn("secret", loaded)

    def test_a_part_of_a_value_that_looks_generated_is_a_value_of_its_own(self):
        both = [GENERATED, OTHER]
        for line, parts in (
            ("HOOK_URL=https://ci.example.com/hook?token=" + GENERATED + "&x=1", [GENERATED]),
            ("HOOK_URL=https://ci.example.com/hook?id=" + GENERATED + "#top", [GENERATED]),
            ("GIT_REMOTE=https://" + GENERATED + "@git.example.com/o/r.git", [GENERATED]),
            ('CREDS={"user":"svc","pass":"' + GENERATED + '"}', [GENERATED]),
            ('CREDS="{\\"user\\":\\"svc\\",\\"pass\\":\\"' + GENERATED + '\\"}"', [GENERATED]),
            ('TOKENS=["' + GENERATED + '", "' + OTHER + '"]', both),
            ("API_KEYS=" + GENERATED + "," + OTHER, both),
            ('CERT_NOTE="first line\n' + GENERATED + '\nlast"', [GENERATED]),
            ('CERT_NOTE="first line\\n' + GENERATED + '\\n' + OTHER + '\\nlast"', both),
        ):
            loaded = load_env_values(self.project({".env": line + "\n"}))
            self.assertEqual([part for part in parts if part not in loaded], [], line)
            self.assertEqual([value for value in loaded if "example" in value and "/" not in value], [], line)
        root = self.project({".env": "HOOK_URL=https://ci.example.com/hook?token=" + GENERATED + "&x=1\n"})
        text = "Rotate {} after the audit; the hook is on ci.example.com/hook."
        self.assertEqual(Redactor.for_project(root).redact(text.format(GENERATED)), text.format(REDACTED))

    def test_what_a_secret_name_stands_before_inside_a_value_is_a_value_of_its_own(self):
        query, json_pw, client, signed = "sword" + "1", "Sun" + "1", "mari" + "gold7", "Zx" + "9vTq"
        lines = ("HOOK_URL=https://ci.example.com/hook?token=" + query + "&x=1",
                 'CREDS={"user":"svc","password":"' + json_pw + '"}',
                 "OAUTH=client_id=shop-web;client_secret=" + client + ";token_type=bearer",
                 "BLOB_URL=https://files.example.com/a?sv=2026&sig=" + signed + "&sp=r")
        loaded = load_env_values(self.project({".env": "\n".join(lines) + "\n"}))
        whole = [line.split("=", 1)[1] for line in lines]
        self.assertEqual(sorted(loaded), sorted(whole + [query, json_pw, client, signed]))

    def test_ordinary_hosts_paths_and_words_inside_a_value_are_not_values_of_their_own(self):
        loaded = load_env_values(self.project({".env": ORDINARY}))
        whole = [line.split("=", 1)[1].strip('"') for line in ORDINARY.splitlines() if "=" in line and line[0] != "#"]
        self.assertEqual(sorted(loaded), sorted(whole))
        text = "Deploy app.example.com from registry.example.com with SCRAM-SHA-256, bearer tokens and github logins."
        self.assertEqual(Redactor.for_project(self.project({".env": ORDINARY})).redact(text), text)

    def nested(self, files: dict) -> Path:
        root = self.project(files)
        (root / "apps" / "web").mkdir(parents=True, exist_ok=True)
        return root / "apps" / "web"

    def test_env_files_above_the_project_are_read_up_to_the_repository_root(self):
        top, between, own, sideways, deeper = (secret(seed) for seed in range(120, 125))
        web = self.nested({".git/HEAD": "ref: refs/heads/main\n", ".env": "STRIPE_SECRET=" + top,
                           "apps/.env.local": "APPS_TOKEN=" + between, "apps/web/.env": "WEB_TOKEN=" + own,
                           "apps/api/.env": "API_TOKEN=" + sideways, "config/.env": "CONFIG_TOKEN=" + deeper})
        self.assertEqual(sorted([top, between, own]), sorted(load_env_values(web)))

    def test_no_parent_is_read_outside_a_repository_or_above_its_root(self):
        outside, inside = secret(126), secret(127)
        self.assertEqual([], load_env_values(self.nested({".env": "STRIPE_SECRET=" + outside})))
        web = self.nested({".env": "STRIPE_SECRET=" + outside, "apps/.git/HEAD": "x\n", "apps/.env": "APPS_TOKEN=" + inside})
        self.assertEqual([inside], load_env_values(web))
        self.assertEqual([inside], load_env_values(web.parent))


if __name__ == "__main__":
    unittest.main()
