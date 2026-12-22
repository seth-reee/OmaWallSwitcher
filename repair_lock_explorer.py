"""Explicit one-time removal of the OmaWallSwitcher 1.1.2–1.1.6 bridge."""
import argparse
import os
from pathlib import Path
import stat
import subprocess
import tempfile

SERVICE = Path.home() / '.config/omarchy/plugins/io.github.sirjul1337.lock-explorer/Service.qml'

# Match the literal installed block, including its leading blank line.
BRIDGE = """
  // OmaWallSwitcher optional per-monitor wallpapers.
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

"""

REPLACEMENTS = (
    (BRIDGE, ''),
    ('root.omaWallpaperUrl(lockSurface.screen)', 'root.backgroundUrl'),
    ('root.omaWallpaper(lockSurface.screen) || root.backgroundPath', 'root.backgroundPath'),
    ('root.omaWallpaper(previewWindow.screen) || root.backgroundPath', 'root.backgroundPath'),
)


def remove_bridge(source):
    if 'omaWall' not in source and 'omawallswitcher-lock-wallpapers' not in source:
        return source
    for installed, original in REPLACEMENTS:
        if source.count(installed) != 1:
            raise ValueError('Incomplete or modified bridge. Review Service.qml manually.')
        source = source.replace(installed, original)
    if 'omaWall' in source or 'omawallswitcher-lock-wallpapers' in source:
        raise ValueError('Additional bridge references found. Review Service.qml manually.')
    return source


def read_service(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Expected a regular, unlinked Service.qml file.')
        return stream.read(), info


def repair(path, apply):
    data, info = read_service(path)
    result = remove_bridge(data.decode()).encode()
    if result == data:
        return 'No legacy bridge found.'
    if not apply:
        return 'Legacy bridge detected. Run again with --apply to remove it.'

    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.oma-repair-') as directory:
        staged = Path(directory) / 'Service.qml'
        staged.write_bytes(result)
        staged.chmod(stat.S_IMODE(info.st_mode))
        subprocess.run(['/usr/lib/qt6/bin/qmlformat', '--ignore-settings', str(staged)],
                       stdout=subprocess.DEVNULL, check=True, timeout=15)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='Service.qml.before-repair.',
                                         delete=False) as backup:
            backup.write(data)
            backup.flush()
            os.fsync(backup.fileno())
        current, latest = read_service(path)
        if current != data or not os.path.samestat(info, latest) or info.st_mode != latest.st_mode:
            raise ValueError('Service.qml changed during repair. Review it and retry.')
        staged.replace(path)
    return f'Removed legacy bridge. Backup saved to {backup.name}'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='back up and repair Service.qml')
    args = parser.parse_args()
    try:
        print(repair(SERVICE, args.apply))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Repair stopped: {error}\n')
