from __future__ import annotations

import unittest

from nsit.names import group_slug, plain_words, topic_for
from nsit.secrets import CHECK_PATTERNS
from tests.support import make_item


def check_patterns_in(text: str) -> list:
    return [name for name, pattern in CHECK_PATTERNS.items() if pattern.search(text)]


class GroupSlugTest(unittest.TestCase):
    def test_readable_slug(self):
        self.assertEqual(group_slug(["src/pages/checkout/**"]), "src-pages-checkout")

    def test_deterministic_for_the_same_set(self):
        first = group_slug(["src/b/**", "src/a/*.ts"])
        self.assertEqual(first, group_slug(["src/a/*.ts", "src/b/**", "src/b/**"]))
        self.assertRegex(first, r"^src-a-ts-src-b-[0-9a-f]{8}$")

    def test_sets_that_would_collide_get_different_slugs(self):
        groups = [["src/a/b/**"], ["src/a-b/**"], ["src/a_b/**"], ["SRC/a/b/**"], ["src/a/b"], ["src/a/b/*"]]
        slugs = [group_slug(paths) for paths in groups]
        self.assertEqual(len(set(slugs)), len(slugs))
        self.assertEqual(slugs[0], "src-a-b")

    def test_long_sets_are_cut_between_words_with_a_hash(self):
        deep = "packages/" + "/".join(["component"] * 8)
        slug_a, slug_b = group_slug([deep + "/a/**"]), group_slug([deep + "/b/**"])
        self.assertLessEqual(len(slug_a), 60)
        self.assertNotEqual(slug_a, slug_b)
        self.assertEqual(slug_a, group_slug([deep + "/a/**"]))
        self.assertRegex(slug_a, r"^packages(-component)+-[0-9a-f]{8}$")

    def test_slugs_are_filesystem_safe(self):
        for paths in (["*.md"], ["/**"], ["src/ä ö/**"], ['a"b\\c/**'], ["../../etc/**"]):
            self.assertRegex(group_slug(paths), r"^[a-z0-9]+(-[a-z0-9]+)*$", paths)


class TopicTest(unittest.TestCase):
    def test_topic(self):
        self.assertEqual(make_item(topic="Checkout Page!")["topic"], "checkout-page")
        self.assertEqual(make_item(paths="src/api/**")["topic"], "src-api")
        self.assertEqual(make_item(commands="git push --force")["topic"], "git-push")
        self.assertEqual(make_item(rule="Leave src/pages/checkout/ alone.")["topic"], "src-pages-checkout")
        self.assertEqual(make_item(rule="Never use the npm CLI for installs.")["topic"], "npm-installs")
        self.assertEqual(make_item(rule="Don't run it, don't.")["topic"], "run")
        self.assertEqual(make_item(rule="Do not do it.")["topic"], "general")
        long_topic = make_item(topic="alpha bravo charlie delta echo foxtrot golf")["topic"]
        self.assertEqual(long_topic, "alpha-bravo-charlie-delta-echo-foxtrot")

    def test_topic_for(self):
        self.assertEqual(topic_for("", "Use pnpm, not npm.", [], []), "pnpm-npm")
        self.assertEqual(topic_for("Package Manager", "Use pnpm, not npm.", ["src/**"], ["npm install"]), "package-manager")


class SecretSafeNamesTest(unittest.TestCase):
    def test_plain_words_are_copied_exactly(self):
        self.assertEqual(plain_words("src/pages/checkout/**"), ["src", "pages", "checkout"])
        self.assertEqual(plain_words("v2/es2022/UserProfile/a1b2c3d4e5/x" + "y" * 20), ["v2", "es2022"])

    def test_names_never_hold_a_changed_copy_of_a_token(self):
        token = "Zq9" + "Xw8Vt7" * 5
        item = make_item(rule="Use " + token + " for the registry.", paths="config/" + token + "/")
        self.assertNotIn(token.lower()[:6], item["topic"] + item["lives_in"])
        self.assertEqual(item["topic"], "config")
        self.assertRegex(item["lives_in"], r"/config-[0-9a-f]{8}\.md$")
        self.assertEqual(make_item(rule="Use " + token + " for the registry.")["topic"], "registry")
        self.assertEqual(make_item(rule="Use token sk_" + token.lower() + " here")["topic"], "token-sk-here")

    def test_plain_words_that_join_into_a_key_pattern_get_another_name(self):
        paths = ["src/task/notification-handlers/**"]
        self.assertEqual(check_patterns_in("-".join(plain_words(paths[0]))), ["API key"])
        slug = group_slug(paths)
        self.assertRegex(slug, r"^paths-[0-9a-f]{8}$")
        self.assertNotEqual(slug, group_slug(["src/risk/notification-handlers/**"]))
        topic = topic_for("Disk usage reporting for builds", "Report it.", [], [])
        self.assertEqual(topic, "disk_usage_reporting_for_builds")
        self.assertEqual(topic_for("", "Keep it.", paths, []), "src_task_notification_handlers")
        self.assertEqual(check_patterns_in(slug + " " + topic), [])

    def test_an_item_with_such_names_matches_no_check_pattern(self):
        item = make_item(paths="src/task/notification-handlers/", topic="Disk usage reporting for builds")
        self.assertEqual(check_patterns_in(item["topic"] + " " + item["lives_in"]), [])


if __name__ == "__main__":
    unittest.main()
