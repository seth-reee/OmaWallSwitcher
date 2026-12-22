import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess

import repair_lock_explorer as legacy


class RepairTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'Service.qml'
        self.source = '// custom edit\n' + legacy.BRIDGE + (
            'backgroundUrl: root.locked && !root.sessionLockXray ? root.omaWallpaperUrl(lockSurface.screen) : ""\n'
            '          backgroundPath: root.omaWallpaper(lockSurface.screen) || root.backgroundPath\n'
            '            backgroundPath: root.omaWallpaper(previewWindow.screen) || root.backgroundPath\n'
        )
        self.path.write_text(self.source)

    @patch('repair_lock_explorer.subprocess.run')
    def test_repair_preserves_edits_and_backups(self, validate):
        old = self.path.with_name('Service.qml.before-omawallswitcher')
        old.write_text('old backup')
        legacy.repair(self.path, False)
        self.assertEqual(self.path.read_text(), self.source)
        legacy.repair(self.path, True)
        legacy.repair(self.path, True)
        self.assertEqual(self.path.read_text(), '// custom edit\n'
                         'backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""\n'
                         '          backgroundPath: root.backgroundPath\n'
                         '            backgroundPath: root.backgroundPath\n')
        validate.assert_called_once()
        self.assertEqual(old.read_text(), 'old backup')
        backup, = self.path.parent.glob('Service.qml.before-repair.*')
        self.assertEqual(backup.read_text(), self.source)

    def test_partial_bridge(self):
        with self.assertRaises(ValueError):
            legacy.remove_bridge(self.source.replace('omaWallNow', 'changed'))

    def test_symlink(self):
        link = self.path.with_name('linked.qml')
        link.symlink_to(self.path)
        with self.assertRaises(OSError):
            legacy.repair(link, True)
        self.assertEqual(self.path.read_text(), self.source)

    @patch('repair_lock_explorer.subprocess.run', side_effect=subprocess.CalledProcessError(1, 'qmlformat'))
    def test_validation_failure(self, validate):
        with self.assertRaises(subprocess.CalledProcessError):
            legacy.repair(self.path, True)
        self.assertEqual(self.path.read_text(), self.source)

    def test_concurrent_edit(self):
        with patch('repair_lock_explorer.subprocess.run',
                   side_effect=lambda *args, **kwargs: self.path.write_text('new edit')):
            with self.assertRaises(ValueError):
                legacy.repair(self.path, True)
        self.assertEqual(self.path.read_text(), 'new edit')
