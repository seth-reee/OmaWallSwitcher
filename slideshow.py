#!/usr/bin/env python3
"""Short-lived helpers; the shell owns the single slideshow timer."""
import argparse
import contextlib
import fcntl
import html
import json
import os
import selectors
import time
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

CONFIG = Path.home() / '.config/omarchy/wallpaper-slideshow.json'
FIT_MODES = ('normal', 'vertical', 'horizontal', 'stretch')
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.avif'}


def images(folder):
    directory = Path(folder).expanduser().resolve()
    if not directory.is_dir():
        raise ValueError('Choose an existing wallpaper folder.')
    result = sorted((p for p in directory.iterdir()
                     if p.is_file() and p.suffix.lower() in EXTENSIONS),
                    key=lambda p: p.name)
    if not result:
        raise ValueError('No supported images in this folder.')
    return result


def load():
    if not CONFIG.exists():
        return {'folder': '', 'minutes': 5, 'paused': False}
    config = json.loads(CONFIG.read_text())
    if not isinstance(config, dict):
        raise ValueError('Invalid slideshow configuration: expected an object.')
    return config


@contextlib.contextmanager
def config_lock():
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    lock_path = CONFIG.parent / '.wallpaper-slideshow.lock'
    with open(lock_path, 'a+') as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def save(config):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=CONFIG.parent, prefix='.slideshow-')
    try:
        with os.fdopen(fd, 'w') as output:
            json.dump(config, output, indent=2)
            output.write('\n')
        os.replace(temporary, CONFIG)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def choose_folder():
    from gi.repository import Gio, GLib
    from urllib.parse import unquote, urlparse
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    result = []
    token = 'omawall' + str(os.getpid())
    sender = bus.get_unique_name().lstrip(':').replace('.', '_')
    request = '/org/freedesktop/portal/desktop/request/' + sender + '/' + token

    def response(connection, sender, path, interface, signal, parameters):
        code, values = parameters.unpack()
        if code == 0 and values.get('uris'):
            uri = urlparse(values['uris'][0])
            if uri.scheme == 'file' and uri.netloc in ('', 'localhost'):
                result.append(unquote(uri.path))
        loop.quit()

    subscription = bus.signal_subscribe(
        'org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request',
        'Response', request, None, Gio.DBusSignalFlags.NONE, response)
    try:
        bus.call_sync('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
                      'org.freedesktop.portal.FileChooser', 'OpenFile',
                      GLib.Variant('(ssa{sv})', ('', 'Wallpaper folder', {
                          'handle_token': GLib.Variant('s', token),
                          'directory': GLib.Variant('b', True),
                          'multiple': GLib.Variant('b', False)})),
                      None, Gio.DBusCallFlags.NONE, -1, None)
        loop.run()
    finally:
        bus.signal_unsubscribe(subscription)
    return result[0] if result else None


def current_background_link():
    return Path.home() / '.local/state/omarchy/current/background'


def read_current_background():
    link = current_background_link()
    try:
        resolved = link.resolve(strict=True)
    except OSError:
        return None
    return str(resolved) if resolved.is_file() else None


def apply_system_background(path):
    binary = shutil.which('omarchy-theme-bg-set')
    if not binary:
        raise ValueError('omarchy-theme-bg-set is required for lock screen wallpaper support.')
    target = Path(path).expanduser().resolve()
    if not target.is_file():
        raise ValueError('Lock screen wallpaper file does not exist.')
    result = subprocess.run([binary, str(target)], capture_output=True, text=True, timeout=15)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise ValueError(detail or 'Could not update Omarchy background for lock screen.')
    return str(target)


def sync_lock_background(config, path):
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        raise ValueError('Lock screen wallpaper path must be absolute.')
    if candidate.suffix.lower() not in EXTENSIONS:
        raise ValueError('Unsupported lock screen wallpaper format.')
    folder = config.get('folder')
    if not folder:
        return False
    if candidate.parent.resolve() != Path(folder).expanduser().resolve():
        return False
    target = candidate.resolve()
    if not target.is_file():
        raise ValueError('Lock screen wallpaper file does not exist.')
    current = read_current_background()
    if current and current != config.get('syncedLockBackground'):
        config['previousBackground'] = current
    if current != str(target):
        apply_system_background(target)
    config['syncedLockBackground'] = str(target)
    return True


def restore_lock_background(previous, synced):
    if not previous or not synced:
        return False
    current = read_current_background()
    if current != synced:
        return False
    previous_path = Path(previous)
    if not previous_path.is_absolute() or not previous_path.is_file():
        return False
    if str(previous_path.resolve()) == current:
        return False
    apply_system_background(previous_path)
    return True


def clipboard_minutes(command=None, timeout=1.0):
    """Read a tiny clipboard payload outside the shell; never drain an unbounded pipe."""
    command = command or ['wl-paste', '--no-newline', '--type', 'text']
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    payload = bytearray()
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    return None
                chunk = os.read(process.stdout.fileno(), 5 - len(payload))
                if not chunk:
                    break
                payload.extend(chunk)
                if len(payload) > 4:
                    return None
        if not payload or any(byte < 48 or byte > 57 for byte in payload):
            return None
        value = int(payload)
        return value if 1 <= value <= 1440 else None
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        process.stdout.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['clipboard-minutes', 'configure', 'clear', 'theme-folder', 'interval', 'next', 'toggle', 'fit', 'lock-screen', 'sync-lock-wallpaper'])
    parser.add_argument('--enabled', choices=['true', 'false'])
    parser.add_argument('--fit', choices=FIT_MODES)
    parser.add_argument('--folder')
    parser.add_argument('--path')
    parser.add_argument('--minutes', type=int)
    parser.add_argument('--current', default='')
    parser.add_argument('--screens', type=int, default=1)
    args = parser.parse_args()
    if args.action == 'clipboard-minutes':
        value = clipboard_minutes()
        if value is not None:
            print(value)
        return
    if args.action == 'configure':
        folder = args.folder
        if folder is None:
            folder = choose_folder()
            if folder is None:
                return
        images(folder)
        with config_lock():
            config = load()
            minutes = args.minutes
            if minutes is None:
                minutes = config.get('minutes', 5)
            if not 1 <= minutes <= 1440:
                raise ValueError('Interval must be between 1 and 1440 minutes.')
            config.update({'folder': str(Path(folder).expanduser().resolve()), 'minutes': minutes, 'paused': False})
            save(config)
        return
    with config_lock():
        config = load()
        if args.action == 'sync-lock-wallpaper':
            if not config.get('lockScreenSupport') or not config.get('folder'):
                return
            if not args.path:
                raise ValueError('Choose a wallpaper path with --path.')
            if sync_lock_background(config, args.path):
                save(config)
        elif args.action == 'clear':
            previous = config.pop('previousBackground', None)
            synced = config.pop('syncedLockBackground', None)
            config.update({'folder': '', 'paused': True})
            save(config)
            restore_lock_background(previous, synced)
        elif args.action == 'theme-folder':
            folder = Path.home() / '.local/state/omarchy/current/theme/backgrounds'
            images(folder)
            config.update({'folder': str(folder.resolve()), 'paused': False})
            save(config)
        elif args.action == 'interval':
            if args.minutes is None or not 1 <= args.minutes <= 1440:
                raise ValueError('Interval must be between 1 and 1440 minutes.')
            config['minutes'] = args.minutes
            save(config)
        elif args.action == 'lock-screen':
            if args.enabled is None:
                raise ValueError('Choose true or false with --enabled.')
            if args.enabled == 'true':
                if not shutil.which('omarchy-theme-bg-set'):
                    raise ValueError('omarchy-theme-bg-set is required for lock screen wallpaper support.')
                if args.path:
                    sync_lock_background(config, args.path)
                config['lockScreenSupport'] = True
                save(config)
            else:
                previous = config.pop('previousBackground', None)
                synced = config.pop('syncedLockBackground', None)
                config['lockScreenSupport'] = False
                save(config)
                restore_lock_background(previous, synced)
        elif args.action == 'fit':
            if args.fit is None:
                raise ValueError('Choose a fitting mode with --fit.')
            config['fit'] = args.fit
            save(config)
        elif args.action == 'toggle':
            config['paused'] = not config.get('paused', False)
            save(config)
        else:
            if not config.get('folder'):
                raise ValueError('Choose a wallpaper folder first.')
            files = images(config['folder'])
            current = Path(args.current) if args.current else None
            index = (files.index(current) + 1) % len(files) if current in files else 0
            selected = [str(files[(index + offset) % len(files)])
                        for offset in range(max(1, args.screens))]
            print(json.dumps({'paths': selected, 'count': len(files)}))


def report_error(error):
    print(str(error), file=sys.stderr)
    # notify-send bodies support markup; paths and decoder errors are plain text.
    try:
        subprocess.run(['notify-send', 'OmaWallSwitcher', html.escape(str(error))], check=False)
    except OSError:
        pass


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report_error(error)
        sys.exit(1)
