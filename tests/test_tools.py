import shutil
import tempfile
import unittest
from pathlib import Path

from agent_harness.tools import Sandbox


class SandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.sandbox = Sandbox(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_paths_are_confined_for_relative_absolute_and_symlink_values(self) -> None:
        outside = Path(tempfile.mkdtemp(prefix="outside-sandbox-", dir=self.root.parent))
        secret = outside / "secret.txt"
        secret.write_text("secret")
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))

        self.assertEqual(
            self.sandbox.write("../outside-sandbox/escape.txt", "no").error,
            "path escapes sandbox: ../outside-sandbox/escape.txt",
        )
        self.assertIn(
            "path escapes sandbox",
            self.sandbox.read(str(secret)).error,
        )

        link = self.root / "link"
        link.symlink_to(outside, target_is_directory=True)
        self.assertIn(
            "path escapes sandbox",
            self.sandbox.read("link/secret.txt").error,
        )

        self.sandbox.write("nested/file.txt", "inside")
        self.assertEqual(self.sandbox.read("nested/file.txt").output, "inside")
        self.assertFalse((outside / "escape.txt").exists())

    def test_tool_aliases_and_required_arguments(self) -> None:
        self.assertEqual(
            self.sandbox.execute("write_file", {"path": "alias.txt", "content": "needle"}).error,
            "",
        )
        self.assertEqual(self.sandbox.execute("read_file", {"filePath": "alias.txt"}).output, "needle")
        self.assertIn("alias", self.sandbox.execute("search_files", {"pattern": "alias"}).output)
        self.assertEqual(self.sandbox.execute("terminal", {"command": "printf aliased"}).output, "aliased")
        self.assertEqual(
            self.sandbox.execute("bash", {}).error,
            "missing required argument: command",
        )
        self.assertIn("unknown tool", self.sandbox.execute("mystery", {}).error)

    def test_network_commands_are_blocked_by_default(self) -> None:
        result = self.sandbox.execute("bash", {"command": "curl example.invalid"})

        self.assertEqual(result.error, "blocked command: network command")

    def test_recursive_rm_is_blocked_even_with_combined_flags(self) -> None:
        for command in (
            "rm -r data",
            "rm -rf data",
            "rm -fr data",
            "rm -rfv data",
            "rm -fR data",
            "rm --recursive data",
        ):
            with self.subTest(command=command):
                result = self.sandbox.bash(command)
                self.assertIn("blocked command", result.error)
                self.assertEqual(result.output, "")

    def test_plain_rm_is_still_allowed(self) -> None:
        self.sandbox.write("doomed.txt", "old")
        result = self.sandbox.bash("rm doomed.txt")

        self.assertEqual(result.error, "")
        self.assertFalse((self.root / "doomed.txt").exists())

    def test_recursive_deletion_without_rm_r_is_blocked(self) -> None:
        for command in (
            "find . -delete",
            "find . -type f -delete",
            "find . -exec rm -f {} +",
            "find . -execdir /bin/rm {} +",
            "rmdir -p one/two/three",
            "rmdir --parents one/two/three",
        ):
            with self.subTest(command=command):
                result = self.sandbox.bash(command)
                self.assertIn("blocked command", result.error)
                self.assertEqual(result.output, "")

    def test_plain_find_and_rmdir_are_still_allowed(self) -> None:
        (self.root / "sub").mkdir()
        self.assertEqual(self.sandbox.bash("find . -name 'sub'").error, "")
        self.assertEqual(self.sandbox.bash("rmdir sub").error, "")
        self.assertFalse((self.root / "sub").exists())

    def test_additional_network_clients_are_blocked_by_default(self) -> None:
        for command in (
            "ftp example.invalid",
            "sftp example.invalid",
            "rsync file example.invalid:/tmp/",
            "git clone https://example.invalid/repo.git",
            "git fetch origin",
        ):
            with self.subTest(command=command):
                self.assertEqual(
                    self.sandbox.bash(command).error,
                    "blocked command: network command",
                )

    def test_network_clients_allowed_when_network_is_enabled(self) -> None:
        sandbox = Sandbox(self.root, allow_network=True)
        self.assertIsNone(sandbox._blocked("git clone https://example.invalid/repo.git", True))
        self.assertIsNone(sandbox._blocked("rsync file example.invalid:/tmp/", True))
        # Destructive commands stay blocked even when network is enabled.
        self.assertIsNotNone(sandbox._blocked("rm -rf data", True))
        self.assertIsNotNone(sandbox._blocked("find . -delete", True))

    def test_app_alias_maps_to_task_root(self) -> None:
        task_env = self.root / "task-env"
        (task_env / "data").mkdir(parents=True)
        (task_env / "data" / "file.txt").write_text("task content")

        sandbox = Sandbox(self.root, task_root=task_env)

        self.assertEqual(sandbox.read("/app/data/file.txt").output, "task content")
        sandbox.write("/app/output.txt", "hello")
        self.assertEqual(sandbox.read("/app/output.txt").output, "hello")

    def test_set_task_root_resolves_app_subdirectory(self) -> None:
        env = self.root / "task-env-nested"
        (env / "app" / "data").mkdir(parents=True)
        (env / "app" / "data" / "file.txt").write_text("nested")

        sandbox = Sandbox(self.root)
        sandbox.set_task_root(env)

        self.assertEqual(sandbox.read("/app/data/file.txt").output, "nested")

    def test_app_alias_remains_confined_to_task_root(self) -> None:
        task_env = self.root / "task-env-confined"
        task_env.mkdir(parents=True)
        (task_env / "file.txt").write_text("safe")

        outside = self.root.parent / "outside-confined"
        outside.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        (outside / "secret.txt").write_text("secret")

        sandbox = Sandbox(self.root, task_root=task_env)

        self.assertEqual(sandbox.read("/app/file.txt").output, "safe")
        escape = f"/app/../../{outside.name}/secret.txt"
        result = sandbox.read(escape)
        self.assertEqual(result.error, f"path escapes sandbox: {escape}")

    def test_workspace_alias_maps_to_sandbox_root(self) -> None:
        sandbox = Sandbox(self.root, task_root=self.root)
        sandbox.write("/workspace/notes.txt", "workspace file")
        self.assertEqual(sandbox.read("notes.txt").output, "workspace file")
        self.assertEqual(sandbox.read("/workspace/notes.txt").output, "workspace file")


if __name__ == "__main__":
    unittest.main()
