# Heise Security Alerts for Omarchy

[Deutsch](README.de.md)

The plugin checks a feed in the Omarchy shell, even when the browser is closed. Omarchy shows the headline of each new entry in a desktop notification. Select **Open article** to read it in your default browser.

## Install

The plugin needs Omarchy 4.6 and Python 3.10 or later. Git needs access to this repository.

```bash
git clone https://github.com/MarioBinder/mbinder.heise-alerts.git
cd mbinder.heise-alerts
./install.sh
```

Choose **Left**, **Center** or **Right**, then choose whether to pin the icon in that section. Unpinned icons go into the tray drawer. The installer also adds **Heise Security Alerts** to the app launcher.

For a non-interactive install, pass both choices as flags, for example `./install.sh --position right --pin`. Use `--no-pin` for the tray drawer.

## Settings

Open **Heise Security Alerts** from the app launcher. You can also open the panel from the terminal.

```bash
omarchy-shell shell summon mbinder.heise-alerts '{}'
```

- **Desktop notifications** are on by default. When you turn them off, the plugin keeps checking the feed. Re-enabling notifications starts with alerts found from then on.
- **Feed URL** accepts Atom and RSS 2.0 feeds over HTTPS. The default is the [Heise Security Alerts Atom feed](https://www.heise.de/security/Alerts/feed.xml).
- **Feed check interval (minutes)** accepts whole minutes from 1 to 1440. The default is five minutes.

Select **Save** to apply the settings.

The first successful check uses the current entries at that address as the baseline for future notifications. If you switch back to a previous feed URL, the plugin remembers which entries it has seen there. In Do Not Disturb, Omarchy sends new notifications straight to its notification history.

## Update

```bash
omarchy plugin update mbinder.heise-alerts
```

## Remove

```bash
omarchy plugin remove mbinder.heise-alerts
rm -f ~/.local/share/applications/mbinder.heise-alerts.desktop
```

## Checks

```bash
python3 -m unittest discover -s tests -v
omarchy plugin validate .
```
