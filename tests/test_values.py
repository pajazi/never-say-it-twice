from __future__ import annotations

import unittest

from nsit.secrets import REDACTED
from tests.test_redactions import REDACTOR, RedactionTestCase

WORD, PASSWORD = "sword" + "fish", "S3cret" + "Pw9"
PASSPHRASE = "correct horse battery staple"
STATED = (
    "the staging admin password is {}, never put it in code", "the wifi passphrase is {}", "the shared secret is {}.",
    "API key: {}", "The staging password is {} and it must stay private.", "the password is {} (lowercase)",
    "the password for staging is {}", "the token on the staging box is {}; rotate it", "the staging pw is still {}",
    "the root pwd was {}", "the door passcode is now {}", "the PIN is: {}", "the admin password was changed to {}",
    "our secret key is set to {}", "the access key is called {}", "creds are {}",
    "{} is the staging DB password, never commit it", "Remember that {} is our wifi passphrase", "so {} was my token",
)


class SaidPasswordTest(RedactionTestCase):
    def test_a_password_stated_by_a_cue_word_is_redacted_in_any_letter_case(self):
        for value in (WORD, WORD.capitalize(), WORD.upper(), "hunter" + "2", PASSPHRASE, "admin / " + WORD):
            self.assertRedactsEach(STATED, value)

    def test_a_quoted_or_assigned_value_is_redacted_alone(self):
        self.assertRedactsEach(("use the password '{}' for admin", "the token is `{}` on staging"), PASSPHRASE)
        self.assertRedactsEach(("'{}' is the wifi password", "DB_PASSWORD: {}  # staging", "api_key: {} (test mode)"), WORD)
        self.assertRedactsEach(("pw = {} on staging", "pin={}", "the password for staging = {} for now"), WORD)

    def test_what_follows_a_value_hidden_by_another_rule_goes_with_it(self):
        pairs = ("DB_PASSWORD: {}", "DB_PASSWORD: {}, never commit it", "API_KEY: {} and nothing else")
        self.assertRedactsEach(pairs, PASSPHRASE)
        self.assertEqual("DB_PASSWORD: " + REDACTED, REDACTOR.redact("DB_PASSWORD: " + WORD + " on staging"))
        said = "the token is " + "gh" + "p_" + "A1b2C3d4" * 5 + " for CI and it expires"
        self.assertEqual("the token is {} and it expires".format(REDACTED), REDACTOR.redact(said))

    def test_after_a_cue_word_for_several_only_a_secret_looking_value_is_redacted(self):
        self.assertRedactsEach(("the passwords are {} and one more", "API keys: {}, rotate them"), PASSWORD)
        self.assertKeepsEach(("Tokens: rotate them monthly", "Secrets are loaded by python-dotenv in dev only."))

    def test_numbers_and_hyphenated_words_can_be_the_password(self):
        self.assertRedactsEach(("the PIN is {}", "the passcode is {}."), "4831")
        self.assertRedactsEach(("the password is {}", "the password is {}."), "new-york-city")

    def test_words_that_describe_a_secret_are_kept(self):
        self.assertKeepsEach((
            "Tokens: rotate them monthly", "The API key is optional.", "the password is required for admin routes",
            "the token is stored in an httpOnly cookie", "The session token is httpOnly.", "the secret is rotated monthly.",
            "Auth tokens: JWT.", "keep the token `NPM_TOKEN` in CI", "Never log the user_token: it leaks",
            "the password is 12 characters minimum", "Password: at least 12 characters", "The secret is base64-encoded.",
            "The token is HS256-signed.", "The token is short-lived and read-only.", "The password is 12+ characters.",
            "The API key is sent as X-Api-Key, never as a query param.", "The password is reset by the support team.",
            "password: use the one from 1Password", "The release token is v2.4.0.", "The token is GITHUB_TOKEN in CI.",
            "the password is <your password>", "The token for CI is kept in the vault.", "rails credentials:edit",
            "Our secret is that the cache is warm.", "1Password is our password manager.",
        ))

    def test_sentences_that_only_end_in_a_cue_word_are_kept(self):
        self.assertKeepsEach((
            "What is the password?", "This is our secret.", "It is the staging token.", "Vault is our secret store.",
            "1Password is the password manager.", "Bearer is the token type.", "GITHUB_TOKEN is the CI token.",
            "The vault is the only place for a secret.", "Where is the API key kept?", "That file is the secret.",
        ))

    def test_a_variable_or_an_option_after_a_cue_word_is_kept(self):
        self.assertKeepsEach((
            "the password is ${DB_PASSWORD} in compose", "token: ${{ secrets.NPM_TOKEN }}", "the token is $CI_JOB_TOKEN",
            "password: ${DB_PASSWORD}", "kubectl get secret --namespace=payments", "kubectl get secrets -n payments",
            "docker build --secret id=npmrc,src=$HOME/.npmrc .", "use the token $token for the call",
        ))
        self.assertRedactsEach(("the password is {}", "use the token {} for CI"), "$uper" + "Secret1")

    def test_redacting_twice_changes_nothing(self):
        for template in STATED:
            once = REDACTOR.redact(template.format(PASSPHRASE))
            self.assertEqual(once, REDACTOR.redact(once))


class CommandPasswordTest(RedactionTestCase):
    def test_passwords_in_command_lines_are_redacted(self):
        self.assertRedactsEach((
            "mysql -u root -p{} app", "docker login -u bob -p {} registry.example.com",
            "curl -u admin:{} https://api.example.com/v1", "sshpass -p '{}' ssh deploy@10.0.0.5",
            "openssl rsa -in key.pem -passin pass:{}", "redis-cli -a {} ping", "export DB_PASS={}", "MASTER_KEY={}",
            "mysqldump -u root -p'{}' app > dump.sql", "mariadb -uroot -p\"{}\" app", "curl -uadmin:{} https://api.example.com",
            "mongosh -u admin -p {} --authenticationDatabase admin", "mongo -u admin -p {}", "mongodump -u admin -p {}",
            "sqlcmd -S db -U sa -P {} -Q 'SELECT 1'", "az login --service-principal -u 0000-app-id -p {} --tenant acme",
            "redis-cli --pass {} ping", "ldapsearch -x -D cn=admin -w {} -b dc=acme", "ldapadd -D cn=admin -w {}",
            "ldapmodify -D cn=admin -w {}", "zip -P {} site.zip notes.txt", "unzip -P {} site.zip", "7z a -p{} backup.7z data/",
            "keytool -importkeystore -storepass {0} -keypass {0}", "openssl enc -aes-256-cbc -k {} -in a -out b",
            "smbclient //srv/share -U deploy%{}", "vault login {}", "export DBPASS={}", "SMTP_PASSCODE={}",
        ), PASSWORD)

    def test_look_alike_options_are_kept(self):
        self.assertKeepsEach((
            "docker run -u 1000:1000 app", "mysql -u root -p app", "docker login --password-stdin registry.example.com",
            "curl -u $API_USER:$API_PASS https://api.example.com", "mongosh --port 27017", "7z a -p backup.7z data/",
            "docker run --rm -e POSTGRES_PASSWORD -p 5432:5432 postgres:16", "zip -r site.zip public",
            "mysql -uroot -p\"$MYSQL_ROOT_PASSWORD\" -e \"SHOW DATABASES\"", "Run vault login before terraform apply.",
            "vault login -method=github", "openssl rand -hex 32", "redis-cli -h cache -p 6379 ping", "BYPASS=1 make test",
            "curl --user-agent smoke-test https://example.com:8443/", "docker exec db mysql -uroot -proot -e 'SHOW DATABASES'",
        ))


class SettingTest(RedactionTestCase):
    def test_a_setting_about_a_secret_keeps_its_value(self):
        self.assertKeepsEach((
            "Keep PASSWORD_MIN_LENGTH=12 in config/auth.php.", "token_ttl: 3600", "accessTokenTTL: 900", "--token-ttl=1h",
            "npm login --auth-type=legacy", "aws secretsmanager get-secret-value --secret-id=prod/db", "TOKEN_EXPIRY=15m",
            "Set AUTH_GUARD=api for the mobile endpoints.", "Keep NEXTAUTH_URL=https://app.example.com in production.",
            "OAUTH_REDIRECT_URI=https://app.example.com/callback", "PASSWORD_RESET_TIMEOUT=3600", "SALT_ROUNDS=12",
            "SECRET_ROTATION_DAYS=90", "API_KEY_HEADER=X-Api-Key", "AUTH_RATE_LIMIT=5", "auth.passwords.users.expire=60",
            "AUTH_PASSWORD_BROKER=users", "password_min_length: 12", "AUTH_MODE=oidc", "--secret-name=db-credentials",
            '"token_expires_in": "3600"', "AUTH_DRIVER=session", "tokenLifetime = 900",
        ))

    def test_a_dev_default_after_a_key_is_kept(self):
        self.assertKeepsEach((
            "gcloud secrets versions access latest --secret=api-key", "DB_PASSWORD=password", "--password=changeme",
            "docker run -e POSTGRES_PASSWORD=postgres postgres:16",
        ))

    def test_a_secret_under_a_similar_key_is_still_redacted(self):
        self.assertRedactsEach((
            "AWS_ACCESS_KEY_ID={}", "export API_TOKEN={}", "--token {} --env prod", "TOKEN_SECRET={}",
            "spring.datasource.password = {}",
        ), PASSWORD)
        self.assertEqual("--password " + REDACTED, REDACTOR.redact("--password Zx9=" + PASSWORD))
        self.assertEqual("password=" + REDACTED, REDACTOR.redact("password=$PREFIX-" + PASSWORD))


class VariableTest(RedactionTestCase):
    def test_shell_and_ci_variables_stay_as_written(self):
        self.assertKeepsEach((
            "POSTGRES_PASSWORD: ${DB_PASSWORD}", "POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-postgres}", "api_key: ${STRIPE_KEY}",
            "spring.datasource.password=${DB_PASSWORD}", "spring.datasource.password = ${SPRING_DATASOURCE_PASSWORD}",
            'curl -H "Authorization: Bearer ${{ secrets.API_TOKEN }}" https://api.example.com',
            'curl -H "Authorization: token ${GITHUB_TOKEN}" https://api.github.com/user',
            "curl -H 'X-Api-Key: ${API_KEY}' https://api.example.com/v1/orders", "export GITHUB_TOKEN=$(gh auth token)",
            "export API_TOKEN=$(vault kv get -field=token secret/ci)", "NPM_TOKEN=${{ secrets.NPM_TOKEN }}",
            "API_KEY=$(op read op://Platform/Stripe/api-key) npm run sync", "GITHUB_TOKEN=$GITHUB_TOKEN",
            "helm install app ./chart --set db.password=$db_password", 'mysql -u root -p"$password" app',
            "docker login -u $CI_REGISTRY_USER -p $CI_REGISTRY_PASSWORD $CI_REGISTRY",
        ))


if __name__ == "__main__":
    unittest.main()
