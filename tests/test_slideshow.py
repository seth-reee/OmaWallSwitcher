"""Exercise the helper without touching the user's configuration."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('slideshow', ROOT / 'slideshow.py')
slideshow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slideshow)


class SlideshowTests(unittest.TestCase):
    def make_fake_home(self):
        home = self.folder / 'home'
        current_dir = home / '.local/state/omarchy/current'
        current_dir.mkdir(parents=True)
        link = current_dir / 'background'
        return home, link

    def test_lock_screen_setting_is_explicit_and_preserves_config(self):
        slideshow.save({'folder': '/wallpapers', 'paused': True})
        with patch.object(slideshow.shutil, 'which', return_value='/usr/bin/omarchy-theme-bg-set'):
            self.run_action('lock-screen', '--enabled', 'true')
        self.assertTrue(slideshow.load()['lockScreenSupport'])
        self.assertEqual(slideshow.load()['folder'], '/wallpapers')
        self.run_action('lock-screen', '--enabled', 'false')
        self.assertFalse(slideshow.load()['lockScreenSupport'])
        with self.assertRaises(ValueError):
            self.run_action('lock-screen')

    def test_lock_screen_enable_requires_bg_helper_and_fails_safely(self):
        paths = self.populate()
        slideshow.save({'folder': str(self.folder), 'lockScreenSupport': False})
        with patch.object(slideshow.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(ValueError, 'omarchy-theme-bg-set'):
                self.run_action('lock-screen', '--enabled', 'true')
        self.assertFalse(slideshow.load()['lockScreenSupport'])

        home, _ = self.make_fake_home()
        failed = slideshow.subprocess.CompletedProcess([], 1, '', 'switch failed')
        with patch.object(slideshow.Path, 'home', return_value=home), \
                patch.object(slideshow.shutil, 'which', return_value='/usr/bin/omarchy-theme-bg-set'), \
                patch.object(slideshow.subprocess, 'run', return_value=failed):
            with self.assertRaisesRegex(ValueError, 'switch failed'):
                self.run_action('lock-screen', '--enabled', 'true', '--path', paths[0])
        self.assertFalse(slideshow.load()['lockScreenSupport'])

    def test_lock_screen_sync_tracks_previous_and_restores_on_disable(self):
        paths = self.populate()
        home, link = self.make_fake_home()
        theme_bg = home / 'theme.webp'
        theme_bg.touch()
        link.symlink_to(theme_bg)
        slideshow.save({'folder': str(self.folder), 'lockScreenSupport': False})

        applied = []

        def fake_run(command, **kwargs):
            applied.append(command)
            if link.exists() or link.is_symlink():
                link.unlink()
            link.symlink_to(command[1])
            return slideshow.subprocess.CompletedProcess(command, 0, '', '')

        with patch.object(slideshow.Path, 'home', return_value=home), \
                patch.object(slideshow.shutil, 'which', return_value='/usr/bin/omarchy-theme-bg-set'), \
                patch.object(slideshow.subprocess, 'run', side_effect=fake_run):
            self.run_action('lock-screen', '--enabled', 'true', '--path', paths[0])
            self.assertEqual(applied, [['/usr/bin/omarchy-theme-bg-set', paths[0]]])
            config = slideshow.load()
            self.assertTrue(config['lockScreenSupport'])
            self.assertEqual(config['previousBackground'], str(theme_bg.resolve()))
            self.assertEqual(config['syncedLockBackground'], paths[0])

            # Advancing keeps the original theme background as previousBackground.
            self.run_action('sync-lock-wallpaper', '--path', paths[1])
            self.assertEqual(applied[-1], ['/usr/bin/omarchy-theme-bg-set', paths[1]])
            self.assertEqual(slideshow.load()['previousBackground'], str(theme_bg.resolve()))
            self.assertEqual(slideshow.load()['syncedLockBackground'], paths[1])

            # Re-syncing the already active background is a no-op.
            self.run_action('sync-lock-wallpaper', '--path', paths[1])
            self.assertEqual(len(applied), 2)

            # Disabling restores the saved theme background and clears tracking fields.
            self.run_action('lock-screen', '--enabled', 'false')
            self.assertEqual(applied[-1], ['/usr/bin/omarchy-theme-bg-set', str(theme_bg.resolve())])
            config = slideshow.load()
            self.assertFalse(config['lockScreenSupport'])
            self.assertNotIn('previousBackground', config)
            self.assertNotIn('syncedLockBackground', config)

    def test_lock_screen_respects_external_background_changes(self):
        paths = self.populate()
        home, link = self.make_fake_home()
        theme1 = home / 'theme1.webp'
        theme2 = home / 'theme2.webp'
        theme3 = home / 'theme3.webp'
        for item in (theme1, theme2, theme3):
            item.touch()
        link.symlink_to(theme1)
        slideshow.save({'folder': str(self.folder), 'lockScreenSupport': True})

        applied = []

        def fake_run(command, **kwargs):
            applied.append(command[1])
            if link.exists() or link.is_symlink():
                link.unlink()
            link.symlink_to(command[1])
            return slideshow.subprocess.CompletedProcess(command, 0, '', '')

        with patch.object(slideshow.Path, 'home', return_value=home), \
                patch.object(slideshow.shutil, 'which', return_value='/usr/bin/omarchy-theme-bg-set'), \
                patch.object(slideshow.subprocess, 'run', side_effect=fake_run):
            self.run_action('sync-lock-wallpaper', '--path', paths[0])
            self.assertEqual(slideshow.load()['previousBackground'], str(theme1.resolve()))

            # User switches themes outside OmaWallSwitcher; next tick records theme2.
            link.unlink()
            link.symlink_to(theme2)
            self.run_action('sync-lock-wallpaper', '--path', paths[1])
            self.assertEqual(slideshow.load()['previousBackground'], str(theme2.resolve()))

            # User switches to theme3, then disables lock sync; theme3 is not overwritten.
            link.unlink()
            link.symlink_to(theme3)
            applied.clear()
            self.run_action('lock-screen', '--enabled', 'false')
            self.assertEqual(applied, [])
            self.assertEqual(link.resolve(), theme3.resolve())

    def test_clear_restores_previous_background_and_preserves_lock_preference(self):
        paths = self.populate()
        home, link = self.make_fake_home()
        theme_bg = home / 'theme.webp'
        theme_bg.touch()
        link.symlink_to(theme_bg)
        slideshow.save({'folder': str(self.folder), 'lockScreenSupport': True, 'minutes': 12})

        applied = []

        def fake_run(command, **kwargs):
            applied.append(command[1])
            if link.exists() or link.is_symlink():
                link.unlink()
            link.symlink_to(command[1])
            return slideshow.subprocess.CompletedProcess(command, 0, '', '')

        with patch.object(slideshow.Path, 'home', return_value=home), \
                patch.object(slideshow.shutil, 'which', return_value='/usr/bin/omarchy-theme-bg-set'), \
                patch.object(slideshow.subprocess, 'run', side_effect=fake_run):
            self.run_action('sync-lock-wallpaper', '--path', paths[0])
            self.run_action('clear')
        self.assertEqual(applied, [paths[0], str(theme_bg.resolve())])
        config = slideshow.load()
        self.assertEqual(config, {'folder': '', 'lockScreenSupport': True, 'minutes': 12, 'paused': True})

    def test_sync_lock_wallpaper_validates_paths_and_handles_missing_restore_target(self):
        paths = self.populate()
        home, link = self.make_fake_home()
        outside = home / 'outside.png'
        outside.touch()
        slideshow.save({'folder': str(self.folder), 'lockScreenSupport': False})

        with patch.object(slideshow.Path, 'home', return_value=home), \
                patch.object(slideshow.subprocess, 'run') as run:
            # Disabled setting is a no-op.
            self.run_action('sync-lock-wallpaper', '--path', paths[0])
            run.assert_not_called()

            slideshow.save({'folder': str(self.folder), 'lockScreenSupport': True})
            with self.assertRaises(ValueError):
                self.run_action('sync-lock-wallpaper', '--path', 'relative.jpg')
            with self.assertRaises(ValueError):
                self.run_action('sync-lock-wallpaper', '--path', '/etc/passwd')
            # A stale path from another folder is ignored without invoking omarchy-theme-bg-set.
            self.run_action('sync-lock-wallpaper', '--path', str(outside))
            run.assert_not_called()

            # Missing previousBackground target on disable exits cleanly.
            missing = home / 'deleted.webp'
            link.symlink_to(paths[0])
            slideshow.save({'folder': str(self.folder), 'lockScreenSupport': True,
                            'previousBackground': str(missing), 'syncedLockBackground': paths[0]})
            self.run_action('lock-screen', '--enabled', 'false')
            run.assert_not_called()
            self.assertFalse(slideshow.load()['lockScreenSupport'])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        config_patch = patch.object(slideshow, 'CONFIG', self.folder / 'settings.json')
        config_patch.start()
        self.addCleanup(config_patch.stop)

    def run_action(self, *args):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['slideshow.py', *args]), contextlib.redirect_stdout(output):
            slideshow.main()
        return output.getvalue()

    def populate(self):
        names = ['a image.JPG', 'b#image.png', 'c<image>.webp']
        for name in names:
            (self.folder / name).touch()
        (self.folder / 'notes.txt').touch()
        (self.folder / 'nested.jpg').mkdir()
        return [str(self.folder / name) for name in names]

    def test_selection_order_wrap_and_multiple_monitors(self):
        paths = self.populate()
        slideshow.save({'folder': str(self.folder)})
        selected = json.loads(self.run_action('next', '--screens', '2'))
        self.assertEqual(selected, {'paths': paths[:2], 'count': 3})
        selected = json.loads(self.run_action('next', '--current', paths[-1], '--screens', '4'))
        self.assertEqual(selected['paths'], paths + paths[:1])
        (self.folder / 'd.avif').touch()
        self.assertEqual(json.loads(self.run_action('next'))['count'], 4)

    def test_fit_survives_folder_changes_and_toggle(self):
        self.populate()
        slideshow.save({'folder': str(self.folder), 'minutes': 5, 'paused': True})
        for mode in slideshow.FIT_MODES:
            self.run_action('fit', '--fit', mode)
            self.assertEqual(slideshow.load()['fit'], mode)
            self.assertTrue(slideshow.load()['paused'])
        self.run_action('configure', '--folder', str(self.folder), '--minutes', '10')
        self.assertEqual(slideshow.load()['fit'], 'stretch')
        self.run_action('toggle')
        self.assertTrue(slideshow.load()['paused'])
        self.assertEqual(slideshow.load()['minutes'], 10)

    def test_invalid_input_does_not_replace_configuration(self):
        self.populate()
        slideshow.save({'folder': str(self.folder), 'fit': 'normal'})
        before = slideshow.CONFIG.read_bytes()
        with self.assertRaises(ValueError):
            self.run_action('configure', '--folder', str(self.folder), '--minutes', '0')
        self.assertEqual(slideshow.CONFIG.read_bytes(), before)
        with self.assertRaises(ValueError):
            self.run_action('fit')
        slideshow.CONFIG.write_text('[]')
        with self.assertRaisesRegex(ValueError, 'expected an object'):
            slideshow.load()

    def test_error_notification_treats_filenames_as_plain_text(self):
        error = ValueError('<img src="https://example.invalid/a"> & wallpaper')
        with patch.object(slideshow.subprocess, 'run') as notify, contextlib.redirect_stderr(io.StringIO()):
            slideshow.report_error(error)
        body = notify.call_args.args[0][-1]
        self.assertNotIn('<', body)
        self.assertIn('&lt;img', body)
        self.assertIn('&amp; wallpaper', body)
        with patch.object(slideshow.subprocess, 'run', side_effect=FileNotFoundError), contextlib.redirect_stderr(io.StringIO()):
            slideshow.report_error(error)

    def test_interval_preserves_other_settings_and_rejects_invalid_values(self):
        slideshow.save({'folder': '/wallpapers', 'paused': True, 'fit': 'vertical'})
        self.run_action('interval', '--minutes', '1440')
        self.assertEqual(slideshow.load(), {'folder': '/wallpapers', 'paused': True,
                                          'fit': 'vertical', 'minutes': 1440})
        before = slideshow.CONFIG.read_bytes()
        for value in ['0', '1441']:
            with self.assertRaises(ValueError):
                self.run_action('interval', '--minutes', value)
            self.assertEqual(slideshow.CONFIG.read_bytes(), before)

    def test_cancelled_folder_picker_preserves_config(self):
        slideshow.save({'folder': '/wallpapers', 'minutes': 7})
        before = slideshow.CONFIG.read_bytes()
        with patch.object(slideshow, 'choose_folder', return_value=None):
            self.run_action('configure')
        self.assertEqual(slideshow.CONFIG.read_bytes(), before)

    def test_clear_preserves_preferences(self):
        slideshow.save({'folder': '/wallpapers', 'minutes': 12, 'fit': 'vertical'})
        self.run_action('clear')
        self.assertEqual(slideshow.load(), {'folder': '', 'minutes': 12,
                                          'fit': 'vertical', 'paused': True})

    def test_current_theme_folder_and_missing_theme(self):
        backgrounds = self.folder / '.local/state/omarchy/current/theme/backgrounds'
        backgrounds.mkdir(parents=True)
        (backgrounds / 'image.png').touch()
        slideshow.save({'minutes': 12})
        with patch.object(slideshow.Path, 'home', return_value=self.folder):
            self.run_action('theme-folder')
            self.assertEqual(slideshow.load()['folder'], str(backgrounds))
            self.assertEqual(slideshow.load()['minutes'], 12)
            (backgrounds / 'image.png').unlink()
            before = slideshow.CONFIG.read_bytes()
            with self.assertRaises(ValueError):
                self.run_action('theme-folder')
            self.assertEqual(slideshow.CONFIG.read_bytes(), before)

    def test_clipboard_transfer_is_bounded_and_times_out(self):
        import time
        def read(code, timeout=1):
            return slideshow.clipboard_minutes([sys.executable, '-c', code], timeout)
        self.assertEqual(read("print('1440', end='')"), 1440)
        for value in ['0', '1441', '12x', '12345', '']:
            self.assertIsNone(read("print(" + repr(value) + ", end='')"))
        self.assertIsNone(read("import os; os.write(1, b'1' * 1000000)"))
        started = time.monotonic()
        self.assertIsNone(read("import time; time.sleep(10)", 0.1))
        self.assertLess(time.monotonic() - started, 2)

    def test_missing_and_empty_folders(self):
        with self.assertRaises(ValueError):
            self.run_action('next')
        with self.assertRaises(ValueError):
            slideshow.images(self.folder / 'missing')
        with self.assertRaises(ValueError):
            slideshow.images(self.folder)


if __name__ == '__main__':
    unittest.main()
