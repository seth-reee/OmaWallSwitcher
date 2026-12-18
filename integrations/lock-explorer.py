#!/usr/bin/env python3
"""Install the optional wallpaper bridge without changing authentication code."""
import argparse
import errno
import os
from pathlib import Path
import stat
import subprocess
import tempfile

MARKER = '  // OmaWallSwitcher optional per-monitor wallpapers.'
BRIDGE = '''  // OmaWallSwitcher optional per-monitor wallpapers.
  property var omaWallState: ({})
  property double omaWallNow: Date.now()
  FileView {
    path: Quickshell.env("XDG_RUNTIME_DIR") + "/omawallswitcher-lock-wallpapers.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      try { root.omaWallState = JSON.parse(text()) }
      catch (error) { root.omaWallState = ({}) }
    }
    onLoadFailed: root.omaWallState = ({})
  }
  Timer {
    interval: 30000
    repeat: true
    running: true
    onTriggered: root.omaWallNow = Date.now()
  }
  function omaWallpaper(screen) {
    var state = omaWallState
    // A lease prevents a stopped or removed slideshow leaving stale wallpaper.
    var age = Math.max(Date.now(), omaWallNow) - Number(state.updated || 0)
    if (!screen || state.version !== 1 || age < 0 || age > 90000) return ""
    var path = state.monitors && state.monitors[screen.name]
    return typeof path === "string" && path.charAt(0) === "/" ? path : ""
  }
  function omaWallpaperUrl(screen) {
    var path = omaWallpaper(screen)
    return path ? "file://" + path.split("/").map(encodeURIComponent).join("/") : backgroundUrl
  }

'''


def patched(source):
    if MARKER in source:
        return source
    preview_anchors = (
        '        backgroundPath: root.backgroundPath\n',
        '            backgroundPath: root.backgroundPath\n',
    )
    matches = [line for line in source.splitlines(keepends=True) if line in preview_anchors]
    if len(matches) != 1:
        raise ValueError('Unsupported Lock Explorer version: expected preview anchor missing or ambiguous: backgroundPath: root.backgroundPath')
    preview_anchor = matches[0]
    changes = [
        ('  property var shell: null\n', '  property var shell: null\n\n' + BRIDGE),
        ('backgroundUrl: root.locked && !root.sessionLockXray ? root.backgroundUrl : ""',
         'backgroundUrl: root.locked && !root.sessionLockXray ? root.omaWallpaperUrl(lockSurface.screen) : ""'),
        ('          backgroundPath: root.backgroundPath\n',
         '          backgroundPath: root.omaWallpaper(lockSurface.screen) || root.backgroundPath\n'),
        (preview_anchor,
         preview_anchor.replace('root.backgroundPath',
                                'root.omaWallpaper(previewWindow.screen) || root.backgroundPath')),
    ]
    for old, new in changes:
        # Require the exact expected indentation; never patch an unknown layout.
        lines = source.splitlines(keepends=True)
        if old.endswith('\n'):
            if lines.count(old) != 1:
                raise ValueError('Unsupported Lock Explorer version: expected anchor missing or ambiguous: ' + old.strip())
            source = ''.join(new if line == old else line for line in lines)
        else:
            if source.count(old) != 1:
                raise ValueError('Unsupported Lock Explorer version: expected unlock layer missing.')
            source = source.replace(old, new)
    return source


def _read_regular_file(path):
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    try:
        fd = os.open(path, flags)
    except (FileNotFoundError, NotADirectoryError) as error:
        raise ValueError('Install Lock Explorer before enabling its wallpapers.') from error
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise ValueError('Refusing to modify symlinked Lock Explorer Service.qml.') from error
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Lock Explorer Service.qml must be a regular file.')
        with os.fdopen(fd, 'rb') as source:
            fd = None
            return source.read(), info
    finally:
        if fd is not None:
            os.close(fd)


def _write_backup_exclusive(directory, original_bytes, info):
    primary = directory / 'Service.qml.before-omawallswitcher'
    mode = stat.S_IMODE(info.st_mode)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    backup = primary
    try:
        fd = os.open(primary, flags, mode)
    except OSError as error:
        if error.errno not in (errno.EEXIST, errno.ELOOP):
            raise
        # Keep every earlier backup and never follow existing or dangling links.
        fd, name = tempfile.mkstemp(prefix=primary.name + '.', dir=directory)
        backup = Path(name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, 'wb') as output:
            fd = None
            output.write(original_bytes)
            output.flush()
            os.fsync(output.fileno())
            if os.utime in os.supports_fd:
                os.utime(output.fileno(), ns=(info.st_atime_ns, info.st_mtime_ns))
    except BaseException:
        if fd is not None:
            os.close(fd)
        backup.unlink(missing_ok=True)
        raise
    return backup


def install(directory):
    path = directory / 'Service.qml'
    original_bytes, info = _read_regular_file(path)
    original = original_bytes.decode('utf-8')
    result = patched(original)
    if result == original:
        return False
    with tempfile.NamedTemporaryFile(
        mode='w', encoding='utf-8', prefix='.omawallswitcher-', suffix='.qml',
        dir=directory, delete=False,
    ) as staged_file:
        staged = Path(staged_file.name)
        try:
            staged_file.write(result)
            staged_file.flush()
            os.fsync(staged_file.fileno())
            os.fchmod(staged_file.fileno(), stat.S_IMODE(info.st_mode))
            staged_file.close()
            # Parse without loading or executing the lock service.
            validation = subprocess.run(
                ['/usr/lib/qt6/bin/qmlformat', '--ignore-settings', str(staged)],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=15,
            )
            if validation.returncode:
                raise ValueError('Lock Explorer bridge QML validation failed: ' + validation.stderr.strip())
            current_bytes, current_info = _read_regular_file(path)
            if (current_bytes != original_bytes
                    or current_info.st_dev != info.st_dev
                    or current_info.st_ino != info.st_ino):
                raise ValueError('Lock Explorer changed during validation. Retry the bridge installation.')
            _write_backup_exclusive(directory, original_bytes, current_info)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', nargs='?', type=Path,
                        default=Path.home() / '.config/omarchy/plugins/io.github.sirjul1337.lock-explorer')
    args = parser.parse_args()
    changed = install(args.directory)
    print('Installed Lock Explorer bridge.' if changed else 'Lock Explorer bridge already installed.')


if __name__ == '__main__':
    main()
