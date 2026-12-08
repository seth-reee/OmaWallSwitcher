"""Check the optional third-party patch fails safely and settings persist."""
import importlib.util
from pathlib import Path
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
