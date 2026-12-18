"""Check the optional third-party patch fails safely and settings persist."""
import importlib.util
import os
from pathlib import Path
import stat
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('bridge', ROOT / 'integrations/lock-explorer.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class BridgeTests(unittest.TestCase):
    def test_patch_and_repeat(self):
        source = ('  property var shell: null\n'
                  '        backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""\n'
                  '          backgroundPath: root.backgroundPath\n'
                  '        backgroundPath: root.backgroundPath\n'
                  '  function authenticate() { return pam.start() }\n')
        result = bridge.patched(source)
        self.assertIn('root.omaWallpaper(lockSurface.screen) || root.backgroundPath', result)
        self.assertIn('root.omaWallpaper(previewWindow.screen) || root.backgroundPath', result)
        self.assertIn('root.omaWallpaperUrl(lockSurface.screen)', result)
        self.assertIn('  function authenticate() { return pam.start() }', result)
        self.assertEqual(bridge.patched(result), result)

    def test_preview_layouts_preserve_indentation(self):
        source = ('  property var shell: null\n'
                  'backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""\n'
                  '          backgroundPath: root.backgroundPath\n')
        for indent in (8, 12):
            with self.subTest(indent=indent):
                preview = ' ' * indent + 'backgroundPath: root.backgroundPath\n'
                result = bridge.patched(source + preview)
                expected = (' ' * indent
                            + 'backgroundPath: root.omaWallpaper(previewWindow.screen) || root.backgroundPath')
                self.assertIn(expected, result.splitlines())
        with self.assertRaisesRegex(ValueError, 'preview anchor missing or ambiguous'):
            bridge.patched(source + '        backgroundPath: root.backgroundPath\n' + preview)

    def test_unknown_version_is_rejected(self):
        with self.assertRaises(ValueError):
            bridge.patched('  property var shell: null\n')

    def test_ambiguous_version_is_rejected(self):
        with self.assertRaises(ValueError):
            bridge.patched('  property var shell: null\n' * 2)

    def test_install_preserves_old_backups_and_is_idempotent(self):
        source = ('  property var shell: null\n'
                  'backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""\n'
                  '          backgroundPath: root.backgroundPath\n'
                  '        backgroundPath: root.backgroundPath\n')
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / 'Service.qml'
            path.write_text(source)
            backup = directory / 'Service.qml.before-omawallswitcher'
            backup.write_text('earlier version')
            with patch.object(bridge.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertTrue(bridge.install(directory))
            self.assertEqual(backup.read_text(), 'earlier version')
            backups = list(directory.glob('Service.qml.before-omawallswitcher.*'))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(), source)
            self.assertFalse(bridge.install(directory))
            self.assertEqual(len(list(directory.glob('Service.qml.before-omawallswitcher*'))), 2)

    def test_missing_and_unsupported_install_leave_files_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with self.assertRaisesRegex(ValueError, 'Install Lock Explorer'):
                bridge.install(directory)
            path = directory / 'Service.qml'
            path.write_text('unsupported layout')
            with self.assertRaises(ValueError):
                bridge.install(directory)
            self.assertEqual(path.read_text(), 'unsupported layout')
            self.assertEqual(list(directory.iterdir()), [path])

    def test_failed_validation_preserves_original(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / 'Service.qml'
            path.write_text('original')

            def reject(command, **kwargs):
                staged = Path(command[-1])
                self.assertEqual(staged.parent, directory)
                self.assertEqual(staged.read_text(), 'invalid replacement')
                self.assertEqual(path.read_text(), 'original')
                return CompletedProcess(command, 1, stderr='syntax error')

            with patch.object(bridge, 'patched', return_value='invalid replacement'):
                with patch.object(bridge.subprocess, 'run', side_effect=reject):
                    with self.assertRaisesRegex(ValueError, 'syntax error'):
                        bridge.install(directory)
            self.assertEqual(path.read_text(), 'original')
            self.assertEqual(list(directory.iterdir()), [path])

    def test_symlinked_source_is_rejected_and_preserved(self):
        source = ('  property var shell: null\n'
                  'backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""\n'
                  '          backgroundPath: root.backgroundPath\n'
                  '        backgroundPath: root.backgroundPath\n')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / 'real-service.qml'
            target.write_text(source)
            directory = root / 'plugin'
            directory.mkdir()
            link = directory / 'Service.qml'
            link.symlink_to(target)
            with patch.object(bridge.subprocess, 'run', return_value=CompletedProcess([], 0)) as run:
                with self.assertRaisesRegex(ValueError, 'symlinked'):
                    bridge.install(directory)
                run.assert_not_called()
            self.assertTrue(link.is_symlink())
            self.assertEqual(os.readlink(link), str(target))
            self.assertEqual(target.read_text(), source)
            self.assertEqual(list(directory.iterdir()), [link])

            # Dangling source symlink is also rejected without creating its target.
            dangling_target = root / 'missing.qml'
            link.unlink()
            link.symlink_to(dangling_target)
            with self.assertRaisesRegex(ValueError, 'symlinked'):
                bridge.install(directory)
            self.assertTrue(link.is_symlink())
            self.assertFalse(dangling_target.exists())

    def test_source_swapped_for_symlink_during_validation_is_rejected(self):
        source = ('  property var shell: null\n'
                  'backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""\n'
                  '          backgroundPath: root.backgroundPath\n'
                  '        backgroundPath: root.backgroundPath\n')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / 'external.qml'
            target.write_text(source)
            directory = root / 'plugin'
            directory.mkdir()
            path = directory / 'Service.qml'
            path.write_text(source)

            def swap_to_symlink(command, **kwargs):
                path.unlink()
                path.symlink_to(target)
                return CompletedProcess(command, 0)

            with patch.object(bridge.subprocess, 'run', side_effect=swap_to_symlink):
                with self.assertRaisesRegex(ValueError, 'symlinked'):
                    bridge.install(directory)
            self.assertTrue(path.is_symlink())
            self.assertEqual(target.read_text(), source)
            self.assertEqual(list(directory.iterdir()), [path])

    def test_dangling_and_valid_backup_symlinks_are_never_followed(self):
        source = ('  property var shell: null\n'
                  'backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""\n'
                  '          backgroundPath: root.backgroundPath\n'
                  '        backgroundPath: root.backgroundPath\n')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            outside_missing = root / 'should-not-be-created'
            directory = root / 'plugin'
            directory.mkdir()
            path = directory / 'Service.qml'
            path.write_text(source)
            os.chmod(path, 0o640)
            primary_backup = directory / 'Service.qml.before-omawallswitcher'
            primary_backup.symlink_to(outside_missing)

            with patch.object(bridge.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertTrue(bridge.install(directory))

            self.assertFalse(outside_missing.exists())
            self.assertTrue(primary_backup.is_symlink())
            self.assertEqual(os.readlink(primary_backup), str(outside_missing))
            backups = list(directory.glob('Service.qml.before-omawallswitcher.*'))
            self.assertEqual(len(backups), 1)
            self.assertFalse(backups[0].is_symlink())
            self.assertEqual(backups[0].read_text(), source)
            self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o640)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)

            # Valid symlink at primary backup is also left untouched.
            outside_existing = root / 'keep-me'
            outside_existing.write_text('do not overwrite')
            primary_backup.unlink()
            primary_backup.symlink_to(outside_existing)
            path.write_text(source)
            with patch.object(bridge.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertTrue(bridge.install(directory))
            self.assertEqual(outside_existing.read_text(), 'do not overwrite')
            self.assertTrue(primary_backup.is_symlink())
            self.assertEqual(len(list(directory.glob('Service.qml.before-omawallswitcher.*'))), 2)
