# OmaWallSwitcher

A lightweight wallpaper slideshow for Omarchy 4. Rotate images from a folder,
show a different wallpaper on each monitor, and switch fitting modes with smooth
transitions.

![OmaWallSwitcher controls](preview.png)

## Install

Uses Omarchy's bundled Quickshell, Python 3, Python GObject bindings, and
XDG desktop portal. It also uses `wl-paste` for interval paste, `notify-send`
for error notifications, and Omarchy's `omarchy-theme-bg-set` for optional lock
screen wallpaper syncing. Folder selection uses your system's configured
file chooser, with no additional dialog package required.

```sh
omarchy plugin add https://github.com/seth-reee/OmaWallSwitcher.git --enable
```

Choose the `right` bar section when prompted. Click the wallpaper icon, then
**Choose…** to select your images. Type the rotation interval in
**Minutes between wallpapers** (1–1440, default: five minutes). Press Enter or
leave the field to save.

Images cycle in filename order. Add images directly to the selected folder;
subfolders are not included. Supported formats are JPG, JPEG, PNG, WebP, BMP,
and AVIF, depending on your installed Qt image plugins.

**Theme** selects the active theme's `backgrounds` folder and starts
its slideshow. This is a one-time selection; click again after switching themes.
An empty or missing theme folder leaves the previous selection unchanged.
**Clear** stops the slideshow and removes its wallpaper overlay, revealing
Omarchy's normal background. It preserves the interval and fitting preferences.

## Controls

| Action | Result |
| --- | --- |
| Left-click the bar icon | Open slideshow controls |
| Middle-click the bar icon | Pause or resume (choose a folder if none is selected) |
| Right-click the bar icon | Open the system folder picker |
| Double-left-click empty desktop | Next image on all monitors, even while paused |
| Double-right-click empty desktop | Open Omarchy's theme selector |

The popup includes folder selection, an editable rotation interval, pause/resume,
next image, and four fitting modes:

| Fitting | Behavior |
| --- | --- |
| Normal | Fill the screen, preserving proportions and cropping edges |
| Fit vertical | Match screen height and center horizontally |
| Fit horizontal | Match screen width and center vertically |
| Stretch | Fill the screen without preserving proportions |

Vertical and horizontal fitting add black bars or crop overflow as needed.
Settings apply to all monitors and are saved across restarts. The slideshow
restarts from the first filename when the shell restarts.

Use Ctrl+V or Shift+Insert to paste an interval. Only integers from 1–1440 are
accepted. Context-menu and middle-button paste are disabled in this field.

## Optional lock screen wallpaper

Turn on **Lock screen wallpaper** in the OmaWallSwitcher popup to keep your lock
screen aligned with the active slideshow instead of the hidden theme wallpaper.
This option is off by default and works with both Omarchy's built-in lock screen
and [Lock Explorer](https://github.com/SirJul1337/omarchy-lock-explorer) without
modifying any other plugin's files.

### How it works

- When enabled, OmaWallSwitcher syncs the primary monitor's active slideshow
  image to Omarchy's current background using `omarchy-theme-bg-set`
  (`~/.local/state/omarchy/current/background`).
- Because Omarchy's current background is a single system-wide image, multi-monitor
  setups continue showing different wallpapers on each desktop monitor while the
  lock screen displays the primary monitor's current slideshow wallpaper across
  monitors.
- Lock screen plugins keep their own cropping, blur, dim, and design settings.
  OmaWallSwitcher shares the image file, not slideshow fitting modes.
- Before overwriting Omarchy's current background, OmaWallSwitcher records the
  previous background path. Turning **Lock screen wallpaper** off or clicking
  **Clear** restores that previous background automatically, unless you switched
  themes or changed the background outside OmaWallSwitcher in the meantime.
- Sync errors appear in the OmaWallSwitcher popup without stopping the desktop
  slideshow.

### Repair a previous Lock Explorer integration

If you enabled the bridge in 1.1.2–1.1.6, upgrading can leave edits in Lock
Explorer's tracked `Service.qml` that block its updates. After updating
OmaWallSwitcher, check for the old bridge with this read-only command:

```sh
python3 ~/.config/omarchy/plugins/seth.wallpaper-slideshow/repair_lock_explorer.py
```

If detected, run the following while unlocked to remove the bridge:

```sh
python3 ~/.config/omarchy/plugins/seth.wallpaper-slideshow/repair_lock_explorer.py --apply
```

The command validates the repaired QML with Qt 6's `qmlformat`, saves a new
`Service.qml.before-repair.*` backup beside the original, and atomically replaces
the file. Unrelated edits and earlier backups are preserved. After successful
removal, run `omarchy restart shell` and retry the Lock Explorer update.
If the bridge is incomplete or modified, inspect the changes manually with
`git -C ~/.config/omarchy/plugins/io.github.sirjul1337.lock-explorer diff HEAD -- Service.qml`.
Keep any unrelated changes when resolving conflicts.

## Update or remove

Update:

```sh
omarchy plugin update seth.wallpaper-slideshow
omarchy restart shell
```

Disable to reveal the normal Omarchy wallpaper:

```sh
omarchy plugin disable seth.wallpaper-slideshow
```

Remove:

```sh
omarchy plugin remove seth.wallpaper-slideshow
```

Your image folder is never modified. Saved preferences remain in
`~/.config/omarchy/wallpaper-slideshow.json` and can be deleted separately.

## Credits and license

[MIT](LICENSE). Reveal geometry and theme-selector integration adapted from
[Omarchy](https://github.com/basecamp/omarchy). Inspired by
[Omawall](https://github.com/matjam/omawall) and
[wallpaper-omarchy-manager](https://github.com/guiestrela/wallpaper-omarchy-manager).
